"""PC settings for the optional Bangumi source."""
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QLineEdit, QWidget

from . import bangumi
from .management_widgets import SettingForm, Switch, action, setting_row, text_label
from .provider_diagnostics_ui import ProviderConnectionTest


class BangumiSettings(QWidget):
    def __init__(self, library):
        super().__init__()
        config = bangumi.settings(library)
        form = SettingForm(self)
        form.addRow(text_label('启用后，可在电视剧型自定义媒体库中选择 Bangumi。使用中文名或日文原名匹配，也可以粘贴 Bangumi 条目链接。'))
        self.token = QLineEdit(config.get('token', ''))
        self.token.setObjectName('bangumiToken')
        self.token.setEchoMode(QLineEdit.EchoMode.Password)
        self.token.setMaxLength(4096)
        form.addRow('个人访问令牌', self.token)

        self.enabled = Switch('启用 Bangumi')
        self.enabled.setChecked(bool(config.get('enabled')))
        form.addRow(setting_row('启用 Bangumi', '支持关键词搜索动画。R18 条目的可见性由 Bangumi 账号权限决定。', self.enabled))
        form.addRow(action('创建 Bangumi 个人访问令牌', lambda: QDesktopServices.openUrl(QUrl('https://next.bgm.tv/demo/access-token/create'))))
        form.addRow(text_label('令牌保存在本机数据库及其备份中，仅发送至 api.bgm.tv。'))
        self.status = text_label('')
        form.addRow(self.status)
        self.connection_test = ProviderConnectionTest(self, form, library, bangumi.ID, self.status)

        def persist():
            try:
                bangumi.save_settings(library, self.token.text(), self.enabled.isChecked())
            except ValueError as error:
                self.status.setText(str(error))
            else:
                self.status.setText('已保存。可在对应媒体库的刮削来源中选择 Bangumi。'
                                    if self.enabled.isChecked() else '已保存，Bangumi 当前停用。')

        self.save_action = action('保存 Bangumi 设置', persist, primary=True)
