import sqlite3
from pathlib import Path
import pytest
from PySide6.QtCore import QEventLoop,QTimer
from PySide6.QtWidgets import QApplication
from PySide6.QtMultimedia import QMediaPlayer
from lumen.core import Library
from lumen.backup import restore_database
from lumen.player import Player
from test_core import add_work


def spin(app,seconds=.1):
    loop=QEventLoop();QTimer.singleShot(round(seconds*1000),loop.quit);loop.exec();app.processEvents()


def test_likes_and_favorites_are_independent_and_persistent(library):
    work=add_work(library,'Preferences')
    library.update_personal(work,favorite=True,liked=True,rating=8)
    library.update_personal(work,disliked=True)
    saved=library.work(work);assert saved['favorite']==0 and saved['liked']==0 and saved['disliked']==1 and saved['rating']==8
    library.update_personal(work,liked=True)
    state=library.work(work)
    assert state['liked']==1 and state['favorite']==state['disliked']==0
    library.batch_catalog([work], 'favorite', True)
    library.update_personal(work, liked=False, rating=None)
    with pytest.raises(ValueError):
        library.update_personal(work, liked=True, disliked=True)
    other=Library(library.directory)
    try:
        state=other.work(work)
        assert state['favorite']==1 and state['liked']==0 and state['rating'] is None
        assert other.query()[0]['liked']==0
    finally:
        other.close()


def test_old_database_and_old_backup_migrate_without_changing_original(tmp_path):
    folder=tmp_path/'old';lib=Library(folder);work=add_work(lib,'Old favorite');lib.update_personal(work,favorite=True,rating=7);lib.close()
    database=folder/'library.sqlite';db=sqlite3.connect(database);db.execute('ALTER TABLE works DROP COLUMN liked');db.execute('PRAGMA user_version=0');db.commit();db.close()
    backup=tmp_path/'old-backup.sqlite';backup.write_bytes(database.read_bytes())
    migrated=Library(folder);assert migrated.work(work)['favorite']==1 and migrated.work(work)['liked']==1
    migrated.update_personal(work,liked=True);restore_database(migrated,backup)
    assert migrated.work(work)['rating']==7 and migrated.work(work)['liked']==1
    original=sqlite3.connect(backup);assert 'liked' not in {row[1] for row in original.execute('PRAGMA table_info(works)')};original.close();migrated.close()


def test_playing_controls_save_without_restarting_video(qapp,library,video_factory):
    source=video_factory('Player preferences.mp4','blue',10);library.import_folder(source.parent,'movie')
    file=library.query()[0]['files'][0];player=Player(library);player.open_file(file);spin(qapp,.7)
    session=player.session.id;assert player.media.playbackState()==QMediaPlayer.PlaybackState.PlayingState
    player.like.click();assert library.work(file['work_id'])['liked']==1
    player.negative.click();work=library.work(file['work_id']);assert work['favorite']==0 and work['disliked']==1 and work['liked']==0
    def choose(value):
        def trigger():
            menu=QApplication.activePopupWidget();action=next(a for a in menu.actions() if a.text()==('清除评分' if value is None else f'{value} 分'));action.trigger();menu.close()
        QTimer.singleShot(30,trigger);player.personal_rating.click()
    choose(9);assert library.work(file['work_id'])['rating']==9
    choose(None);assert library.work(file['work_id'])['rating'] is None
    assert player.file['id']==file['id'] and player.session.id==session and player.media.playbackState()==QMediaPlayer.PlaybackState.PlayingState
    player.close()


def test_failed_player_save_restores_buttons_and_success_clears_error(qapp,library,monkeypatch):
    work=add_work(library,'Retry');player=Player(library);player.file=library.work(work)['files'][0];player.update_like(library.work(work))
    original=library.update_personal
    def fail(*args,**kwargs):raise ValueError('temporary database error')
    monkeypatch.setattr(library,'update_personal',fail);player.like.click()
    assert library.work(work)['liked']==0 and not player.like.isChecked() and '偏好未保存' in player.error.text()
    monkeypatch.setattr(library,'update_personal',original);player.like.click()
    assert library.work(work)['liked']==1 and '偏好未保存' not in player.error.text();player.close()


