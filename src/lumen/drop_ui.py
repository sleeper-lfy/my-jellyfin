"""Confirm a Windows shell drop in its catalog context before touching any file."""
from collections import defaultdict, deque
import stat
from pathlib import Path
from threading import Event

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QRadioButton, QScrollArea,
    QVBoxLayout, QWidget,
)

from . import media_libraries as libraries
from . import design_tokens as tokens
from .background import run_background
from .import_ui import accept_path_drop
from .dialogs import existing_directory
from .management_widgets import ManagementDialog, SettingForm, action, text_label, transfer_panel


def drop_context(window, point):
    """Identify the actual drop target, including a home tile or collapsed nav item."""
    widget = window.childAt(point)
    while widget is not None:
        if widget.property('dropLibrary'):
            return widget.property('dropLibrary')
        for key in libraries.KINDS:
            if widget is window.nav_buttons.get(key):
                return key
        for key, tile in window.home_page.tiles.items():
            if widget is tile:
                return key
        widget = widget.parentWidget()
    if window.section in libraries.KINDS:
        if isinstance(window.media_library_id, int):
            return f'library:{window.media_library_id}'
        return window.section
    return None


def collect_paths(event):
    # Qt owns the event and its URLs. Retain only plain local paths for the worker.
    return list(dict.fromkeys(Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile()))


def inspect_paths(paths, job, directory=None):
    from .core import Library, VIDEO_EXTENSIONS
    library = Library(directory, initialize=False) if directory is not None else None
    try:
        if library:
            items = libraries.list_libraries(library)
            watched = [(Path(entry['path']), entry['kind']) for entry in library.setting('watched_folders', [])
                       if entry.get('path')]
        found = []
        for path in paths:
            if job.isInterruptionRequested():
                break
            try:
                mode = path.lstat().st_mode
            except OSError:
                continue
            video = stat.S_ISREG(mode) and path.suffix.lower() in VIDEO_EXTENSIONS
            if not video and not stat.S_ISDIR(mode):
                continue
            owner = None
            if library:
                record = library.db.execute(
                    'SELECT w.kind,m.library_id FROM files f JOIN works w ON w.id=f.work_id '
                    'LEFT JOIN media_library_files m ON m.file_id=f.id WHERE f.path=?', (str(path),)).fetchone()
                if record:
                    owner = f'library:{record["library_id"]}' if record['library_id'] else record['kind']
                else:
                    matched = libraries.owner_for_path(library, path, items=items)
                    if matched is not None:
                        owner = f'library:{matched}'
                    else:
                        kinds = {kind for root, kind in watched if path.is_relative_to(root)}
                        owner = kinds.pop() if len(kinds) == 1 else None
            found.append((path, video, owner))
        return found
    finally:
        if library:
            library.close()


class DropPathReader:
    """Inspect drops in arrival order, independently of the GUI event loop."""

    def __init__(self, window, ready, directory=None):
        self.window = window
        self.ready = ready
        self.directory = directory
        self.pending = deque()
        self.job = None

    @property
    def busy(self):
        return bool(self.job or self.pending)

    def append(self, paths, preferred=None):
        self.pending.append((tuple(paths), preferred))
        self.start_next()

    def cancel(self):
        self.pending.clear()
        if self.job:
            self.job.requestInterruption()
            self.job = None

    def start_next(self):
        if self.job or not self.pending or self.window._closing:
            return
        paths, preferred = self.pending.popleft()

        def complete(rows, error=''):
            if self.job is not current or self.window._closing:
                return
            self.job = None
            self.ready(rows, preferred, error)
            self.start_next()

        current = self.job = run_background(
            self.window, lambda job: inspect_paths(paths, job, self.directory),
            complete, lambda error: complete([], error))


def prepare_preview(directory, requests, job, stale):
    from .core import ImportCancelled, Library
    from .drop_import import build_plan
    plans = []
    library = Library(directory, initialize=False)
    def cancelled():
        return stale.is_set() or job.isInterruptionRequested()
    library.cancelled = cancelled
    try:
        for paths, kind, scope, mode, destination in requests:
            if cancelled():
                break
            plans.append(build_plan(library, paths, kind, scope, mode, destination, cancelled))
    except ImportCancelled:
        return [], ''
    finally:
        library.close()
    return plans, '\n'.join(validate_batch_moves(plans))


def validate_batch_moves(plans):
    issues = [str(error) for plan in plans for error in plan.errors]
    occupied = set()
    for plan in plans:
        paths = set(plan.paths)
        paths.update(move.source for move in plan.moves)
        paths.update(move.target for move in plan.moves)
        for path in paths:
            if any(path.is_relative_to(other) or other.is_relative_to(path) for other in occupied):
                issues.append(f'不同导入组的文件范围重叠，请分别导入：{path}')
                return issues
        occupied.update(paths)
    return issues


