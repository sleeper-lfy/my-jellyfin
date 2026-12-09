from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import threading
import time
import httpx
import pytest
from lumen import updates
from lumen.core import ImportCancelled


def executable():
    data=bytearray(8192);data[:2]=b'MZ';struct.pack_into('<I',data,60,128);data[128:132]=b'PE\0\0';return bytes(data)


def candidate():
    data=executable();return updates.Candidate('0.4.6',f'https://github.com/{updates.REPO}/releases/download/v0.4.6/Lumen-Setup-x64.exe',len(data),hashlib.sha256(data).hexdigest())


def test_update_endpoints_use_the_github_repository():
    assert updates.API=='https://api.github.com/repos/sleeper-lfy/my-jellyfin/releases?per_page=20'
    assert updates.RAW=='https://raw.githubusercontent.com/sleeper-lfy/my-jellyfin/main/target/'
    assert updates.release_url(updates.INSTALLER,'v0.4.6')==candidate().url


def metadata(url,limit):
    value=candidate()
    if url==updates.API:raise httpx.HTTPError('API unavailable')
    if url.endswith('release-status.json'):return json.dumps({'tag':'v0.4.6','windows':'success','publish':'success','source_commit':'a'*40}).encode()
    return json.dumps({'file':'Lumen-Setup-x64.exe','bytes':value.size,'sha256':value.sha256,'source_commit':'a'*40}).encode()


def test_release_api_fallback_and_no_downgrades_or_unpublished_packages():
    assert updates.check('0.4.5',metadata)==candidate().__class__(**{**asdict(candidate()),'notes':'通过仓库 target 发布清单核对的 Windows 安装包。'})
    assert updates.check('0.4.6',metadata) is None
    def pending(url,limit):
        data=metadata(url,limit)
        return data.replace(b'"success"',b'"failure"') if url.endswith('release-status.json') else data
    with pytest.raises(ValueError):updates.check('0.4.5',pending)
    def mismatched(url,limit):
        data=metadata(url,limit)
        return data.replace(b'a'*40,b'b'*40) if url.endswith('windows-installer.json') else data
    with pytest.raises(ValueError):updates.check('0.4.5',mismatched)
    with pytest.raises(ImportCancelled):updates.check('0.4.5',metadata,lambda:True)


def test_release_checksums_and_newest_stable_asset():
    value=candidate()
    def read(url,limit):
        if url==updates.API:return json.dumps([{'tag_name':'v0.4.7','assets':[
            {'name':'Lumen-Setup-x64.exe','browser_download_url':value.url.replace('0.4.6','0.4.7'),'size':value.size},
            {'name':'Lumen-Setup-x64.exe.sha256','browser_download_url':value.url.replace('0.4.6','0.4.7')+'.sha256'}]}]).encode()
        if url.endswith('.sha256'):return (value.sha256+'\n').encode()
        return metadata(url,limit)
    assert updates.check('0.4.5',read).version=='0.4.7'
    for url in ('http://github.com/a.exe','https://github.com.evil.test/a.exe','https://github.com@evil.test/a.exe','file:///tmp/a','https://github.com:444/a.exe','https://gitee.com/a.exe'):
        with pytest.raises(ValueError):updates.validate_url(url)
    with pytest.raises(ValueError):updates.Candidate('0.4.6',value.url,True,value.sha256)
    with pytest.raises(ValueError):updates.Candidate('0.4.6',value.url.replace(updates.REPO,'someone/else'),value.size,value.sha256)


