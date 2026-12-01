"""Exercise the shared shell and the existing actions it hosts."""
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QComboBox, QLabel, QMessageBox, QPushButton

from lumen import design_tokens as tokens, media_libraries
from lumen.core import now
from lumen.management_widgets import EmptyPanel, ManagementTable, STATUS_COLOR, Switch
from lumen.media_management_ui import MediaManagement
from lumen.settings import Settings
from lumen.ui import MainWindow


def test_settings_uses_fixed_footer_and_switches_for_the_existing_pages(qapp, tmp_path):
    window = MainWindow(tmp_path / 'settings')
    dialog = Settings(window)
    try:
        dialog.show()
        qapp.processEvents()
        navigation = dialog.navigation
        assert navigation.pages.count() == 10
        assert navigation.group.checkedButton().text() == '启动与后台'
        assert len(dialog.findChildren(QLabel, 'shortcutBadge')) == 4
        assert dialog.findChild(QPushButton, 'managementClose').toolTip() == '关闭窗口'
        startup = dialog.startup_page
        assert isinstance(startup.startup, Switch) and isinstance(startup.silent_startup, Switch)
        assert startup.startup_status.text() != startup.silent_status.text()
        assert '双击快捷方式' in startup.silent_status.text()
        assert startup.silent_status.font().pixelSize() == tokens.AUXILIARY
        assert startup.silent_status.font().weight() == QFont.Weight.Normal
        for index in range(navigation.pages.count()):
            navigation.setCurrentIndex(index)
            qapp.processEvents()
            current = navigation.pages.currentWidget()
            for combo in current.findChildren(QComboBox):
                assert combo.height() == tokens.CONTROL_HEIGHT
            if navigation.actions.isVisible():
                primary = navigation.actions.currentWidget()
                assert primary.height() == tokens.CONTROL_HEIGHT
                assert primary.width() < dialog.width() // 4
                assert primary.parentWidget().parentWidget() is dialog.footer.parentWidget()
        remote = next(switch for switch in dialog.findChildren(Switch) if switch.accessibleName() == '手机遥控')
        QTest.mouseClick(remote, Qt.MouseButton.LeftButton)
        assert window.library.setting('remote_enabled') is True
    finally:
        dialog.close()
        window.close()


def test_task_table_preserves_status_and_toggles_pause(qapp, tmp_path, monkeypatch):
    window = MainWindow(tmp_path / 'tasks')
    events = []
    monkeypatch.setattr(window, 'pause_jobs', events.append)
    window.library.task('fixture', 'background', 'failed', {'title': '资料刷新'}, error='目录暂时无法读取')
    try:
        window.show_tasks()
        dialog = window.tasks_dialog
        table = dialog.findChild(ManagementTable)
        for _ in range(60):
            QTest.qWait(20)
            if table.rowCount():
                break
        assert table.rowCount() == 1
        assert table.verticalHeader().defaultSectionSize() == tokens.TABLE_ROW_HEIGHT
        assert table.horizontalHeader().defaultAlignment() & Qt.AlignmentFlag.AlignLeft
        assert table.item(0, 1).data(STATUS_COLOR) == tokens.DANGER
        assert table.item(0, 3).text() == '目录暂时无法读取'
        table.selectRow(0)
        retry = dialog.findChild(QPushButton, 'managementPrimary')
        assert retry.isEnabled() and retry.height() == 32
        assert retry.mapTo(dialog, QPoint()).y() < table.mapTo(dialog, QPoint()).y()
        QTest.mouseClick(dialog.findChild(Switch), Qt.MouseButton.LeftButton)
        assert events == [True]
        dialog.close()
    finally:
        window.close()


def test_media_library_selection_shows_actions_and_keeps_removal_confirmation(qapp, tmp_path, monkeypatch):
    window = MainWindow(tmp_path / 'media')
    dialog = MediaManagement(window)
    try:
        dialog.select('libraries')
        dialog.show()
        qapp.processEvents()
        panel = dialog.media_libraries
        assert isinstance(panel.list_view.currentWidget(), EmptyPanel)
        assert panel.list_view.currentWidget().title.text() == '还没有自定义媒体库'
        assert panel.migrate_action.isVisible() and panel.migrate_hint.isVisible()
        directory = tmp_path / 'documentaries'
        directory.mkdir()
        entry = media_libraries.save(window.library, '纪录片', 'movie', {'roots': [{'path': str(directory)}]})
        window.library.set_setting(f"media-library-scan:{entry['id']}", {'updated': now(), 'status': 'done'})
        panel.reload()
        panel.table.selectRow(0)
        assert panel.identifier() == entry['id']
        assert panel.table.item(0, 2).text() == '1 个'
        assert panel.table.item(0, 4).data(STATUS_COLOR) == tokens.SUCCESS
        assert all(control.isVisible() for control in panel.selection_actions)
        assert str(directory) in panel.report.toPlainText()
        calls = []
        monkeypatch.setattr(QMessageBox, 'question', lambda *args: calls.append(args) or QMessageBox.StandardButton.No)
        panel.findChild(QPushButton, 'managementDanger').click()
        assert len(calls) == 1 and media_libraries.get(window.library, entry['id'])['name'] == '纪录片'
    finally:
        dialog.close()
        window.close()