class DropBatch:
    def __init__(self, plans):
        self.pending = list(plans)

    def __call__(self, library, progress):
        from .drop_import import execute_plan
        result = {'imported': 0, 'duplicates': 0, 'warnings': [], 'errors': []}
        conflicts = []
        for plan in tuple(self.pending):
            if progress.cancelled():
                result['cancelled'] = True
                break
            try:
                item = execute_plan(library, plan, progress, progress.cancelled)
            except (OSError, ValueError) as error:
                conflicts.append(f'{plan.paths[0]}：{error}')
                continue
            for key in ('imported', 'duplicates'):
                result[key] += item.get(key, 0)
            for key in ('warnings', 'errors'):
                result[key].extend(item.get(key, []))
            if item.get('cancelled'):
                result['cancelled'] = True
                break
            self.pending.remove(plan)
        if conflicts:
            summary = f'已导入 {result["imported"]}，重复 {result["duplicates"]}。以下组需要重新核对：'
            raise ValueError('\n'.join([summary, *conflicts, '在任务中心选择“恢复 / 重试”可重新查看待处理项目。']))
        return result

    def review(self, window):
        for plan in self.pending:
            preferred = plan.kind if plan.media_library_id == libraries.BUILTIN_SCOPE else f'library:{plan.media_library_id}'
            window.confirm_media_drop(plan.paths, preferred)


def show_drop_task_link(window, *, completed=False):
    from PySide6.QtWidgets import QPushButton
    link = getattr(window, 'drop_task_link', None)
    if link is None:
        link = window.drop_task_link = QPushButton('查看任务')
        link.setFlat(True)
        link.setObjectName('dropTaskLink')
        link.setCursor(Qt.CursorShape.PointingHandCursor)
        link.clicked.connect(window.show_tasks)
        link.clicked.connect(link.hide)
        window.status_row.addWidget(link)
        window.drop_link_timer = QTimer(link)
        window.drop_link_timer.setSingleShot(True)
        window.drop_link_timer.timeout.connect(link.hide)
    link.show()
    window.drop_link_timer.stop()
    if completed:
        window.drop_link_timer.start(15000)


class DropGroup(QFrame):
    def __init__(self, dialog, owner, preferred):
        super().__init__()
        self.dialog = dialog
        self.paths = []
        self.owner = owner
        self.layout_row = QVBoxLayout(self)
        self.setObjectName('transferPanel')
        self.layout_row.setContentsMargins(*(tokens.SPACE_12,) * 4)
        self.layout_row.setSpacing(tokens.SPACE_8)
        self.summary = text_label('', 'managementGroup')
        self.layout_row.addWidget(self.summary)
        form = SettingForm()
        form.setVerticalSpacing(tokens.SPACE_8)
        self.target = QComboBox()
        self.target.setFixedHeight(tokens.CONTROL_HEIGHT)
        self.target.setAccessibleName('导入到')
        self.target.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.target.addItem('选择媒体库或分类…', None)
        for key, (name, _, _) in dialog.targets.items():
            self.target.addItem(name, key)
        self.target.setCurrentIndex(max(0, self.target.findData(preferred or owner)))
        form.addRow('导入到', self.target)
        self.directory_row = QWidget()
        row = QHBoxLayout(self.directory_row)
        row.setContentsMargins(0, 0, 0, 0)
        self.directory = QComboBox()
        self.directory.setFixedHeight(tokens.CONTROL_HEIGHT)
        self.directory.setAccessibleName('移动到')
        self.directory.currentTextChanged.connect(self.directory.setToolTip)
        self.directory.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        row.addWidget(self.directory, 1)
        self.choose = action('选择目录…', self.choose_directory)
        row.addWidget(self.choose)
        self.directory_label = QLabel('移动到')
        self.directory_label.setObjectName('settingName')
        self.directory_label.setBuddy(self.directory)
        form.addRow(self.directory_label, self.directory_row)
        self.layout_row.addLayout(form)
        self.target.currentIndexChanged.connect(self.change_target)
        self.directory.currentIndexChanged.connect(dialog.invalidate)
        self.change_target()

    def show_paths(self):
        first = self.paths[0]
        summary = f'{first.name} 等 {len(self.paths)} 项' if len(self.paths) > 1 else first.name
        if self.owner in self.dialog.targets and self.target.currentData() != self.owner:
            summary += f' · 原归属为{self.dialog.targets[self.owner][0]}'
        self.summary.setText(summary)
        self.summary.setToolTip('\n'.join(map(str, self.paths)))

    def change_target(self):
        from .drop_import import target_roots
        entry = self.dialog.targets.get(self.target.currentData())
        roots = target_roots(self.dialog.window.library, entry[1], entry[2]) if entry else []
        self.directory.blockSignals(True)
        self.directory.clear()
        if len(roots) != 1:
            self.directory.addItem('选择目标目录…', None)
        for root in roots:
            self.directory.addItem(str(root), str(root))
        self.directory.blockSignals(False)
        self.directory.setToolTip(self.directory.currentText())
        self.choose.setVisible(bool(entry) and not roots)
        if self.paths:
            self.show_paths()
        self.dialog.invalidate()

    def choose_directory(self):
        directory = existing_directory(self, '选择本次移动的目标目录', self.directory.currentData() or '')
        if directory:
            self.directory.addItem(directory, directory)
            self.directory.setCurrentIndex(self.directory.count() - 1)


