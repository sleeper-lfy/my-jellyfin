from pathlib import Path
from PySide6.QtCore import QMimeData, QPoint, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import QMessageBox
from lumen.drop_ui import DropImportDialog
from lumen.import_ui import ImportDialog
from lumen.ui import MainWindow
from test_pc_stability import until


def drag_event(paths, cls=QDragEnterEvent):
    mime = QMimeData();mime.setUrls([QUrl.fromLocalFile(p) for p in paths])
    event = cls(QPoint(20, 20), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    event._mime_ref = mime
    return event


class FakeBox:
    StandardButton = QMessageBox.StandardButton
    messages = []

    @staticmethod
    def information(*args):
        FakeBox.messages.append(' '.join(str(a) for a in args[1:]))


def test_drag_enter_accepts_urls_without_disk_probe(qapp, tmp_path, monkeypatch):
    window = MainWindow(tmp_path/'drag-ui')
    probed = []
    monkeypatch.setattr(Path, 'is_dir', lambda self: probed.append(str(self)) or False)
    try:
        event = drag_event([str(tmp_path)])
        window.dragEnterEvent(event)
        assert event.isAccepted()
        assert not [p for p in probed if p.startswith(str(tmp_path))]
    finally:
        monkeypatch.undo();window.close()


def test_drop_opens_dialog_and_handles_files_and_errors(qapp, tmp_path, monkeypatch):
    window = MainWindow(tmp_path/'drop-ui')
    shown = []
    real_init = DropImportDialog.__init__
    def count_dialog(dialog, window):
        real_init(dialog, window)
        shown.append(True)
    monkeypatch.setattr(DropImportDialog, '__init__', count_dialog)
    messages = []
    monkeypatch.setattr(MainWindow, 'import_hint', lambda self, text: messages.append(text))
    folder = tmp_path/'a folder';folder.mkdir()
    try:
        window.dropEvent(drag_event([str(tmp_path/'vanished')], QDropEvent))
        until(qapp, lambda: len(messages) == 1)
        assert '没有识别到文件夹' in messages[-1] and window.drop_form is None
        window.dropEvent(drag_event([str(tmp_path/'file.txt')], QDropEvent))
        until(qapp, lambda: len(messages) == 2)
        assert '没有识别到文件夹' in messages[-1]
        window.dropEvent(drag_event([str(folder)], QDropEvent))
        dialog = window.drop_form
        until(qapp, lambda: dialog.paths == [folder])
        assert dialog.isVisible()
        assert dialog.mode() == 'reference'
        assert not next(iter(dialog.groups.values())).target.currentData()
        assert not dialog.confirm.isEnabled()
        window.dropEvent(drag_event([str(folder)], QDropEvent))
        assert len(shown) == 3 and dialog.paths == [folder]
        dialog.showMinimized()
        window.dropEvent(drag_event([str(folder)], QDropEvent))
        assert not dialog.isMinimized() and dialog.isVisible()
        dialog.reject()
        window.import_path(str(folder))
        assert isinstance(window.import_form, ImportDialog) and window.import_form.isVisible()
    finally:
        window.close()


def test_current_named_library_confirms_mixed_parent_once_and_moves_only_after_submit(qapp, tmp_path):
    from lumen import media_libraries
    from test_pc_stability import until
    window = MainWindow(tmp_path/'library')
    source = tmp_path/'inbox'/'mixed'
    source.mkdir(parents=True)
    selected = source/'One.mp4'
    sibling = source/'Two.mkv'
    selected.write_bytes(b'first')
    sibling.write_bytes(b'second')
    target = tmp_path/'movies'
    target.mkdir()
    named = media_libraries.save(window.library, '家庭收藏', 'movie', {'roots': [{'path':str(target)}]})
    try:
        window.refresh_media_libraries()
        window.open_media_library(named['id'])
        window.dropEvent(drag_event([str(selected)], QDropEvent))
        dialog = window.drop_form
        until(qapp, lambda: bool(dialog.groups))
        group = next(iter(dialog.groups.values()))
        assert group.target.currentData() == f'library:{named["id"]}'
        assert dialog.mode() == 'reference'
        dialog.modes['folder'].click()
        until(qapp, dialog.confirm.isEnabled)
        assert '另有 1 个未选视频' in dialog.preview.toPlainText()
        assert str(target/'mixed') in dialog.preview.toPlainText()
        assert selected.is_file() and not (target/'mixed').exists()
        dialog.modes['files'].click()
        until(qapp, dialog.confirm.isEnabled)
        assert str(target/'One.mp4') in dialog.preview.toPlainText()
        dialog.confirm.click()
        until(qapp, lambda:not window.jobs and not window._auxiliary_jobs)
        assert sibling.is_file() and not selected.exists() and (target/'One.mp4').is_file()
        assert window.media_library_id == named['id']
        assert len(window.library.query({'media_library_id': named['id']})) == 1
    finally:
        window.close()


def test_home_groups_known_roots_and_explicit_targets_use_drop_coordinates(qapp, tmp_path):
    from lumen import media_libraries
    from lumen.drop_ui import drop_context
    from test_pc_stability import spin, until
    window = MainWindow(tmp_path/'library')
    files = []
    named = []
    for i in range(2):
        folder = tmp_path/f'root-{i}'
        folder.mkdir()
        video = folder/f'Film{i}.mkv'
        video.write_bytes(bytes([i]))
        files.append(str(video))
        named.append(media_libraries.save(window.library, f'收藏{i}', 'movie', {'roots':[{'path':str(folder)}]}))
    try:
        window.show()
        window.refresh_media_libraries()
        window.navigate('home')
        spin(qapp)
        nav = window.nav_buttons['vr']
        assert drop_context(window, nav.mapTo(window, nav.rect().center())) == 'vr'
        window.dropEvent(drag_event(files, QDropEvent))
        dialog = window.drop_form
        until(qapp, lambda: len(dialog.groups) == 2)
        assert {group.target.currentData() for group in dialog.groups.values()} == {
            f'library:{entry["id"]}' for entry in named}
        until(qapp, dialog.confirm.isEnabled)
        assert len(dialog.plans) == 2
        dialog.reject()
        assert not window.library.query() and all(Path(path).exists() for path in files)
    finally:
        window.close()


def test_named_sidebar_drop_uses_visible_target_before_restoring_collapsed_sidebar(qapp, tmp_path):
    from lumen import media_libraries
    from test_pc_stability import spin
    window = MainWindow(tmp_path/'data')
    folder = tmp_path/'incoming'
    folder.mkdir()
    movie = folder/'clip.mp4'
    movie.write_bytes(b'clip')
    selected = media_libraries.save(window.library, '家庭电影', 'movie', {'roots': []})
    try:
        window.refresh_media_libraries()
        window.show()
        window.navigate('home')
        if window.drawer.expanded:
            window.toggle_sidebar()
        collapsed_width = window.drawer.width()
        window.dragEnterEvent(drag_event([str(movie)]))
        spin(qapp)
        key = 'library:' + str(selected['id'])
        control = window.drawer.library_drops[key]
        point = control.mapTo(window, control.rect().center())
        assert control.isVisible() and window.drawer.width() > collapsed_width
        event = drag_event([str(movie)], QDropEvent)
        drop = QDropEvent(point, event.possibleActions(), event.mimeData(),
                          Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        window.dropEvent(drop)
        dialog = window.drop_form
        until(qapp, lambda: bool(dialog.groups))
        assert next(iter(dialog.groups.values())).target.currentData() == key
        assert not control.isVisible() and window.drawer.width() == collapsed_width
        dialog.reject()
        assert movie.exists()
    finally:
        window.close()


def test_changed_folder_batch_can_review_just_the_failed_group(qapp, tmp_path):
    import pytest
    from lumen.drop_import import build_plan
    from lumen.drop_ui import DropBatch
    from test_pc_stability import until
    window = MainWindow(tmp_path/'library')
    target = tmp_path/'Movies'
    target.mkdir()
    window.library.set_setting('partition:movie', {'destination':str(target)})
    plans = []
    for name in ('Changed', 'Unchanged'):
        folder = tmp_path/'Inbox'/name
        folder.mkdir(parents=True)
        video = folder/(name+'.mp4')
        video.write_bytes(name.encode())
        plans.append(build_plan(window.library, [video], 'movie', mode='folder', destination=target))
    (plans[0].paths[0].parent/'late.srt').write_text('new subtitle')
    batch = DropBatch(plans)
    def progress(*args):
        pass
    progress.cancelled = lambda:False
    try:
        with pytest.raises(ValueError, match='重新核对'):
            batch(window.library, progress)
        assert batch.pending == [plans[0]]
        assert plans[0].paths[0].exists()
        assert (target/'Unchanged'/'Unchanged.mp4').is_file()
        batch.review(window)
        dialog = window.drop_form
        until(qapp, lambda: dialog.paths == list(plans[0].paths))
        assert dialog.mode() == 'reference'
        until(qapp, dialog.confirm.isEnabled)
        dialog.reject()
    finally:
        window.close()


def test_shift_drop_cancel_preserves_source_and_never_reports_move(qapp, tmp_path):
    from PySide6.QtGui import QDragMoveEvent
    window = MainWindow(tmp_path/'library')
    source = tmp_path/'original.mp4'
    source.write_bytes(b'original')
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(source))])
    copy, move, link = Qt.DropAction.CopyAction, Qt.DropAction.MoveAction, Qt.DropAction.LinkAction

    def event(cls, allowed):
        return cls(QPoint(20, 20), allowed, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier)

    try:
        for allowed, expected in ((move, Qt.DropAction.IgnoreAction), (copy | move, copy), (move | link, link)):
            for cls, method in ((QDragEnterEvent, 'dragEnterEvent'), (QDragMoveEvent, 'dragMoveEvent'), (QDropEvent, 'dropEvent')):
                drag = event(cls, allowed)
                getattr(window, method)(drag)
                assert drag.isAccepted() == (expected != Qt.DropAction.IgnoreAction)
                assert drag.dropAction() == expected
            if expected == Qt.DropAction.IgnoreAction:
                assert not getattr(window, 'drop_form', None)
                continue
            dialog = window.drop_form
            extra = event(QDropEvent, allowed)
            dialog.dropEvent(extra)
            assert extra.dropAction() == expected
            dialog.reject()
            assert source.read_bytes() == b'original'
            assert not window.jobs
    finally:
        window.close()


