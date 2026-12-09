"""Public GitHub Windows updates with bounded downloads and a normal Inno upgrade."""
from dataclasses import dataclass,field
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit,urljoin
import httpx
from .core import check_cancelled

REPO='sleeper-lfy/my-jellyfin'
API=f'https://api.github.com/repos/{REPO}/releases?per_page=20'
RAW=f'https://raw.githubusercontent.com/{REPO}/main/target/'
MAX_INSTALLER=1024*1024*1024
INSTALLER='Lumen-Setup-x64.exe'


def version(value):
    if not isinstance(value,str) or not re.fullmatch(r'\d{1,6}\.\d{1,6}\.\d{1,6}',value):raise ValueError('更新版本格式无效')
    return tuple(map(int,value.split('.')))


def release_identity(tag):
    match=re.fullmatch(r'v([0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6})(?:-preview\.([1-9][0-9]{0,5}))?',tag or '')
    if not match:raise ValueError('更新发布标签格式无效')
    return match[1],int(match[2]) if match[2] else 0


def release_url(name,tag):
    return f'https://github.com/{REPO}/releases/download/{tag}/{name}'


def validate_url(url):
    parsed=urlsplit(url)
    host=parsed.hostname or ''
    # Validate every hop, including the signed Release attachment CDN redirect.
    allowed=host in {'github.com','api.github.com','raw.githubusercontent.com',
                     'release-assets.githubusercontent.com','objects.githubusercontent.com',
                     'github-releases.githubusercontent.com'}
    if parsed.scheme!='https' or parsed.username is not None or parsed.password is not None or parsed.port not in (None,443) or parsed.fragment or not allowed:
        raise ValueError('更新地址必须来自 GitHub HTTPS')


def proxy_setting(value):
    address=value.strip()
    if not address:return ''
    if '://' not in address:address='http://'+address
    message='请输入无需认证的 HTTP 或 SOCKS5 代理地址，例如 http://127.0.0.1:7890。'
    try:
        parsed=urlsplit(address)
        invalid=(parsed.scheme not in ('http','socks5','socks5h') or not parsed.hostname or
                 parsed.port is None or parsed.port==0 or parsed.username is not None or
                 parsed.path not in ('','/') or '?' in address or '#' in address or
                 any(char.isspace() or ord(char)<32 for char in address))
    except ValueError:
        raise ValueError(message) from None
    if invalid:raise ValueError(message)
    return f'{parsed.scheme}://{parsed.netloc}'


@dataclass(frozen=True)
class Candidate:
    version:str
    url:str
    size:int
    sha256:str
    notes:str=''
    parts:tuple=field(default=())
    tag:str=''
    def __post_init__(self):
        tag=self.tag or f'v{self.version}'
        if release_identity(tag)[0]!=self.version:raise ValueError('安装包版本与发布标签不符')
        object.__setattr__(self,'tag',tag)
        if self.url:validate_url(self.url)
        expected=release_url(INSTALLER,tag)
        if not isinstance(self.parts,(list,tuple)) or len(self.parts)>64 or any(
                not isinstance(part,(list,tuple)) or len(part)!=2 for part in self.parts):
            raise ValueError('更新安装包分卷信息无效')
        object.__setattr__(self,'parts',tuple(tuple(part) for part in self.parts))
        if self.parts:
            if self.url or type(self.size) is not int or not 4096<=self.size<=MAX_INSTALLER or not re.fullmatch(r'[a-f0-9]{64}',self.sha256):raise ValueError('更新安装包信息无效或缺少 SHA-256')
            for index,part in enumerate(self.parts,1):
                part_url,part_size=part
                if part_url!=release_url(f'{INSTALLER}.part{index:03d}',tag) or type(part_size) is not int or part_size<=0:raise ValueError('更新安装包信息无效或缺少 SHA-256')
            if sum(part[1] for part in self.parts)!=self.size:raise ValueError('更新安装包分卷大小与总量不符')
        elif self.url!=expected or type(self.size) is not int or not 4096<=self.size<=MAX_INSTALLER or not re.fullmatch(r'[a-f0-9]{64}',self.sha256):raise ValueError('更新安装包信息无效或缺少 SHA-256')

    @property
    def preview(self):return '-preview.' in self.tag


