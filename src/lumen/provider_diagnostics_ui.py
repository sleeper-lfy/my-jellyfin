from PySide6.QtCore import QObject, QThreadPool, Signal, Slot

from .management_widgets import action
from .provider_diagnostics import check_connection


class ProviderConnectionTest(QObject):
    finished = Signal(str)

    def __init__(self, widget, form, library, provider, status):
        super().__init__(widget)
        self.status = status
        self.finished.connect(self.show_result)
        self.button = action('测试连接', lambda: self.start(provider, widget.token.text(), library.setting('proxy', '')))
        form.addRow(self.button)

    def start(self, provider, token, proxy):
        self.button.setEnabled(False)
        self.status.setText('正在测试连接…')

        def probe():
            try:
                result = check_connection(provider, token, proxy)
            except ValueError as error:
                result = str(error)
            except Exception:
                result = '连接测试未完成，请检查来源和代理设置。'
            try:
                self.finished.emit(result)
            except RuntimeError:
                pass  # The settings page has already closed.

        QThreadPool.globalInstance().start(probe)

    @Slot(str)
    def show_result(self, result):
        self.status.setText(result)
        self.button.setEnabled(True)