def test_split_installer_parts_merge_verify_and_reject_tampering(tmp_path):
    data=executable();half=len(data)//2;parts=[data[:half],data[half:]];checksum=hashlib.sha256(data).hexdigest()
    def read(url,limit):
        if url==updates.API:
            assets=[{'name':f'Lumen-Setup-x64.exe.part{index:03d}','browser_download_url':updates.release_url(f'Lumen-Setup-x64.exe.part{index:03d}','v0.4.8'),'size':len(part)} for index,part in enumerate(parts,1)]
            assets.append({'name':'Lumen-Setup-x64.exe.sha256','browser_download_url':updates.release_url('Lumen-Setup-x64.exe.sha256','v0.4.8')})
            return json.dumps([{'tag_name':'v0.4.8','assets':assets}]).encode()
        if url.endswith('.sha256'):return (checksum+'\n').encode()
        raise httpx.HTTPError('unexpected '+url)
    best=updates.check('0.4.7',read)
    assert best.version=='0.4.8' and not best.url and len(best.parts)==2
    old_cache=json.loads(json.dumps(asdict(best)));old_cache.pop('tag')
    assert updates.Candidate(**old_cache)==best
    def serve(request):
        path=request.url.path
        for index,part in enumerate(parts,1):
            if path.endswith(f'.part{index:03d}'):return httpx.Response(200,content=part)
        return httpx.Response(404)
    with httpx.Client(transport=httpx.MockTransport(serve)) as client:
        destination=updates.download(best,tmp_path,client=client)
    assert destination.read_bytes()==data and not list(tmp_path.glob('*.part'))
    with httpx.Client(transport=httpx.MockTransport(lambda request:httpx.Response(200,content=bytes(48)))) as client,pytest.raises(ValueError):
        updates.download(best,tmp_path,client=client)
    assert not list(tmp_path.glob('*.part'))
    with pytest.raises(ValueError):
        updates.Candidate('0.4.8','',len(data),checksum,parts=((updates.release_url('Lumen-Setup-x64.exe.part001','v0.4.8'),half),))
    with pytest.raises(ValueError):
        updates.Candidate('0.4.8','',len(data),checksum,parts=(('https://github.com/evil/repo/releases/download/v0.4.8/Lumen-Setup-x64.exe.part001',half),))
    def empty(url,limit):
        if url==updates.API:return json.dumps([{'tag_name':'v0.4.8','assets':[]}]).encode()
        return metadata(url,limit)
    assert updates.check('0.4.7',empty) is None


def test_streaming_download_checks_pe_hash_and_size_and_cleans_cancellation(tmp_path):
    value=candidate();data=executable();progress=[]
    with httpx.Client(transport=httpx.MockTransport(lambda request:httpx.Response(200,content=data))) as client:
        destination=updates.download(value,tmp_path,lambda done,total:progress.append((done,total)),client=client)
    assert destination.read_bytes()==data and progress[-1]==(len(data),len(data))
    for wrong in (data[:-1],b'x'*len(data),data+b'x'):
        with httpx.Client(transport=httpx.MockTransport(lambda request:httpx.Response(200,content=wrong))) as client,pytest.raises(ValueError):updates.download(value,tmp_path,client=client)
        assert destination.read_bytes()==data and not list(tmp_path.glob('*.part'))
    with httpx.Client(transport=httpx.MockTransport(lambda request:httpx.Response(200,content=data))) as client,pytest.raises(ImportCancelled):updates.download(value,tmp_path,cancelled=lambda:True,client=client)
    assert not list(tmp_path.glob('*.part'))
    calls=[]
    def redirect(request):
        calls.append(str(request.url));return httpx.Response(302,headers={'Location':'http://127.0.0.1/private'})
    with httpx.Client(transport=httpx.MockTransport(redirect)) as client,pytest.raises(ValueError):updates.download(value,tmp_path,client=client)
    assert calls==[value.url]


