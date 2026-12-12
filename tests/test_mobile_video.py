import subprocess
import pytest
from lumen import mobile_video as mobile
from lumen.core import ImportCancelled
from test_server import lan


def test_resume_and_stream(lan,library,monkeypatch):
    client,server,source,_ = lan
    work = library.query()[0]
    file = work['files'][0]
    assert mobile.convert(library.directory,file) == 'skipped'
    monkeypatch.setattr(mobile,'MIN_EDGE',320)
    monkeypatch.setattr(mobile,'MAX_WIDTH',160)
    monkeypatch.setattr(mobile,'MAX_HEIGHT',90)
    monkeypatch.setattr(mobile,'SECONDS',1)
    folder=mobile.location(library.directory,file)
    part=folder/'0000000.mp4'
    with pytest.raises(ImportCancelled):
        mobile.convert(library.directory,file,part.exists)
    assert part.is_file() and mobile.available(library.directory,file) is None
    assert not client.get('/api/works/'+str(work['id'])).json()['files'][0].get('mobile_stream')
    stages=[]
    assert mobile.convert(library.directory,file,report=lambda n,*_:stages.append(n))=='created'
    assert stages[0]==1
    output=mobile.available(library.directory,file)
    assert mobile.probe(output,None)==(160,90,4)
    assert subprocess.check_output(['ffprobe','-v','error','-show_entries','stream=codec_name','-of','csv=p=0',str(output)]).split()==[b'h264',b'aac']
    assert mobile.convert(library.directory,file)=='existing'
    def progress(*args):pass
    progress.cancelled=lambda:False
    assert mobile.batch(library,[file['id']],progress)['existing']==1
    record=client.get('/api/works/'+str(work['id'])).json()['files'][0]
    url=record['mobile_stream']
    assert client.get(url,headers={'Authorization':''}).status_code==401
    assert client.get(record['stream']).content==source.read_bytes()
    assert client.get(url,headers={'Range':'bytes=0-99'}).content==output.read_bytes()[:100]
    source.touch()
    assert client.get(url).status_code==404


def test_background_encode_yields_to_queued_manual_job(qapp,tmp_path):
    from lumen.ui import MainWindow
    from test_pc_stability import until
    import threading, time
    window=MainWindow(tmp_path/'data')
    entered=threading.Event()
    manual=threading.Event()
    finished=threading.Event()
    def auto(lib, progress):
        entered.set()
        while not manual.is_set():
            if progress.cancelled():return {'cancelled': True}
            time.sleep(.02)
        finished.set()
        return {}
    auto.dedupe='mobile-4k'
    try:
        window.task_budget.set_limit(1)
        window.run_job('转码',auto,resource='cpu',background=True)
        until(qapp,entered.is_set)
        window.run_job('手动整理',lambda lib,p:manual.set(),resource='disk')
        until(qapp,lambda:manual.is_set() and finished.is_set() and not window.jobs)
    finally:
        manual.set()
        window.close()


def test_phone_job_selection_and_restart(qapp,tmp_path,monkeypatch):
    from lumen.ui import MainWindow,QMessageBox
    from test_actress_organizer import add_video
    from test_pc_stability import until
    window=MainWindow(tmp_path/'data')
    jobs=[]
    try:
        work,_=add_video(window.library,tmp_path,'XYZ-123.mp4')
        window.show()
        window.navigate('movie')
        until(qapp,lambda:bool(window.current_items) and window._browse_job is None)
        monkeypatch.setattr(window,'run_job',lambda title,fn,cb,**kwargs:jobs.append((fn,kwargs)))
        monkeypatch.setattr(QMessageBox,'exec',lambda self:None)
        choice=['开始或续转']
        monkeypatch.setattr(QMessageBox,'clickedButton',lambda self:next(b for b in self.buttons() if b.text().startswith(choice[0])))
        window.mobile_video_action.trigger()
        file_id=window.library.work(work)['files'][0]['id']
        assert window.library.setting('mobile_4k_queue')==[file_id]
        choice[0]='继续上次队列'
        window.current_items=[]
        window.mobile_video_action.trigger()
        assert len(jobs)==2
        assert jobs[-1][1]==dict(resource='cpu',background=True)
    finally:
        window.close()


def test_process_pauses_by_stopping_encoder_and_restarts_current_part(tmp_path):
    import sys
    marker=tmp_path/'first-run'
    def cancelled():
        return False
    def should_yield():
        if marker.exists() and not getattr(should_yield,'fired',False):
            should_yield.fired=True
            return True
        return False
    cancelled.yield_requested=should_yield
    script="""import pathlib,sys,time
marker=pathlib.Path(sys.argv[1])
if not marker.exists():
    marker.touch()
    time.sleep(15)
else:
    print('resumed')
"""
    assert mobile.run([sys.executable,'-c',script,str(marker)],cancelled,timeout=5).strip()==b'resumed'