def test_independent_legacy_preferences_merge_once_and_backup_stays_unchanged(tmp_path):
    folder=tmp_path/'legacy';lib=Library(folder);positive=add_work(lib,'Legacy positive');negative=add_work(lib,'Legacy negative')
    with lib.db:
        lib.db.execute('UPDATE works SET favorite=0,liked=1,rating=8 WHERE id=?',(positive,))
        lib.db.execute('UPDATE works SET favorite=1,liked=0,disliked=1 WHERE id=?',(negative,))
        lib.db.execute("DELETE FROM settings WHERE key='personal_unified_v1'")
        lib.db.execute("PRAGMA user_version=0")
    backup=tmp_path/'independent.sqlite';lib.backup(backup);lib.close()
    lib=Library(folder);assert lib.work(positive)['favorite']==lib.work(positive)['liked']==1
    assert lib.work(positive)['rating']==8 and lib.work(negative)['favorite']==0 and lib.work(negative)['disliked']==1
    lib.update_personal(positive,favorite=False);lib.close();lib=Library(folder);assert lib.work(positive)['favorite']==0
    restore_database(lib,backup);assert lib.work(positive)['favorite']==1 and lib.work(positive)['rating']==8
    original=sqlite3.connect(backup);assert original.execute('SELECT favorite,liked FROM works WHERE id=?',(positive,)).fetchone()==(0,1);original.close();lib.close()


def test_picture_toggles_are_first_level_and_stay_in_sync(qapp,library):
    player=Player(library)
    try:
        row=player.control_row
        widgets=[row.itemAt(i).widget() for i in range(row.count()) if row.itemAt(i).widget()]
        labels=[w.text() for w in widgets if hasattr(w,'text')]
        assert {'增强','美颜'} <= set(labels)
        assert labels.index('增强') < labels.index('⚙') and labels.index('美颜') < labels.index('⚙')
        assert player.enhance_control.isEnabled() == player.mpv_backend == player.beauty_control.isEnabled()
        if player.mpv_backend:
            player.enhance_control.setChecked(True)
            assert player.enhance.isChecked() and library.setting('player_enhance') is True
            player.enhance.setChecked(False)
            assert not player.enhance_control.isChecked()
            player.beauty_control.setChecked(True)
            assert player.beauty_enabled.isChecked()
            player.beauty_enabled.setChecked(False)
            assert not player.beauty_control.isChecked()
    finally:
        player.close()


def test_video_context_menu_can_use_the_decoded_frame_without_restarting_playback(qapp,library,video_factory,monkeypatch,tmp_path):
    from PySide6.QtGui import QContextMenuEvent,QImage
    from PySide6.QtCore import QPoint
    from lumen.artwork import file_thumbnail_path,poster_path,selected_file_thumbnail,thumbnail_path
    source=video_factory('Cover frame.mp4','blue',10)
    library.import_folder(source.parent,'movie')
    work=library.query()[0];file=work['files'][0]
    player=Player(library)
    try:
        player.open_file(file);spin(qapp,.7)
        session=player.session.id
        context=[]
        monkeypatch.setattr(player,'show_video_menu',lambda position:context.append(position))
        viewport=player.canvas.viewport();point=QPoint(30,30)
        QApplication.sendEvent(viewport,QContextMenuEvent(QContextMenuEvent.Reason.Mouse,point,viewport.mapToGlobal(point)))
        assert context==[viewport.mapToGlobal(point)]

        menu=player.video_menu()
        options=next(action.menu() for action in menu.actions() if action.text()=='使用当前帧')
        actions={action.text():action for action in options.actions()}
        actions['设为此视频的缩略图'].trigger()
        override=selected_file_thumbnail(library,file)
        assert override is not None and file_thumbnail_path(library,work,file)==override
        assert Path(thumbnail_path(library,work))==override
        color=QImage(str(override)).pixelColor(20,20)
        assert color.blue()>200 and color.red()<30
        actions['设为作品横向封面'].trigger()
        assert Path(thumbnail_path(library,work))!=override
        actions['设为作品海报'].trigger()
        poster=QImage(poster_path(library,work))
        assert poster.width()*3==poster.height()*2
        assert file_thumbnail_path(library,work,file)==override

        actions['复制图片'].trigger()
        assert not QApplication.clipboard().image().isNull()
        destination=tmp_path/'frame.png'
        monkeypatch.setattr('lumen.dialogs.save_file_name',lambda *args:str(destination))
        actions['保存为图片…'].trigger()
        assert not QImage(str(destination)).isNull()
        assert player.session.id==session and player.media.playbackState()==QMediaPlayer.PlaybackState.PlayingState
    finally:player.close()


def test_mpv_current_frame_uses_video_pixels_and_honors_row_stride():
    from types import SimpleNamespace
    from lumen.mpv_backend import MpvMedia
    def command(*args):
        assert args==('screenshot-raw','video')
        return {'format':'bgr0','w':1,'h':2,'stride':8,'data':bytes((0,0,255,0,0,0,0,0,255,0,0,0,0,0,0,0))}
    media=SimpleNamespace(_loaded=True,engine=SimpleNamespace(command=command))
    image=MpvMedia.current_frame(media)
    assert image.width()==1 and image.height()==2
    assert image.pixelColor(0,0).red()==255 and image.pixelColor(0,1).blue()==255