def test_upgrade_helper_waits_for_exit_preserves_install_and_data_paths_and_rechecks_integrity(tmp_path,monkeypatch):
    monkeypatch.setattr(updates,'can_install',lambda:True)
    value=candidate();installer=tmp_path/'updates with spaces'/"Lumen-Setup.exe";installer.parent.mkdir();installer.write_bytes(executable());application=tmp_path/'Program files'/'Lumen.exe';application.parent.mkdir();application.write_bytes(b'old')
    data=tmp_path/'My data';data.mkdir();owner_pid=updates.os.getpid()+1
    plan=updates.prepare_installer(value,installer,data,application,owner_pid=owner_pid)
    configuration=json.loads((installer.parent/'update-request.json').read_text())
    assert configuration['directory']==str(application.parent) and configuration['data_dir']==str(data)
    assert configuration['pid']==updates.os.getpid() and configuration['owner_pid']==owner_pid
    assert configuration['sha256']==value.sha256 and plan['command'][-1].endswith('update-request.json')
    script=(installer.parent/'Lumen-update.ps1').read_text(encoding='utf-8-sig')
    assert 'Wait-Process' in script and 'Get-FileHash' in script and '/FORCECLOSEAPPLICATIONS' not in script
    assert 'Get-Process -Id $processIds' in script and '$processIds += [int]$request.owner_pid' in script
    assert '/DIR=' in script and '--data-dir' in script and 'Start-Process' in script
    calls=[];monkeypatch.setattr(updates.subprocess,'Popen',lambda command,**options:calls.append((command,options)))
    updates.launch_installer(plan);assert calls[0][0]==plan['command'] and not calls[0][1].get('shell')
    installer.write_bytes(b'changed')
    with pytest.raises(ValueError):updates.prepare_installer(value,installer,data,application)


@pytest.fixture
def powershell():
    shell=shutil.which('pwsh') or shutil.which('powershell')
    if not shell:pytest.skip('PowerShell is unavailable')
    return shell


def test_powershell_upgrade_helper_parses_without_executing_it(tmp_path, powershell):
    import base64
    script=tmp_path/'helper.ps1';script.write_text(updates.HELPER,encoding='utf-8-sig')
    literal=str(script).replace("'","''")
    source="$parseTokens=$null; $parseErrors=$null; [System.Management.Automation.Language.Parser]::ParseFile('"+literal+"',[ref]$parseTokens,[ref]$parseErrors) | Out-Null; if ($parseErrors.Count) { $parseErrors | ForEach-Object { $_.Message }; exit 1 }"
    subprocess.run([powershell,'-NoProfile','-NonInteractive','-EncodedCommand',base64.b64encode(source.encode('utf-16le')).decode()],check=True,capture_output=True,timeout=30)


