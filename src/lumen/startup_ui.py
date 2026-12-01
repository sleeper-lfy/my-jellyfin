"""Windows startup/background controls, separate from metadata and data safety."""
import sqlite3
from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import QWidget,QFrame,QVBoxLayout,QMessageBox
from . import design_tokens as tokens, startup
from .management_widgets import Switch, setting_row, text_label


class StartupSettings(QWidget):
    def __init__(self,window):
        super().__init__();self.library=window.library
        outer=QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(tokens.SPACE_12)
        self.startup=Switch('开机自启动');self.startup.setObjectName('windowsStartup')
        self.startup_status=text_label('', 'windowsStartupStatus')
        outer.addWidget(setting_row('开机自启动', self.startup_status, self.startup))
        self.refresh_startup();self.startup.toggled.connect(self.change_startup)
        self._silent_state=self.library.setting(startup.SILENT_START_SETTING,False) is True
        self.silent_startup=Switch('静默启动');self.silent_startup.setObjectName('windowsSilentStartup')
        self.silent_startup.setChecked(self._silent_state)
        reason=startup.unavailable_reason();self.silent_startup.setEnabled(not reason)
        self.silent_status=text_label('开启静默启动后，双击快捷方式首次启动时仅显示托盘。开机自启动始终在后台待机。',
                                      'windowsSilentStartupStatus')
        outer.addWidget(setting_row('启动方式', self.silent_status, self.silent_startup))
        self.silent_startup.toggled.connect(self.change_silent_start)
        card = QFrame()
        card.setObjectName('managementPanel')
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(tokens.SPACE_16, tokens.SPACE_12, tokens.SPACE_16, tokens.SPACE_12)
        card_layout.setSpacing(tokens.SPACE_8)
        card_layout.addWidget(text_label('关闭窗口后', 'managementGroup'))
        behavior = text_label('')
        behavior.setTextFormat(Qt.TextFormat.RichText)
        behavior.setText('<ol style="margin:0"><li>关闭主窗口后继续在托盘运行，已开启的局域网服务和目录监听继续可用。</li>'
                         '<li>双击托盘图标、选择“打开 Lumen”或再次运行快捷方式，可打开主窗口。</li>'
                         '<li>右键托盘图标并选择“退出 Lumen”可完全退出。关闭菜单会保留托盘和后台服务。</li></ol>')
        card_layout.addWidget(behavior)
        outer.addWidget(card)

    def refresh_startup(self):
        self._startup_state=startup.status(self.library.directory.resolve())
        with QSignalBlocker(self.startup):self.startup.setChecked(self._startup_state.enabled)
        self.startup.setEnabled(self._startup_state.supported)
        self.startup_status.setText(self._startup_state.description)

    def change_startup(self,enabled):
        previous=self._startup_state
        try:startup.set_enabled(self.library.directory.resolve(),enabled)
        except startup.StartupError as error:
            self.refresh_startup()
            if not self._startup_state.supported:
                with QSignalBlocker(self.startup):self.startup.setChecked(previous.enabled)
            QMessageBox.warning(self,'未保存自启动设置',str(error));return
        self.refresh_startup()

    def change_silent_start(self,enabled):
        if not self.silent_startup.isEnabled():
            with QSignalBlocker(self.silent_startup):self.silent_startup.setChecked(self._silent_state)
            return
        try:self.library.set_setting(startup.SILENT_START_SETTING,bool(enabled))
        except (sqlite3.Error,OSError,ValueError) as error:
            with QSignalBlocker(self.silent_startup):self.silent_startup.setChecked(self._silent_state)
            QMessageBox.warning(self,'未保存静默启动设置',str(error));return
        self._silent_state=bool(enabled)
        self.silent_status.setText('已保存，下次首次启动生效。双击托盘或再次运行快捷方式可打开主窗口。')
