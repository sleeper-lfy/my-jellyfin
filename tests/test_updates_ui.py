from dataclasses import asdict
import json
import threading
from pathlib import Path
import time
import pytest
from PySide6.QtCore import QEventLoop,QTimer
from lumen import updates,__version__
from lumen.ui import MainWindow
from test_desktop_updates import candidate as sample_candidate,executable


def candidate():
    current=list(updates.version(__version__));current[-1]+=1
    next_version='.'.join(map(str,current));sample=sample_candidate()
    return updates.Candidate(next_version,sample.url.replace('/v'+sample.version+'/', '/v'+next_version+'/'),sample.size,sample.sha256,sample.notes)


def spin(app,seconds=.03):
    loop=QEventLoop();QTimer.singleShot(round(seconds*1000),loop.quit);loop.exec();app.processEvents()


def until(app,predicate):
    deadline=time.monotonic()+8
    while not predicate() and time.monotonic()<deadline:spin(app)
    assert predicate()


@pytest.fixture
def window(qapp,tmp_path):
    window=MainWindow(tmp_path/'updates-ui');window.show()
    for timer in (window.scheduler,window.media_scheduler,window.watch_scheduler,window.remote.timer):timer.stop()
    yield window
    window._update_pending=False;window.close();until(qapp,lambda:not window._auxiliary_jobs and not window.jobs and not window.isVisible())


def test_check_and_download_keep_gui_responsive_and_auto_install_waits_for_idle(qapp,window,monkeypatch):
    entered=threading.Event();release=threading.Event();value=candidate();calls=[]
    def check(*args):
        assert threading.current_thread() is not threading.main_thread()
        entered.set();release.wait(4);return value
    monkeypatch.setattr(updates,'check',check);monkeypatch.setattr(updates,'can_install',lambda:True)
    controller=window.updater();until(qapp,lambda:not controller.restoring);controller.show()
    ticks=[];timer=QTimer(window);timer.setInterval(10);timer.timeout.connect(lambda:ticks.append(1));timer.start()
    controller.check();until(qapp,entered.is_set);spin(qapp,.1);assert len(ticks)>3 and controller.busy
    release.set();until(qapp,lambda:not controller.busy and not window._auxiliary_jobs);assert controller.candidate==value
    def download(candidate,directory,progress,cancelled,**kwargs):
        assert threading.current_thread() is not threading.main_thread()
        directory.mkdir(parents=True,exist_ok=True);path=directory/f'Lumen-Setup-{candidate.version}-x64.exe';path.write_bytes(executable());progress(len(executable()),len(executable()));return path
    monkeypatch.setattr(updates,'download',download);controller.download();until(qapp,lambda:controller.staged is not None and not window._auxiliary_jobs)
    # A queued import and a recently active Android playback session both defer updates.
    window.job_queue.append(('Queued import',None,None,'x',False));controller.option('install',True);controller.maybe_install();assert not controller.busy
    window.job_queue.clear()
    class Server:
        lock=threading.RLock();sessions={'s':{'time':10}};clock=staticmethod(lambda:11)
    window.lan_server=Server();assert not controller.idle();window.lan_server=None
    monkeypatch.setattr(updates,'launch_installer',lambda plan:calls.append(plan));original_close=window.close;monkeypatch.setattr(window,'close',lambda:calls.append('close'))
    controller.maybe_install();until(qapp,lambda:'close' in calls)
    assert list(controller.directory.glob('library-before-*.sqlite')) and window._update_pending
    assert isinstance(calls[0],dict) and calls[-1]=='close'
    window._update_pending=False;monkeypatch.setattr(window,'close',original_close)


def test_cached_update_recovers_without_network_and_failed_install_does_not_auto_retry(qapp,window,monkeypatch):
    value=candidate();directory=window.library.directory/'updates';directory.mkdir();path=directory/f'Lumen-Setup-{value.version}-x64.exe';path.write_bytes(executable())
    (directory/'staged.json').write_text(json.dumps(asdict(value)));(directory/'update-result.json').write_text(json.dumps({'version':value.version,'ok':False}))
    controller=window.updater();until(qapp,lambda:not controller.restoring and not window._auxiliary_jobs)
    assert controller.staged==path and controller.failed_version==value.version
    window.library.set_setting('updates:install',True);monkeypatch.setattr(controller,'install',lambda:pytest.fail('Must not retry a failed installation automatically'))
    controller.maybe_install();assert not controller.busy


def test_preview_can_be_downloaded_manually_even_with_automatic_settings(qapp,window,monkeypatch):
    from dataclasses import replace

    value=candidate();tag=value.tag+'-preview.1'
    value=replace(value,tag=tag,url=updates.release_url(updates.INSTALLER,tag))
    monkeypatch.setattr(updates,'check',lambda *args:value)
    monkeypatch.setattr(updates,'can_install',lambda:True)
    controller=window.updater();until(qapp,lambda:not controller.restoring and not window._auxiliary_jobs)
    window.library.set_setting('updates:download',True)
    window.library.set_setting('updates:install',True)
    downloads=[]
    def download(selected,directory,progress,cancelled,**kwargs):
        downloads.append(selected)
        directory.mkdir(parents=True,exist_ok=True)
        path=directory/f'Lumen-Setup-{selected.version}-x64.exe'
        path.write_bytes(executable())
        return path
    monkeypatch.setattr(updates,'download',download)
    monkeypatch.setattr(controller,'install',lambda **kwargs:pytest.fail('Preview must wait for manual install'))
    controller.check();until(qapp,lambda:not controller.busy and not window._auxiliary_jobs)
    assert controller.candidate==value and '预发布' in controller.message and not downloads
    controller.download();until(qapp,lambda:controller.staged is not None and not window._auxiliary_jobs)
    assert downloads==[value]
    controller.maybe_install()