def test_powershell_helper_waits_for_the_gui_even_if_the_owner_has_exited(tmp_path, monkeypatch, powershell):
    monkeypatch.setattr(updates, 'can_install', lambda: True)
    installer = tmp_path / 'Lumen-Setup.exe'
    installer.write_bytes(executable())
    processes = []
    try:
        for _ in range(2):
            processes.append(subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(90)']))
        owner, gui = processes
        candidate_update = candidate()
        plan = updates.prepare_installer(candidate_update, installer, tmp_path,
                                         application=tmp_path / 'Lumen.exe', owner_pid=owner.pid)
        script, configuration = plan['command'][-2:]
        path = Path(configuration)
        request = json.loads(path.read_text(encoding='utf-8'))
        request['pid'] = gui.pid
        path.write_text(json.dumps(request), encoding='utf-8')
        installer.write_bytes(b'tampered')
        ready = tmp_path / 'ready'
        wrapper = tmp_path / 'run helper.ps1'
        wrapper.write_text("Set-Content -LiteralPath $args[2] -Value 'ready'\n& $args[0] $args[1]\n", encoding='utf-8')
        helper = subprocess.Popen([powershell, '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                                   '-File', str(wrapper), script, configuration, str(ready)],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        processes.append(helper)
        deadline = time.monotonic() + 15
        while not ready.is_file() and helper.poll() is None and time.monotonic() < deadline:
            time.sleep(.02)
        assert ready.is_file()

        owner.terminate()
        owner.wait(timeout=10)
        with pytest.raises(subprocess.TimeoutExpired):
            helper.wait(timeout=1)
        assert not Path(request['result']).exists()

        gui.terminate()
        gui.wait(timeout=10)
        output, error = helper.communicate(timeout=15)
        assert helper.returncode == 0, (output, error)
        outcome = json.loads(Path(request['result']).read_text(encoding='utf-8-sig'))
        assert outcome == {'version': candidate_update.version, 'ok': False, 'error': 'Installer integrity check failed'}
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                process.kill()
            process.wait(timeout=10)


def test_missing_release_is_not_a_network_failure():
    def empty(url,limit):
        assert url==updates.API
        return b'[]'
    assert updates.check('0.4.5',empty) is None
    def missing(url,limit):
        raise httpx.HTTPStatusError('Not Found',request=httpx.Request('GET',url),
                                    response=httpx.Response(404,request=httpx.Request('GET',url)))
    with pytest.raises(ValueError,match='发布列表和备用清单均不可用'):updates.check('0.4.5',missing)
    def broken(url,limit):
        raise httpx.HTTPError('connection refused')
    with pytest.raises(ValueError,match='发布列表和备用清单均不可用'):
        updates.check('0.4.5',broken)


def test_missing_api_size_is_resolved_and_github_asset_cdn_is_allowed():
    value=candidate()
    assets={'Lumen-Setup-x64.exe':{'browser_download_url':value.url,'size':None,'digest':None},
            'Lumen-Setup-x64.exe.sha256':{'browser_download_url':value.url+'.sha256','size':None}}
    def read(url,limit):
        if url==updates.API:return json.dumps([{'tag_name':'v0.4.6','assets':[
            {'name':name,'browser_download_url':asset['browser_download_url'],'size':asset['size'],'digest':asset.get('digest')}
            for name,asset in assets.items()]}]).encode()
        if url.endswith('.sha256'):return (value.sha256+'\n').encode()
        return metadata(url,limit)
    resolved=[]
    def sizer(url):
        resolved.append(url);return value.size
    assert updates.check('0.4.5',read,size_resolver=sizer).size==value.size
    assert resolved==[value.url]
    for url in ('https://release-assets.githubusercontent.com/asset/a.exe?signature=x','https://github.com/x/y','https://raw.githubusercontent.com/sleeper-lfy/my-jellyfin/main/target/a'):
        updates.validate_url(url)
    for url in ('https://github.com.evil.test/a','https://evil-github.com/a','https://github.com:444/a','http://release-assets.githubusercontent.com/a','https://gitee.com/a','https://foruda.gitee.com/a','https://sub.github.com/a'):
        with pytest.raises(ValueError):updates.validate_url(url)


def test_preview_only_publications_offer_the_latest_valid_package_and_keep_its_tag():
    value=candidate()
    def release(tag,preview=True):
        return {'tag_name':tag,'prerelease':preview,'assets':[{
            'name':updates.INSTALLER,'browser_download_url':updates.release_url(updates.INSTALLER,tag),
            'digest':'sha256:'+value.sha256,'size':value.size}]}
    draft=dict(release('v0.5.0-preview.1'),draft=True)
    wrong=release('v0.4.35-preview.1')
    wrong['assets'][0]['browser_download_url']=updates.release_url(updates.INSTALLER,'v0.4.34')
    releases=[draft,wrong,release('v0.4.34-preview.2'),release('v0.4.33-preview.12'),
              release('v0.4.34-preview.10'),release('v0.6.0-nightly.1')]
    def read(url,limit):
        assert url==updates.API
        return json.dumps(releases).encode()
    update=updates.check('0.4.33',read)
    assert (update.version,update.tag,update.preview)==('0.4.34','v0.4.34-preview.10',True)
    assert update.url==updates.release_url(updates.INSTALLER,update.tag)
    assert updates.Candidate(**json.loads(json.dumps(asdict(update))))==update
    with pytest.raises(ValueError,match='校验信息不可用'):updates.check('0.4.34',read)
    releases.remove(wrong)
    assert updates.check('0.4.34',read) is None
    releases.append(release('v0.4.33',preview=False))
    assert not updates.check('0.4.32',read).preview
