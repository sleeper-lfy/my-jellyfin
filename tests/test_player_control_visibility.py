from PySide6.QtCore import Qt,QPoint
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtTest import QTest
from lumen.player import Player


def test_video_click_toggles_controls_even_while_paused_and_movement_does_not_undo_it(qapp,library):
    library.set_setting('player_compat',True)
    player=Player(library);player.resize(900,540);player.show();qapp.processEvents()
    try:
        surface=player.canvas.viewport();point=QPoint(surface.width()//2,surface.height()//2)
        assert not player.header.isHidden()
        QTest.mouseClick(surface,Qt.MouseButton.LeftButton,pos=point);assert player.header.isHidden() and player.footer.isHidden()
        QTest.mouseMove(surface,point+QPoint(20,0));qapp.processEvents();player.check_pointer();assert player.header.isHidden()
        QTest.mouseClick(surface,Qt.MouseButton.LeftButton,pos=point);assert not player.header.isHidden() and not player.footer.isHidden()
        QTest.mouseClick(player.timeline,Qt.MouseButton.LeftButton);assert not player.header.isHidden()
    finally:player.close()


def test_double_click_on_video_toggles_playback(qapp, library, video_factory):
    from test_ui import spin

    library.set_setting('player_compat', True)
    library.import_folder(video_factory('Double click.mp4', 'blue', 10).parent, 'movie')
    player = Player(library)
    try:
        player.open_file(library.query()[0]['files'][0])
        spin(qapp, 300)
        surface = player.canvas.viewport()
        point = surface.rect().center()
        QTest.mouseClick(surface, Qt.MouseButton.LeftButton, pos=point)
        assert player.media.playbackState() == QMediaPlayer.PlaybackState.PlayingState

        QTest.mouseDClick(surface, Qt.MouseButton.LeftButton, pos=point)
        QTest.mouseRelease(surface, Qt.MouseButton.LeftButton, pos=point)
        assert player.media.playbackState() == QMediaPlayer.PlaybackState.PausedState
        assert player.header.isVisible()

        QTest.mouseDClick(player.overlay, Qt.MouseButton.LeftButton, pos=player.overlay.rect().center())
        assert player.media.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        player.native_key('MBTN_LEFT_DBL')
        assert player.media.playbackState() == QMediaPlayer.PlaybackState.PausedState
    finally:
        player.close()
