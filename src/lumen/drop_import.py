"""Plan Explorer drops without changing disk, then apply the user's confirmed scope."""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import stat

from . import media_libraries as libraries
from .core import MOVE_STAGING_PREFIXES, VIDEO_EXTENSIONS, check_cancelled, in_move_staging
from .drop_moves import entry_identity
from .downloads import FOLDERS, default_download_root


@dataclass(frozen=True)
class Move:
    source: Path
    target: Path


@dataclass(frozen=True)
class DropPlan:
    paths: tuple[Path, ...]
    kind: str
    media_library_id: int | str
    mode: str
    destination: Path | None
    moves: tuple[Move, ...]
    videos: tuple[Path, ...]
    snapshot: bytes
    move_entries: dict
    errors: tuple[str, ...]

    @property
    def video_count(self):
        return len(self.videos)


def target_roots(library, kind, media_library_id=None):
    if kind not in libraries.KINDS:
        raise ValueError('请选择媒体分类')
    if media_library_id not in (None, libraries.BUILTIN_SCOPE):
        item = libraries.get(library, media_library_id)
        if item['kind'] != kind:
            raise ValueError('媒体库类型与所选分类不一致')
        config = item['config']
        if config.get('destination'):
            return [config['destination']]
        return [root['path'] for root in config['roots']]
    rule = library.setting('partition:' + kind, {})
    if rule.get('destination'):
        return [rule['destination']]
    roots = [entry['path'] for entry in library.setting('watched_folders', []) if entry['kind'] == kind]
    if not roots and kind in FOLDERS:
        roots.append(str(default_download_root(library, kind)))
    return list(dict.fromkeys(roots))


def _is_link(info):
    return (stat.S_ISLNK(info.st_mode)
            or bool(getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT))


def _canonical(value):
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise ValueError('请选择完整的绝对路径')
    for ancestor in (path, *path.parents):
        try:
            info = ancestor.lstat()
        except FileNotFoundError:
            continue
        if _is_link(info):
            raise ValueError('请直接选择本地目录，路径中含有链接：' + str(ancestor))
    return path.resolve()


def _outermost(paths):
    paths = dict.fromkeys(paths)
    return tuple(p for p in paths if paths.keys().isdisjoint(p.parents))


def _inside(path, roots):
    return path in roots or not roots.isdisjoint(path.parents)


def _moved(path, moves):
    if moves:
        for ancestor in (path, *path.parents):
            if ancestor in moves:
                return moves[ancestor] / path.relative_to(ancestor)
    return path


def _scan(roots, move_entries, videos, digest, cancelled):
    """Capture the confirmed contents including sidecars and empty directories."""
    for root in roots:
        entries = move_entries.get(root)
        stack = [root]
        while stack:
            check_cancelled(cancelled)
            path = stack.pop()
            info = path.lstat()
            if _is_link(info):
                if entries is not None:
                    raise ValueError('文件夹包含链接，无法整体移动：' + str(path))
                continue
            directory = stat.S_ISDIR(info.st_mode)
            if directory and path.name.startswith(MOVE_STAGING_PREFIXES):
                if entries is not None:
                    raise ValueError('文件夹中仍有文件正在移动，请稍后重试')
                continue
            if directory:
                stack.extend(sorted(path.iterdir(), reverse=True))
            elif stat.S_ISREG(info.st_mode):
                if path.suffix.lower() in VIDEO_EXTENSIONS:
                    videos.append(path)
            elif entries is not None:
                raise ValueError('文件夹中有无法安全移动的文件：' + str(path))
            # Reference imports do not move sidecars. Explorer thumbnail updates
            # must not invalidate an unchanged set of selected videos.
            if entries is None and not directory and path.suffix.lower() not in VIDEO_EXTENSIONS:
                continue
            identity = entry_identity(info)
            digest.update(os.fsencode(path))
            digest.update(repr(identity).encode())
            if entries is not None:
                entries[path.relative_to(root)] = identity


def _records(library, paths):
    paths = list(dict.fromkeys(str(path) for path in paths))
    for offset in range(0, len(paths), 400):
        batch = paths[offset:offset+400]
        marks = ','.join('?' for _ in batch)
        yield from library.db.execute(
            f'''SELECT f.id,f.work_id,f.path,f.root,m.library_id,w.kind,
                EXISTS(SELECT 1 FROM sessions WHERE file_id=f.id AND ended IS NULL) AS playing
                FROM files f JOIN works w ON w.id=f.work_id
                LEFT JOIN media_library_files m ON m.file_id=f.id WHERE f.path IN ({marks})''', batch)