def response(client,url):
    for _ in range(6):
        validate_url(url)
        request=client.build_request('GET',url,headers={'User-Agent':'Lumen-PC-Updater','Accept-Encoding':'identity'})
        result=client.send(request,stream=True)
        if result.is_redirect:
            location=result.headers.get('Location');result.close()
            if not location:raise ValueError('GitHub 重定向无效')
            url=urljoin(url,location);continue
        try:result.raise_for_status()
        except Exception:result.close();raise
        return result
    raise ValueError('GitHub 重定向次数过多')


def client_for(proxy=None):
    return httpx.Client(proxy=proxy or None,timeout=httpx.Timeout(10,connect=5),follow_redirects=False)


def fetch(url,limit,proxy=None,cancelled=None):
    with client_for(proxy) as client:
        result=response(client,url)
        try:
            output=bytearray()
            for block in result.iter_bytes(8192):
                check_cancelled(cancelled)
                if len(output)+len(block)>limit:raise ValueError('更新信息过大')
                output.extend(block)
            return bytes(output)
        finally:result.close()


def install_size(url,client=None,proxy=None):
    """Resolve size from the download if release metadata does not provide it."""
    owned=client is None;client=client or client_for(proxy)
    try:
        for _ in range(6):
            validate_url(url)
            request=client.build_request('HEAD',url,headers={'User-Agent':'Lumen-PC-Updater','Accept-Encoding':'identity'})
            result=client.send(request,stream=True)
            try:
                if result.is_redirect:
                    location=result.headers.get('Location')
                    if not location:raise ValueError('GitHub 重定向无效')
                    url=urljoin(url,location);continue
                result.raise_for_status()
                length=result.headers.get('Content-Length')
                if length is None:raise ValueError('无法确认安装包大小')
                return int(length)
            finally:result.close()
        raise ValueError('GitHub 重定向次数过多')
    finally:
        if owned:client.close()


def installer_candidate(tag,assets,fetcher,notes,size_resolver=None):
    """Prefer the complete installer, while retaining support for split attachments."""
    new,_=release_identity(tag)
    size_resolver=size_resolver or install_size
    def size_of(name,asset):
        url=asset.get('browser_download_url')
        if url!=release_url(name,tag):raise ValueError('安装包地址与发布标签不符')
        value=asset.get('size')
        return value if type(value) is int and value>0 else size_resolver(url)
    def sidecar_hash():
        url=assets.get(INSTALLER+'.sha256',{}).get('browser_download_url','')
        if url!=release_url(INSTALLER+'.sha256',tag):raise ValueError('缺少可信的安装包校验文件')
        return fetcher(url,4096).decode('utf-8-sig').split()[0].lower()
    installer=assets.get(INSTALLER)
    if installer:
        checksum=(installer.get('digest') or '').removeprefix('sha256:').lower()
        if not re.fullmatch('[a-f0-9]{64}',checksum):checksum=sidecar_hash()
        size=size_of(INSTALLER,installer)
        return Candidate(new,installer['browser_download_url'],size,checksum,notes,tag=tag)
    numbered=[name for name in assets if re.fullmatch(re.escape(INSTALLER)+r'\.part\d{3}',name)]
    if not numbered:return None
    ordered=[f'{INSTALLER}.part{index:03d}' for index in range(1,len(numbered)+1)]
    if set(ordered)!=set(numbered):raise ValueError('安装包分卷编号不连续')
    checksum=sidecar_hash()
    parts=tuple((release_url(name,tag),size_of(name,assets[name])) for name in ordered)
    return Candidate(new,'',sum(part[1] for part in parts),checksum,notes,parts,tag)