def test_failed_owner_exit_cancels_the_waiting_helper_and_keeps_the_update(qapp, window, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(updates, 'can_install', lambda: True)
    controller = window.updater()
    until(qapp, lambda: not controller.restoring and not window._auxiliary_jobs)
    controller.candidate = candidate()
    controller.directory.mkdir()
    controller.staged = controller.directory / 'staged.exe'
    controller.staged.write_bytes(executable())
    calls = []

    def request_exit():
        calls.append('exit requested')
        raise OSError('IPC unavailable')

    client = SimpleNamespace(owner_pid=updates.os.getpid() + 1, idle=lambda: True, request_exit=request_exit)
    helper = SimpleNamespace(poll=lambda: None, terminate=lambda: calls.append('helper cancelled'))
    monkeypatch.setattr(updates, 'launch_installer', lambda plan: helper)
    window.desktop_client = client
    try:
        controller.install()
        until(qapp, lambda: not controller.busy)
        assert calls == ['exit requested', 'helper cancelled']
        assert window.isVisible() and not window._update_pending
        assert controller.install_process is None and controller.staged.is_file()
        assert 'IPC unavailable' in controller.message
    finally:
        window.desktop_client = None


def test_automatic_checks_respect_daily_interval_and_disabled_preference(qapp,window,monkeypatch):
    controller=window.updater();until(qapp,lambda:not controller.restoring and not window._auxiliary_jobs)
    calls=[];monkeypatch.setattr(controller,'check',lambda:calls.append(True))
    window.library.set_setting('updates:check',False);controller.startup();assert not calls
    window.library.set_setting('updates:check',True);window.library.set_setting('updates:last_check',time.time());controller.startup();assert not calls
    window.library.set_setting('updates:last_check',time.time()-86401);controller.startup();assert calls==[True]


def test_idle_probe_never_waits_for_busy_server_lock_or_lan_download(qapp,window):
    controller=window.updater();until(qapp,lambda:not controller.restoring and not window._auxiliary_jobs)
    class Server:
        lock=threading.RLock();sessions={};clock=staticmethod(lambda:0)
    server=Server();held=threading.Event();release=threading.Event()
    def hold():
        with server.lock:held.set();release.wait(3)
    thread=threading.Thread(target=hold);thread.start();held.wait(2);window.lan_server=server
    try:assert not controller.idle()
    finally:release.set();thread.join();window.lan_server=None
    window.task_budget.active=1;assert not controller.idle();window.task_budget.active=0
    class Downloads:
        lock=threading.Lock();active={'download':'job'}
    server.downloads=Downloads();window.lan_server=server
    try:assert not controller.idle()
    finally:window.lan_server=None


def test_update_proxy_routes_metadata_size_and_download_without_changing_default_proxy(qapp,window,monkeypatch):
    controller=window.updater();until(qapp,lambda:not controller.restoring and not window._auxiliary_jobs)
    window.library.set_setting('proxy','http://127.0.0.1:7890')
    assert controller.proxy()=='http://127.0.0.1:7890'
    proxy='socks5://127.0.0.1:1080'
    controller.set_proxy(proxy)
    with pytest.raises(ValueError):controller.set_proxy('http://127.0.0.1')
    assert controller.proxy()==proxy and window.library.setting('proxy')=='http://127.0.0.1:7890'
    value=candidate();calls=[]
    monkeypatch.setattr(updates,'fetch',lambda url,limit,proxy,cancelled:calls.append(('metadata',proxy)))
    monkeypatch.setattr(updates,'install_size',lambda url,proxy:calls.append(('size',proxy)))
    def check(version,fetch,cancelled,size):
        fetch(updates.API,10);size(value.url)
        return value
    def download(selected,directory,progress,cancelled,proxy):
        calls.append(('download',proxy));directory.mkdir(parents=True,exist_ok=True)
        path=directory/f'Lumen-Setup-{selected.version}-x64.exe';path.write_bytes(executable())
        return path
    monkeypatch.setattr(updates,'check',check);monkeypatch.setattr(updates,'download',download)
    controller.check();until(qapp,lambda:not controller.busy and not window._auxiliary_jobs)
    controller.download();until(qapp,lambda:controller.staged is not None and not window._auxiliary_jobs)
    assert calls==[('metadata',proxy),('size',proxy),('download',proxy)]
    controller.set_proxy('');assert controller.proxy()=='http://127.0.0.1:7890'


def test_separate_players_keep_the_library_visible_and_share_progress_journal(qapp,window,video_factory):
    source=video_factory('First window.mp4','blue',10)
    second_source=video_factory('Second window.mp4','red',10)
    for path in (source,second_source):window.library.import_folder(path.parent,'movie')
    files=[work['files'][0] for work in window.library.query()]
    first=window.play_file_in_window(files[0]);second=window.play_file_in_window(files[1])
    assert len(window.playback_windows)==2
    assert first.isWindow() and second.isWindow() and window.window_pages.currentWidget() is window.root
    assert first.session.id!=second.session.id and first.media is not second.media
    assert first.playback_journal is second.playback_journal is window.player.playback_journal
    assert not window.updater().idle()
    first.close()
    assert window.playback_windows=={second} and second.session is not None
    window.close_playback(lambda file:file['id']==files[1]['id'])
    assert not window.playback_windows