def _check_scope(library, videos, moves, selected, kind, scope, items):
    for path in videos:
        new_path = _moved(path, moves)
        target_owner = libraries.owner_for_path(library, new_path, items=items)
        if target_owner is not None and target_owner != scope:
            raise ValueError('文件位置属于另一媒体库：' + str(new_path))
        if path != new_path and not _inside(path, selected):
            source_owner = libraries.owner_for_path(library, path, items=items)
            if source_owner is not None and source_owner != scope:
                raise ValueError('文件夹内还有其他库的视频，请改用“只移动选中的视频”：' + str(path))
    targets = {_moved(p, moves) for p in videos} - set(videos)
    for row in _records(library, (*videos, *targets)):
        path = Path(row['path'])
        if path in targets:
            raise ValueError('目标位置已有媒体记录：' + str(path))
        owner = row['library_id'] or libraries.BUILTIN_SCOPE
        moving = path != _moved(path, moves)
        if row['kind'] != kind or (owner != scope and not moving):
            raise ValueError('文件已登记在其他媒体库或分类：' + str(path))
        if moving and owner != scope and not _inside(path, selected):
            raise ValueError('文件夹中还有其他库的视频，请改用“只移动选中的视频”：' + str(path))
        if row['playing'] and moving:
            raise ValueError('请先停止播放，再移动文件：' + str(path))


def build_plan(library, paths, kind, media_library_id=None, mode='reference', destination=None, cancelled=None):
    scope = libraries.BUILTIN_SCOPE if media_library_id is None else media_library_id
    chosen, moves, videos, errors = (), [], [], []
    root = None
    move_entries = {}
    digest = hashlib.sha256()
    try:
        options = target_roots(library, kind, scope)
        if mode not in {'reference', 'files', 'folder'}:
            raise ValueError('请选择导入方式')
        chosen = _outermost(_canonical(path) for path in paths)
        if not chosen:
            raise ValueError('请选择视频文件或目录')
        for path in chosen:
            if in_move_staging(path) or not path.is_dir() and not (path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS):
                raise ValueError('目录或视频不可用：' + str(path))
        items = libraries.list_libraries(library)
        if mode != 'reference':
            if not destination and len(options) != 1:
                raise ValueError('请选择本次移动的目标目录')
            root = _canonical(destination or options[0])
            if options and root not in {_canonical(option) for option in options}:
                raise ValueError('目标目录配置已变化，请重新选择')
            if root.exists() and not root.is_dir():
                raise ValueError('目标不是文件夹：' + str(root))
            protected = {library.directory.resolve()}
            protected.update(Path(entry['path']) for item in items for entry in item['config']['roots'])
            protected.update(Path(item['config']['destination']) for item in items if item['config'].get('destination'))
            protected.update(Path(entry['path']) for entry in library.setting('watched_folders', []))
            for other_kind in libraries.KINDS:
                destination_path = library.setting('partition:' + other_kind, {}).get('destination')
                if destination_path:
                    protected.add(Path(destination_path))
            protected.update(default_download_root(library, other_kind) for other_kind in FOLDERS)
            sources = []
            for path in chosen:
                if path.is_relative_to(root):
                    continue
                if mode == 'files' and not path.is_file():
                    raise ValueError('只移动视频时，请直接拖入视频文件')
                sources.append(path.parent if mode == 'folder' and path.is_file() else path)
            for source in _outermost(sources):
                target = root / source.name
                moves.append(Move(source, target))
                if source == source.parent or root.is_relative_to(source) or any(p.is_relative_to(source) for p in protected):
                    raise ValueError('不能整体移动磁盘、媒体库根目录或包含目标的目录：' + str(source))
                if source.is_relative_to(library.directory.resolve()):
                    raise ValueError('不能移动 Lumen 的应用数据')
                if os.path.lexists(target):
                    raise ValueError('目标已存在，请更改目标或选择保留原位置：' + str(target))
            if len({str(m.target).casefold() for m in moves}) != len(moves):
                raise ValueError('有多个同名项目将移到同一位置，请调整目标')
        move_entries = {move.source: {} for move in moves}
        _scan(_outermost([*chosen, *move_entries]), move_entries, videos, digest, cancelled)
        selected = set(chosen)
        if not any(_inside(path, selected) for path in videos):
            raise ValueError('所选项目中没有可导入的视频')
        _check_scope(library, videos, {m.source: m.target for m in moves}, selected, kind, scope, items)
    except (ValueError, OSError) as error:
        errors.append(str(error))
    return DropPlan(chosen, kind, scope, mode, root, tuple(moves), tuple(videos), digest.digest(), move_entries, tuple(errors))


def _rewrite_paths(value, moves):
    if isinstance(value, dict):
        return {key: _rewrite_paths(item, moves) for key, item in value.items()}
    if isinstance(value, list):
        return [_rewrite_paths(item, moves) for item in value]
    if isinstance(value, str):
        path = Path(value)
        if path.is_absolute():
            new = _moved(path, moves)
            if new != path:
                return str(new)
    return value


