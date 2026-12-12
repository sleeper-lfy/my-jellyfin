"""Desktop discovery downloads shared by the poster grid and the detail hero."""
from pathlib import Path
from uuid import uuid4

from .presentation import display_title
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QWidget,
)

from . import design_tokens as tokens
from .artwork import detail_sources, refresh_details
from .components import icon
from .dialogs import existing_directory
from .management_widgets import ManagementDialog, SettingForm, action, compact_controls, text_label, transfer_panel
from .downloads import (
    FOLDERS, download_choices, download_target, download_to_library,
    external_download_target, import_download_folder, launch_magnet,
)


def preference_key(kind):
    return 'discovery-download-library:' + kind


def external_pending(library, work):
    return library.setting('discovery-external-pending:' + str(work['id']), False) or (
        not work['files'] and library.setting('external-download-target:' + str(work['id'])))


def remembered_choice(library, work, choices):
    saved = library.setting(preference_key(work['kind']))
    return next((row for row in choices if row['kind'] == work['kind'] and
                 row['media_library_id'] == saved), None)


class DownloadDialog(ManagementDialog):
    def __init__(self, window, work, entries, choices, saved, selected_entry=None):
        super().__init__(window, '下载影片')
        self.setMinimumWidth(460)
        self.resize(600, 384)
        self.library, self.work, self.target = window.library, work, None
        heading = QHBoxLayout()
        heading.setSpacing(tokens.SPACE_12)
        symbol = QLabel()
        symbol.setObjectName('transferIcon')
        symbol.setPixmap(icon('movie', tokens.ACCENT_TEXT).pixmap(tokens.SPACE_24))
        symbol.setFixedSize(tokens.PRIMARY_HEIGHT, tokens.PRIMARY_HEIGHT)
        symbol.setAlignment(Qt.AlignmentFlag.AlignCenter)
        heading.addWidget(symbol)
        heading.addWidget(text_label(display_title(work), 'transferTitle'), 1)
        self.content.addLayout(heading)
        panel, fields = transfer_panel()
        self.content.addWidget(panel)
        form = SettingForm()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        fields.addLayout(form)
        self.resource = QComboBox()
        self.resource.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.resource.setAccessibleName('下载资源')
        for index, entry in enumerate(entries):
            method = entry.get('method', work['metadata'].get('download_method'))
            name = entry.get('description') or f'资源 {index + 1}'
            self.resource.addItem(('磁力 · ' if method == 'magnet' else '直链 · ') + name, index)
        if selected_entry in entries:
            self.resource.setCurrentIndex(entries.index(selected_entry))
        form.addRow('下载资源', self.resource)
        self.destination = QComboBox()
        self.destination.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.destination.setAccessibleName('入库媒体库')
        for choice in choices:
            self.destination.addItem(choice['label'], choice)
        default = saved or next(row for row in choices if row['kind'] == work['kind'])
        self.destination.setCurrentIndex(choices.index(default))
        form.addRow('入库媒体库', self.destination)
        row = QHBoxLayout()
        self.directory = QLineEdit()
        self.directory.setAccessibleName('保存位置')
        self.directory.textChanged.connect(self.directory.setToolTip)
        row.setSpacing(tokens.SPACE_8)
        row.addWidget(self.directory, 1)
        browse = action('浏览…', self.browse)
        browse.setIcon(icon('folder', tokens.TEXT_SECONDARY))
        row.addWidget(browse)
        form.addRow('保存位置', row)
        self.remember = QCheckBox('记住此类型的默认媒体库')
        self.remember.setMinimumHeight(tokens.CONTROL_HEIGHT)
        fields.addWidget(self.remember)
        self.error = text_label('', 'transferError')
        self.error.hide()
        fields.addWidget(self.error)
        self.content.addStretch()
        self.footer.addWidget(action('取消', self.reject))
        self.footer.addStretch()
        start = action('开始下载', self.accept, primary=True)
        start.setIcon(icon('arrow-down', tokens.ON_ACCENT))
        start.setDefault(True)
        self.footer.addWidget(start)
        compact_controls(self.surface)
        self.destination.currentIndexChanged.connect(self.choose_directory)
        self.choose_directory()

    def browse(self):
        path = existing_directory(self, '选择此次下载的保存位置', self.directory.text())
        if path:
            self.directory.setText(path)

    def resolve(self, directory=None):
        choice = self.destination.currentData()
        return download_target(self.library, self.work['id'], kind=choice['kind'],
                               media_library_id=choice['media_library_id'], directory=directory)

    def choose_directory(self):
        try:
            self.directory.setText(self.resolve()['directory'])
            self.error.hide()
        except (ValueError, OSError) as error:
            self.directory.clear()
            self.error.setText(str(error))
            self.error.show()
        self.remember.setEnabled(self.destination.currentData()['kind'] == self.work['kind'])

    def accept(self):
        try:
            directory = self.directory.text().strip()
            if not Path(directory).is_absolute():
                raise ValueError('请选择绝对路径作为保存位置')
            self.target = self.resolve(directory)
        except (ValueError, OSError) as error:
            self.error.setText(str(error))
            self.error.show()
            return
        super().accept()