class TransferChoice(QRadioButton):
    def hitButton(self, position):
        return self.rect().contains(position)


class DropImportDialog(ManagementDialog):
    def __init__(self, window):
        super().__init__(window, '拖入媒体')
        self.window = window
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(660, 648)
        self.paths = []
        self.groups = {}
        self.known_paths = set()
        self.has_directory = False
        self.reader = DropPathReader(window, self.paths_ready, window.library.directory)
        self.first_preference = None
        self.targets = {kind: (name, kind, None) for kind, name in libraries.KINDS.items()}
        for entry in window.library.db.execute('SELECT id,name,kind FROM media_libraries ORDER BY name COLLATE NOCASE,id'):
            key = f'library:{entry["id"]}'
            self.targets[key] = (entry['name'] + ' · ' + libraries.KINDS[entry['kind']], entry['kind'], entry['id'])
        self.content.addWidget(text_label('导入位置', 'managementGroup'))
        scroll = self.group_scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        self.group_list = QVBoxLayout(body)
        self.group_list.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.group_list.setContentsMargins(0, 0, 0, 0)
        self.group_list.setSpacing(tokens.SPACE_8)
        scroll.setWidget(body)
        self.content.addWidget(scroll, 1)

        self.content.addWidget(text_label('如何处理原文件', 'managementGroup'))
        choices = QVBoxLayout()
        choices.setSpacing(tokens.SPACE_4)
        self.modes = {}
        for key, label, hint in [
            ('reference', '保留原位置', '从当前位置入库，文件保留在原处。'),
            ('folder', '移动整个文件夹', '视频、字幕、海报和其他同目录文件一起移动。'),
            ('files', '仅移动选中的视频', '适用于仅拖入视频文件时，同目录的其他文件留在原处。'),
        ]:
            button = TransferChoice(label)
            button.setObjectName('transferChoice')
            button.setToolTip(hint)
            button.setAccessibleDescription(hint)
            choices.addWidget(button)
            self.modes[key] = button
            button.clicked.connect(self.invalidate)
        self.modes['reference'].setChecked(True)
        self.content.addLayout(choices)
        panel, preview_layout = transfer_panel()
        preview_layout.addWidget(text_label('导入预览', 'managementGroup'))
        self.preview = QPlainTextEdit()
        self.preview.setObjectName('transferPreview')
        self.preview.setMinimumHeight(tokens.SPACE_48)
        self.preview.setReadOnly(True)
        self.preview.setAccessibleName('导入预览')
        self.preview_error = text_label('', 'transferError')
        self.preview_error.hide()
        preview_layout.addWidget(self.preview_error)
        preview_layout.addWidget(self.preview, 1)
        self.content.addWidget(panel, 2)
        self.footer.addWidget(action('取消', self.reject))
        self.footer.addStretch()
        self.confirm = action('开始导入', self.submit, primary=True)
        self.confirm.setDefault(True)
        self.footer.addWidget(self.confirm)

        self.generation = 0
        self.preview_job = None
        self.closed = False
        self.stale = Event()
        self.plans = []
        self.finished.connect(self.stop_preview)
        self.setAcceptDrops(True)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.preview_now)

    def stop_preview(self, *_):
        self.closed = True
        self.reader.cancel()
        self.stale.set()
        self.timer.stop()
        if self.preview_job is not None:
            self.preview_job.requestInterruption()

    def dragEnterEvent(self, event):
        accept_path_drop(event)

    def dragMoveEvent(self, event):
        accept_path_drop(event)

    def dropEvent(self, event):
        if not accept_path_drop(event):
            return
        paths = collect_paths(event)
        if not paths:
            event.ignore()
        else:
            preferred = self.first_preference if not self.groups else None
            if len(self.groups) == 1:
                preferred = next(iter(self.groups))[1]
            self.add_paths(paths, preferred)

    def mode(self):
        return next(key for key, button in self.modes.items() if button.isChecked())

    def add_paths(self, paths, preferred):
        if not self.groups and not self.reader.busy:
            self.first_preference = preferred
        self.reader.append(paths, preferred if preferred in self.targets else None)
        self.invalidate()

    def paths_ready(self, rows, preferred, error):
        if not rows and not self.paths and not self.reader.busy:
            self.reject()
            self.window.import_hint(error or '拖入的内容里没有识别到文件夹或支持的视频文件。')
            return
        touched = set()
        for path, video, owner in rows:
            if path in self.known_paths:
                continue
            self.known_paths.add(path)
            self.has_directory |= not video
            key = (owner, preferred)
            if key not in self.groups:
                group = DropGroup(self, owner, preferred)
                self.groups[key] = group
                self.group_list.addWidget(group)
            group = self.groups[key]
            group.paths.append(path)
            touched.add(group)
            self.paths.append(path)
        for group in touched:
            group.show_paths()
        files_only = not self.has_directory
        self.modes['files'].setEnabled(files_only)
        if not files_only and self.mode() == 'files':
            self.modes['reference'].setChecked(True)
        self.invalidate()
        if not rows and error:
            self.window.import_hint(error)

    def invalidate(self, *_):
        self.stale.set()
        self.generation += 1
        self.plans = []
        self.confirm.setEnabled(False)
        mode = self.mode()
        self.confirm.setText({'reference':'开始导入', 'folder':'移动文件夹并导入', 'files':'移动选中视频并导入'}[mode])
        for group in self.groups.values():
            group.directory_row.setVisible(mode != 'reference')
            group.directory_label.setVisible(mode != 'reference')
        if self.groups:
            first = next(iter(self.groups.values()))
            self.group_scroll.setMinimumHeight(first.sizeHint().height() + 2 * self.group_scroll.frameWidth())
        self.preview_error.hide()
        self.preview.setPlainText('正在核对导入范围…')
        self.timer.start(75)

    def preview_now(self):
        if self.preview_job is not None or self.reader.busy:
            return
        mode = self.mode()
        requests = defaultdict(list)
        for group in self.groups.values():
            entry = self.targets.get(group.target.currentData())
            if not entry:
                self.preview.setPlainText('请选择这些项目要导入的媒体库或分类。')
                return
            destination = group.directory.currentData() if mode != 'reference' else None
            if mode != 'reference' and not destination:
                self.preview.setPlainText('请选择本次移动的目标目录。')
                return
            requests[(entry[1], entry[2], mode, destination)].extend(group.paths)
        work = [(tuple(paths), *key) for key, paths in requests.items()]
        generation = self.generation
        directory = self.window.library.directory
        stale = self.stale = Event()
        self.preview_job = run_background(
            self.window, lambda job: prepare_preview(directory, work, job, stale),
            lambda result: self.preview_ready(generation, *result),
            lambda error: self.preview_ready(generation, [], error),
        )

    def preview_ready(self, generation, plans, problem):
        self.preview_job = None
        if self.closed:
            return
        if generation != self.generation:
            self.timer.start(0)
            return
        lines = []
        for plan in plans:
            if lines:
                lines.append('')
            target = plan.kind if plan.media_library_id == libraries.BUILTIN_SCOPE else f'library:{plan.media_library_id}'
            lines.append(f'{self.targets[target][0]} · 涉及 {plan.video_count} 个视频')
            for move in plan.moves:
                lines.extend((f'原位置  {move.source}', f'目标位置  {move.target}'))
            if plan.moves and self.mode() == 'folder':
                selected = set(plan.paths)
                extra = sum(video not in selected and selected.isdisjoint(video.parents) for video in plan.videos)
                if extra:
                    lines.append(f'文件夹中另有 {extra} 个未选视频也会移动。只搬所选视频可改选“仅移动选中的视频”。')
                lines.append('包含文件夹内的字幕、海报及其他文件。')
            if not plan.moves:
                lines.extend(f'保留原位置：{path}' for path in plan.paths)
        self.preview_error.setText('请调整导入选项后重试' if problem else '')
        self.preview_error.setVisible(bool(problem))
        if problem:
            lines.insert(0, str(problem))
        self.preview.setPlainText('\n'.join(lines))
        self.plans = plans if not problem else []
        self.confirm.setEnabled(bool(self.plans))

    def submit(self):
        if not self.plans:
            return
        plans = tuple(self.plans)
        window = self.window
        def complete(result):
            window.status.setText(f'导入 {result["imported"]} · 重复 {result["duplicates"]} · '
                                  f'失败 {len(result["errors"])} · 警告 {len(result["warnings"])}')
            show_drop_task_link(window, completed=True)
        self.accept()
        window.run_job('拖入媒体', DropBatch(plans), complete)
        show_drop_task_link(window)
