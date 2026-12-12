import csv
from pathlib import Path
import subprocess
import pytest
from lumen import core
from lumen.directory_sync import scan_directories
from lumen.file_index import enumerate_files


@pytest.mark.parametrize('kind',['movie','fans','other','vr','series'])
def test_index_replaces_tree_walk(library,tmp_path,monkeypatch,kind):
    root=tmp_path/'媒体';root.mkdir()
    video=root/'第一集, S01E01.mp4';video.write_bytes(b'video')
    outside=tmp_path/'outside.mp4';outside.write_bytes(b'outside')
    cli=tmp_path/'es.exe';cli.touch()
    library.set_setting('everything_es',str(cli))
    calls=[]
    def query(command,timeout,cancelled):
        assert command[:4]==[str(cli),'-path',str(root),'-export-efu']
        calls.append(command)
        with Path(command[4]).open('w',encoding='utf-8-sig',newline='') as stream:
            writer=csv.writer(stream)
            writer.writerow(['Filename'])
            for path in [outside,root/'missing.mp4',video,video]:writer.writerow([path])
    monkeypatch.setattr(core,'media_process',query)
    monkeypatch.setattr(Path,'rglob',lambda *a:pytest.fail('unexpected traversal'))
    monkeypatch.setattr('lumen.directory_sync.scan_tree',lambda *a:pytest.fail('unexpected walk'))
    result=library.import_folder(root,kind,fast=True)
    assert result['imported']==1 and len(calls)==1
    assert not scan_directories(library,[{'path':str(root),'kind':kind,'settle_seconds':0}])['offline']
    assert len(calls)==2


def test_unavailable_index_falls_back_and_cancellation_propagates(library,tmp_path,monkeypatch):
    cli=tmp_path/'es.exe';cli.touch()
    library.set_setting('everything_es',str(cli))
    video=tmp_path/'video.mp4';video.touch()
    def timeout(*args):raise subprocess.TimeoutExpired('es',30)
    monkeypatch.setattr(core,'media_process',timeout)
    messages=[]
    assert video in enumerate_files(library,tmp_path,progress=lambda *args:messages.append(args[-1]))
    assert '回退' in messages[-1]
    monkeypatch.undo()
    with pytest.raises(core.ImportCancelled):enumerate_files(library,tmp_path,lambda:True)


def test_settings_select_and_disable_engine(qapp,tmp_path,monkeypatch):
    from PySide6.QtWidgets import QComboBox,QFileDialog
    from lumen.settings import Settings
    from lumen.ui import MainWindow
    window=MainWindow(tmp_path/'settings')
    dialog=Settings(window)
    try:
        control=dialog.findChild(QComboBox,'scanEngine')
        assert control.currentIndex()==0
        cli=tmp_path/'es.exe';cli.touch()
        monkeypatch.setattr(QFileDialog,'getOpenFileName',lambda *args:(str(cli),''))
        control.setCurrentIndex(1);control.activated.emit(1)
        assert window.library.setting('everything_es')==str(cli)
        control.setCurrentIndex(0);control.activated.emit(0)
        assert not window.library.setting('everything_es')
    finally:
        dialog.close();window.close()


def test_monitor_uses_es_for_new_and_updated_files(library,tmp_path,monkeypatch):
    import os
    from lumen.media_tools import watch_folders
    root=tmp_path/'watch';root.mkdir()
    video=root/'sample.mp4';video.write_bytes(b'video');os.utime(video,(100,100))
    cli=tmp_path/'es.exe';cli.touch()
    library.set_setting('everything_es',str(cli))
    library.set_setting('watched_folders',[{'path':str(root),'kind':'movie','settle_seconds':10}])
    def query(command,timeout,cancelled):
        with Path(command[4]).open('w',encoding='utf-8',newline='') as stream:
            csv.writer(stream).writerows([['Filename'],[video]])
    monkeypatch.setattr(core,'media_process',query)
    monkeypatch.setattr(Path,'rglob',lambda *a:pytest.fail('unexpected traversal'))
    assert watch_folders(library,clock=lambda:1000)['waiting']==1
    assert watch_folders(library,clock=lambda:1011)['imported']==1
    assert watch_folders(library,clock=lambda:1022)['waiting']==0
    video.write_bytes(b'changed');os.utime(video,(200,200))
    assert watch_folders(library,clock=lambda:1033)['waiting']==1