def test_stalled_volume_does_not_block_window_and_cancel_discards_pending_drops(qapp, tmp_path, monkeypatch):
    import threading
    from PySide6.QtCore import QTimer

    window = MainWindow(tmp_path/'library')
    first, second = tmp_path/'slow.mp4', tmp_path/'queued.mkv'
    first.write_bytes(b'slow')
    second.write_bytes(b'queued')
    original = Path.lstat
    entered = threading.Event()
    release = threading.Event()
    probed = []

    def slow_stat(path):
        if path in (first, second):
            probed.append(path)
            assert threading.current_thread() is not threading.main_thread()
            if path == first:
                entered.set()
                assert release.wait(3)
        return original(path)

    monkeypatch.setattr(Path, 'lstat', slow_stat)
    try:
        for manual in (False, True):
            entered.clear()
            release.clear()
            probed.clear()
            if manual:
                window.import_dialog()
                form = window.import_form
                form.dropEvent(drag_event([str(first)], QDropEvent))
            else:
                window.dropEvent(drag_event([str(first)], QDropEvent))
                form = window.drop_form
            until(qapp, entered.is_set)
            form.dropEvent(drag_event([str(second)], QDropEvent))
            assert not form.confirm.isEnabled()
            ticks = []
            QTimer.singleShot(0, lambda: ticks.append(True))
            until(qapp, lambda: bool(ticks))
            form.reject()
            release.set()
            until(qapp, lambda: not window._auxiliary_jobs)
            assert probed == [first]
            if manual:
                window.import_dialog()
                assert not form.path.text() and not form.pending
            else:
                assert window.drop_form is None
            assert not window.jobs
    finally:
        release.set()
        window.close()