def _relocate_records(library, plan, moves):
    from .drop_folder_keys import relocate_folder_keys

    db = library.db
    selected = set(plan.paths)
    with db:
        db.execute('BEGIN IMMEDIATE')
        _check_scope(library, plan.videos, moves, selected, plan.kind, plan.media_library_id, libraries.list_libraries(library))
        rows = list(_records(library, plan.videos))
        relocate_folder_keys(library, moves, plan.kind, rows)
        affected = set()
        for row in rows:
            old = Path(row['path'])
            path = _moved(old, moves)
            if path == old:
                continue
            root = _moved(Path(row['root']), moves)
            if not path.is_relative_to(root):
                root = plan.destination
            db.execute('UPDATE files SET path=?,root=? WHERE id=?', (str(path), str(root), row['id']))
            owner = row['library_id'] or libraries.BUILTIN_SCOPE
            if owner != plan.media_library_id and _inside(old, selected):
                db.execute('DELETE FROM media_library_files WHERE file_id=?', (row['id'],))
                if plan.media_library_id != libraries.BUILTIN_SCOPE:
                    libraries.attach(library, row['id'], plan.media_library_id)
            affected.add(row['work_id'])
        for work_id in affected:
            row = db.execute('SELECT metadata,thumbnail FROM works WHERE id=?', (work_id,)).fetchone()
            metadata = _rewrite_paths(json.loads(row['metadata']), moves)
            db.execute('UPDATE works SET metadata=?,thumbnail=? WHERE id=?',
                       (json.dumps(metadata, ensure_ascii=False), _rewrite_paths(row['thumbnail'], moves), work_id))
            key = 'artwork_' + str(work_id)
            art = library.setting(key)
            if art:
                db.execute('UPDATE settings SET value=? WHERE key=?',
                           (json.dumps(_rewrite_paths(art, moves), ensure_ascii=False), key))
            for bookmark in db.execute('SELECT id,image FROM bookmarks WHERE image IS NOT NULL AND file_id IN (SELECT id FROM files WHERE work_id=?)', (work_id,)).fetchall():
                image = _rewrite_paths(bookmark['image'], moves)
                if image != bookmark['image']:
                    db.execute('UPDATE bookmarks SET image=? WHERE id=?', (image, bookmark['id']))


def execute_plan(library, plan, progress=None, cancelled=None):
    from .drop_moves import staged_moves
    from . import ingestion

    if plan.errors:
        raise ValueError('\n'.join(plan.errors))
    current = build_plan(library, plan.paths, plan.kind, plan.media_library_id, plan.mode, plan.destination, cancelled)
    if current != plan:
        raise ValueError('\n'.join(current.errors) or '拖入的文件或目标发生了变化，请重新确认')
    moves = {move.source: move.target for move in plan.moves}
    result = {'imported': 0, 'duplicates': 0, 'work_ids': [], 'errors': [], 'warnings': []}
    if moves:
        if progress:
            progress(0, 0, '正在移动到 ' + str(plan.destination))
        with staged_moves(moves.items(), cancelled=cancelled, expected=plan.move_entries) as warnings:
            _relocate_records(library, plan, moves)
        result['warnings'].extend(warnings)

    for source in plan.paths:
        check_cancelled(cancelled)
        path = _moved(source, moves)
        try:
            imported = library.import_folder(path, plan.kind, progress, fast=True, cancelled=cancelled,
                                             include_work_ids=True, media_library_id=plan.media_library_id)
        except (OSError, ValueError) as error:
            result['errors'].append({'path': str(path), 'reason': str(error)})
            continue
        result['imported'] += imported['imported']
        result['duplicates'] += imported['duplicates']
        for key in ('work_ids', 'errors', 'warnings'):
            result[key].extend(imported.get(key, []))
        if imported.get('cancelled'):
            result['cancelled'] = True
            return result
    result['work_ids'] = list(dict.fromkeys(result['work_ids']))
    if plan.kind in FOLDERS:
        scope = plan.media_library_id
        if scope == libraries.BUILTIN_SCOPE:
            rule = library.setting('partition:' + plan.kind, {})
            fallback = library.setting('numbered_fallbacks:' + plan.kind, [])
        else:
            rule = libraries.get(library, scope)['config']
            fallback = rule['fallback_plugins']
        if rule.get('plugin') and result['work_ids']:
            for work_id in result['work_ids']:
                ingestion.enqueue(library, library.work(work_id, scope), rule['plugin'], '', force=True,
                                  fallback_plugins=fallback, media_library_id=scope)
            result['automation'] = ingestion.process_pending(library, progress, cancelled, limit=len(result['work_ids']),
                                                              work_ids=result['work_ids'], media_library_id=scope)
    return result