class DiscoveryDownloads:
    def __init__(self, window):
        self.window = window
        self.pending = {}

    def busy_text(self, work_id):
        entry = self.pending.get(work_id)
        if entry is None:
            return ''
        identifier, label = entry
        if identifier not in self.window._job_resources:
            return ''
        job = next((job for job in self.window.jobs if job.task_identifier == identifier), None)
        if job is None:
            return '已排队'
        fraction = getattr(job, 'ui_progress', None)
        return label if fraction is None else f'{label} {fraction:.0%}'

    def card_labels(self):
        library = self.window.library
        choices = download_choices(library, {'kind': 'movie', 'files': []})
        labels = {}
        for kind in FOLDERS:
            saved = remembered_choice(library, {'kind': kind}, choices)
            if saved:
                name = saved['label'].removeprefix('自带媒体库 · ') if saved['media_library_id'] == 'builtin' else saved['label'].rsplit(' · ', 1)[0]
                labels[kind] = '下载到 ' + name
            else:
                labels[kind] = '下载…'
        return labels

    def label_cards(self, records):
        labels = self.card_labels()
        pending_external = {key.partition(':')[2] for key, in self.window.library.db.execute(
            "SELECT key FROM settings WHERE key GLOB 'external-download-target:*'")}
        awaiting_check = {key.partition(':')[2] for key, in self.window.library.db.execute(
            "SELECT key FROM settings WHERE key GLOB 'discovery-external-pending:*' AND value='true'")}
        for record in records:
            kind = record.get('kind')
            if kind not in labels:
                continue
            identifier = str(record['id'])
            if identifier in awaiting_check or (not record['files'] and identifier in pending_external):
                record['_download'] = '检查并入库'
            elif record['files']:
                record['_download'] = '已入库'
            else:
                record['_download'] = labels[kind]

    def update_card_labels(self):
        cards = self.window.cards
        records = [cards.item(i).data(Qt.ItemDataRole.UserRole) for i in range(cards.count())]
        self.label_cards(records)
        for index, updated in enumerate(records):
            item = cards.item(index)
            if item.data(Qt.ItemDataRole.UserRole) != updated:
                item.setData(Qt.ItemDataRole.UserRole, updated)

    def job(self, work_id, title, label, worker, done):
        identifier = uuid4().hex
        self.pending[work_id] = (identifier, label)

        def complete(result):
            self.pending.pop(work_id, None)
            done(result)

        self.window.run_job(title, worker, complete, _identifier=identifier,resource='download')
        self.window.cards.viewport().update()

    def update_status(self):
        if not self.pending:
            return
        self.window.cards.viewport().update()
        page = self.window.detail_page
        if page and hasattr(page, 'hero_download'):
            page.hero_download.update_status(self.busy_text(page.work_id))
        for work_id, (identifier, label) in tuple(self.pending.items()):
            if identifier not in self.window._job_resources:
                self.pending.pop(work_id)

    def start(self, work_id, choose=False, selected_entry=None, fetch=True):
        window = self.window
        busy = self.busy_text(work_id)
        if busy:
            window.status.setText(busy)
            return
        library = window.library
        try:
            work = library.work(work_id)
        except ValueError as error:
            window.status.setText(str(error))
            return
        if work['kind'] not in FOLDERS:
            return
        if not choose and selected_entry is None:
            if external_pending(library, work):
                self.check_external(work_id)
                return
            if work['files']:
                if window.detail_page is None or window.detail_page.work_id != work_id:
                    window.open_details(work_id)
                return
        entries = work['metadata'].get('download_url') or []
        if selected_entry is not None and selected_entry not in entries:
            window.status.setText('资源已变化，请重新选择')
            return
        if not entries:
            if fetch and detail_sources(library, work_id):
                def loaded(result):
                    try:
                        available = library.work(work_id)['metadata'].get('download_url')
                    except ValueError as error:
                        window.status.setText(str(error))
                        return
                    if not available:
                        window.status.setText('；'.join(result.get('errors', [])) or '来源暂无可下载资源')
                        return
                    if window.section == 'discover' and (not window.detail_page or window.detail_page.work_id == work_id):
                        self.start(work_id, choose, fetch=False)
                self.job(work_id, '获取下载资源', '获取资源中', lambda lib, progress: refresh_details(lib, work_id, progress), loaded)
            else:
                window.status.setText('来源暂无可下载资源')
            return
        choices = download_choices(library, work)
        saved = remembered_choice(library, work, choices)
        index = entries.index(selected_entry) if selected_entry is not None else 0
        target = None
        if not choose and saved and (selected_entry is not None or len(entries) == 1):
            try:
                target = download_target(library, work_id, kind=saved['kind'], media_library_id=saved['media_library_id'])
            except (ValueError, OSError):
                pass  # The configured directory may now belong to a different library.
        if target is None:
            dialog = DownloadDialog(window, work, entries, choices, saved, selected_entry)
            if not dialog.exec():
                return
            target = dialog.target
            index = dialog.resource.currentIndex()
            if dialog.remember.isEnabled():
                selected = target['media_library_id']
                if dialog.remember.isChecked() and library.setting(preference_key(work['kind'])) != selected:
                    library.set_setting(preference_key(work['kind']), selected)
                    self.update_card_labels()
        entry = entries[index]
        magnet = entry.get('method', work['metadata'].get('download_method')) == 'magnet'

        def transfer(lib, progress):
            if magnet:
                return launch_magnet(lib, work_id, index, expected_url=entry['url'], **target)
            return download_to_library(lib, work_id, index, progress, progress.cancelled, expected_url=entry['url'], **target)

        def done(result):
            if magnet:
                library.set_setting('discovery-external-pending:' + str(work_id), True)
                if window.section == 'discover':
                    self.update_card_labels()
            window.reload_details(work_id)
            if magnet:
                message = '已交给' + result['client'] + '，完成后点击「检查并入库」'
                if not result['directory_sent']:
                    QApplication.clipboard().setText(result['directory'])
                    message += '。请在下载器中粘贴已复制的保存目录'
                window.status.setText(message)
            else:
                window.status.setText('下载完成并已入库：' + result['path'])

        self.job(work_id, '启动磁力下载器' if magnet else '直接下载并入库', '启动下载器' if magnet else '下载中', transfer, done)

    def check_external(self, work_id):
        window = self.window
        busy = self.busy_text(work_id)
        if busy:
            window.status.setText(busy)
            return
        try:
            target = external_download_target(window.library, work_id)
        except (ValueError, OSError) as error:
            window.status.setText(str(error))
            return

        def complete(result):
            if (result['imported'] or result['duplicates']) and not result['errors']:
                window.library.set_setting('discovery-external-pending:' + str(work_id), False)
                if window.section == 'discover':
                    self.update_card_labels()
            window.reload_details(work_id)
            summary = f"新增 {result['imported']} · 已入库 {result['duplicates']} · 待检查 {len(result['errors'])}"
            if result['errors']:
                QMessageBox.warning(window, '部分下载尚未入库', '\n'.join(item['reason'] for item in result['errors'][:5]))
            if not (result['imported'] or result['duplicates'] or result['errors']):
                summary = '尚未找到视频，请在外部下载器完成后再检查'
            window.status.setText(summary)

        self.job(work_id, '检查下载文件并入库', '检查中',
                 lambda lib, p: import_download_folder(lib, work_id, p, p.cancelled, **target), complete)