def check(current,fetcher=fetch,cancelled=None,size_resolver=None):
    current_version=version(current)
    errors=(ValueError,TypeError,AttributeError,KeyError,IndexError,httpx.HTTPError,OSError)
    checked=False;incomplete=False
    try:
        check_cancelled(cancelled)
        releases=json.loads(fetcher(API,1024*1024))
        if not isinstance(releases,list):raise ValueError('GitHub 发布列表格式无效')
        checked=True
        newer=[]
        for release in releases:
            if not isinstance(release,dict) or release.get('draft'):continue
            try:new,preview=release_identity(release.get('tag_name'))
            except (ValueError,TypeError):continue
            if bool(preview)!=bool(release.get('prerelease')) or version(new)<=current_version:continue
            newer.append((not preview,version(new),preview,release))
        for _,_,_,release in sorted(newer,key=lambda entry:entry[:3],reverse=True):
            check_cancelled(cancelled)
            try:
                assets={entry['name']:entry for entry in release.get('assets',[])}
                candidate=installer_candidate(release['tag_name'],assets,fetcher,str(release.get('body') or '')[:3000],size_resolver)
                if candidate:check_cancelled(cancelled);return candidate
            except errors:incomplete=True
    except errors:pass
    check_cancelled(cancelled)
    if checked:
        if incomplete:raise ValueError('已找到新版，但 Windows 安装包的下载地址或校验信息不可用')
        return None
    try:
        check_cancelled(cancelled);status=json.loads(fetcher(RAW+'release-status.json',65536));manifest=json.loads(fetcher(RAW+'windows-installer.json',65536))
        new,preview=release_identity(status['tag'])
        if preview:raise ValueError('备用清单只适用于正式版')
        if status.get('windows')!='success' or status.get('publish')!='success' or manifest['source_commit']!=status['source_commit'] or not re.fullmatch(r'[a-f0-9]{40}',status['source_commit']) or manifest.get('file')!=INSTALLER:raise ValueError('安装包尚未完成验证发布')
        candidate=Candidate(new,release_url(INSTALLER,status['tag']),manifest['bytes'],manifest['sha256'],'通过仓库 target 发布清单核对的 Windows 安装包。')
        checked=True
        if version(new)>current_version:check_cancelled(cancelled);return candidate
    except errors:pass
    check_cancelled(cancelled)
    if not checked:raise ValueError('无法读取 GitHub 更新信息，发布列表和备用清单均不可用')
    return None


def verify(path,candidate,cancelled=None):
    path=Path(path)
    if path.stat().st_size!=candidate.size:raise ValueError('安装包大小不匹配')
    digest=hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda:stream.read(65536),b''):check_cancelled(cancelled);digest.update(block)
        stream.seek(0)
        if stream.read(2)!=b'MZ':raise ValueError('下载文件不是 Windows 安装程序')
        stream.seek(60);offset=struct.unpack('<I',stream.read(4))[0]
        if offset>candidate.size-4:raise ValueError('安装程序 PE 头无效')
        stream.seek(offset)
        if stream.read(4)!=b'PE\0\0':raise ValueError('安装程序 PE 头无效')
    if digest.hexdigest()!=candidate.sha256:raise ValueError('安装包 SHA-256 校验失败')
    return path


def download(candidate,directory,progress=None,cancelled=None,client=None,proxy=None):
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    descriptor,temporary=tempfile.mkstemp(prefix='lumen-',suffix='.part',dir=directory);temporary=Path(temporary)
    owned=client is None;client=client or client_for(proxy)
    result=None;total=0;reported=0
    try:
        with os.fdopen(descriptor,'wb') as output:
            sources=candidate.parts or ((candidate.url,candidate.size),)
            for index,(url,size) in enumerate(sources):
                result=response(client,url)
                length=result.headers.get('Content-Length')
                if length is not None and int(length)!=size:raise ValueError('安装包大小与更新信息不符')
                part=0
                try:
                    for block in result.iter_bytes(65536):
                        check_cancelled(cancelled);total+=len(block);part+=len(block)
                        if total>candidate.size or part>size:raise ValueError('安装包超过声明大小')
                        output.write(block)
                        if progress and time.monotonic()-reported>=.1:progress(total,candidate.size);reported=time.monotonic()
                finally:result.close();result=None
                if part!=size:raise ValueError('安装包大小与更新信息不符')
            output.flush();os.fsync(output.fileno())
        verify(temporary,candidate,cancelled)
        check_cancelled(cancelled);destination=directory/f'Lumen-Setup-{candidate.version}-x64.exe';temporary.replace(destination)
        if progress:progress(total,candidate.size)
        return destination
    finally:
        temporary.unlink(missing_ok=True)
        if result is not None:result.close()
        if owned:client.close()


