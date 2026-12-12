from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QComboBox, QLineEdit, QListWidget

from lumen.player import Player
from lumen.settings import Settings
from lumen.ui import MainWindow
from test_core import add_work


def test_pick_episode_by_search(qapp, library, monkeypatch):
    identifier=add_work(library,'Series','series')
    with library.db:
        library.db.execute("INSERT INTO files(work_id,path,digest,root,duration,season,episode) VALUES (?, '/media/next.mp4','next','/media',1000,2,3)",(identifier,))
    player=Player(library)
    player.file=library.work(identifier)['files'][0]
    opened=[]
    monkeypatch.setattr(player,'open_file',opened.append)
    def pick():
        dialog=qapp.activeModalWidget()
        dialog.findChild(QLineEdit).setText('s02e03')
        listing=dialog.findChild(QListWidget)
        listing.setCurrentRow(1)
        dialog.accept()
    try:
        QTimer.singleShot(0,pick)
        player.choose_episode()
        assert opened[0]['episode']==3
    finally:
        player.file=None
        player.close()


def test_concurrency_is_saved_and_applied(qapp,tmp_path):
    window=MainWindow(tmp_path/'settings')
    try:
        dialog=Settings(window)
        selector=dialog.findChild(QComboBox,'backgroundConcurrency')
        for count in (3,1,2):
            selector.setCurrentIndex(selector.findData(count))
            assert window.library.setting('background_concurrency')==window.task_budget.limit==count
        dialog.close()
    finally:
        window.close()