class DownloadButton(QWidget):
    def __init__(self, window, work):
        super().__init__()
        controller = window.discovery_downloads
        work_id = work['id']
        external = external_pending(window.library, work)
        if external:
            self.label = '检查并入库'
        elif work['files']:
            self.label = '选择下载资源…'
        else:
            self.label = controller.card_labels()[work['kind']]
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(tokens.SPACE_4)
        self.main = QPushButton()
        self.main.setObjectName('primary')
        self.main.setFixedHeight(tokens.PRIMARY_HEIGHT)
        self.main.setMaximumWidth(tokens.SPACE_48 * 4)
        self.main.setToolTip(self.label)
        self.main.setAccessibleName(self.label)
        self.main.clicked.connect(lambda: controller.start(work_id, choose=bool(work['files'] and not external)))
        layout.addWidget(self.main)
        self.options = QPushButton(icon('chevron'), '')
        self.options.setFixedSize(tokens.CONTROL_HEIGHT, tokens.PRIMARY_HEIGHT)
        self.options.setToolTip('选择下载资源与媒体库')
        self.options.setAccessibleName(self.options.toolTip())
        self.options.clicked.connect(lambda: controller.start(work_id, choose=True))
        layout.addWidget(self.options)
        self.update_status(controller.busy_text(work_id))

    def update_status(self, busy):
        label = self.main.fontMetrics().elidedText(self.label, Qt.TextElideMode.ElideRight,
                                                  self.main.maximumWidth() - tokens.SPACE_32)
        self.main.setText(busy or label)
        self.main.setEnabled(not busy)
        self.options.setEnabled(not busy)