def test_mobile_copy_folder_is_not_imported(library,tmp_path):
    from lumen.core import in_move_staging
    assert in_move_staging(tmp_path/mobile.STORE/'key'/'mobile.mp4')
    assert in_move_staging(tmp_path/mobile.STORE/'key'/'0000001.mp4')
    assert not in_move_staging(tmp_path/'ordinary'/'video.mp4')


def test_gpu_fallback_and_resume_profile(tmp_path, monkeypatch):
    from lumen.transcode_policy import DEFAULTS
    source = tmp_path / 'video.mp4'
    source.touch()
    file = dict(id=1, path=str(source), root=str(tmp_path), digest='test')
    folder = mobile.location(tmp_path, file)
    attempts = []
    monkeypatch.setattr(mobile, 'tool', lambda name: name)
    def probe(path, cancelled):
        if path == source:
            return 7680, 4320, 20
        return 3840, 2160, 20 if path.name.startswith('joining') else 10
    def encode(args, cancelled, *rest):
        from pathlib import Path
        codec = args[args.index('-c:v') + 1]
        attempts.append((codec, '-hwaccel' in args))
        if codec == 'h264_nvenc':
            raise ValueError('no device')
        if codec == 'h264_qsv' and '-hwaccel' in args:
            raise ValueError('unsupported decoder')
        Path(args[-1]).touch()
    monkeypatch.setattr(mobile, 'probe', probe)
    monkeypatch.setattr(mobile, 'run', encode)
    with pytest.raises(ImportCancelled):
        mobile.convert(tmp_path, file, (folder/'0000000.mp4').exists)
    assert mobile.convert(tmp_path, file, settings={**DEFAULTS, 'encoder':'libx264'}) == 'created'
    assert attempts == [('h264_nvenc', True), ('h264_nvenc', False),
                        ('h264_qsv', True), ('h264_qsv', False),
                        ('h264_qsv', True), ('h264_qsv', False), ('copy', False)]


def test_game_monitor_delayed_resume(monkeypatch):
    from lumen import transcode_policy as policy
    now = [100]
    monkeypatch.setattr(policy.time, 'monotonic', lambda: now[0])
    monkeypatch.setattr(policy, 'game_active', lambda fullscreen, names:
                        not fullscreen and 'game.exe' in names and now[0] == 100)
    monitor = policy.GameMonitor(dict(fullscreen=False, games=' Example.exe， GAME.exe '))
    assert monitor()
    now[0] += 8
    assert monitor()
    now[0] += 2
    assert not monitor()


def test_game_releases_slot_and_manual_pause_still_applies(qapp, tmp_path):
    import threading
    from lumen.ui import MainWindow
    from test_pc_stability import until
    window = MainWindow(tmp_path/'data')
    playing = threading.Event()
    playing.set()
    finished = threading.Event()
    def convert(lib, progress):
        finished.set()
        return {}
    convert.game_monitor = playing.is_set
    convert.dedupe = 'mobile-4k'
    try:
        window.run_job('转码', convert, resource='cpu', background=True)
        until(qapp, lambda: any(job.parked for job in window.jobs))
        job = next(job for job in window.jobs if job.parked)
        job.individual_pause.set()
        playing.clear()
        assert not finished.wait(.3)
        job.individual_pause.clear()
        until(qapp, lambda: finished.is_set() and not window.jobs)
    finally:
        playing.clear()
        window.close()


def test_transcode_settings_persist(qapp, tmp_path, monkeypatch):
    from lumen.ui import MainWindow, QDialog, QComboBox, QLineEdit
    from lumen.transcode_policy import DEFAULTS
    window = MainWindow(tmp_path/'data')
    def edit(dialog):
        encoder, speed = dialog.findChildren(QComboBox)
        encoder.setCurrentIndex(encoder.findData('libx264'))
        speed.setCurrentIndex(speed.findData('balanced'))
        dialog.findChild(QLineEdit).setText('game.exe')
        return 1
    try:
        monkeypatch.setattr(QDialog, 'exec', edit)
        window.mobile_video_settings(DEFAULTS.copy())
        assert window.library.setting('mobile_4k_settings') == dict(
            fullscreen=True, games='game.exe', encoder='libx264', speed='balanced')
    finally:
        window.close()