def can_install():
    return sys.platform=='win32' and bool(getattr(sys,'frozen',False))


HELPER=r'''$ErrorActionPreference = 'Stop'
$request = Get-Content -LiteralPath $args[0] -Raw -Encoding UTF8 | ConvertFrom-Json
$result = @{ version=$request.version; ok=$false }
$processIds = @([int]$request.pid)
if ($request.owner_pid -and $request.owner_pid -ne $request.pid) { $processIds += [int]$request.owner_pid }
try {
    $running = @(Get-Process -Id $processIds -ErrorAction SilentlyContinue)
    if ($running.Count) { Wait-Process -InputObject $running -Timeout 120 -ErrorAction SilentlyContinue }
    if (Get-Process -Id $processIds -ErrorAction SilentlyContinue) { throw 'Lumen GUI or background process has not exited; update cancelled' }
    $installer = Get-Item -LiteralPath $request.installer
    if ($installer.Length -ne $request.bytes -or (Get-FileHash -LiteralPath $request.installer -Algorithm SHA256).Hash.ToLowerInvariant() -ne $request.sha256) { throw 'Installer integrity check failed' }
    $arguments = @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/CLOSEAPPLICATIONS',('/DIR="'+$request.directory+'"'),('/LOG="'+$request.log+'"'))
    $setup = Start-Process -FilePath $request.installer -ArgumentList $arguments -Wait -PassThru
    if ($setup.ExitCode -ne 0) { throw ('Installer exit code '+$setup.ExitCode) }
    $result.ok=$true
} catch { $result.error=$_.Exception.Message }
$result | ConvertTo-Json | Set-Content -LiteralPath $request.result -Encoding UTF8
if (-not (Get-Process -Id $processIds -ErrorAction SilentlyContinue) -and (Test-Path -LiteralPath $request.application)) {
    $env:PYINSTALLER_RESET_ENVIRONMENT = '1'
    Start-Process -FilePath $request.application -ArgumentList ('--data-dir "'+$request.data_dir+'"') -WorkingDirectory $request.directory
}
'''


def prepare_installer(candidate,installer,data_dir,application=None,owner_pid=None):
    if not can_install():raise ValueError('自动安装仅支持已打包的 Windows 客户端；源码运行请更新 Git')
    installer=Path(installer).resolve();verify(installer,candidate)
    application=Path(application or sys.executable).resolve();directory=installer.parent
    if owner_pid is not None and (type(owner_pid) is not int or owner_pid <= 0):raise ValueError('无效后台进程编号')
    request={'pid':os.getpid(),'owner_pid':owner_pid,'version':candidate.version,'installer':str(installer),'bytes':candidate.size,'sha256':candidate.sha256,
             'application':str(application),'directory':str(application.parent),'data_dir':str(Path(data_dir).resolve()),
             'log':str(directory/'update-install.log'),'result':str(directory/'update-result.json')}
    configuration=directory/'update-request.json';script=directory/'Lumen-update.ps1'
    configuration.write_text(json.dumps(request,ensure_ascii=False),encoding='utf-8');script.write_text(HELPER,encoding='utf-8-sig')
    powershell=Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'
    return {'command':[str(powershell),'-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',str(script),str(configuration)],'directory':str(directory)}


def launch_installer(plan):
    return subprocess.Popen(plan['command'],cwd=plan['directory'],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
