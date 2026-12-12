"""Plan movie moves under a selected destination or matching scan root."""
from collections import defaultdict
from pathlib import Path

from .core import check_cancelled
from .files import execute_move, file_snapshot, plan_move

ACTRESS_RULE = {'folder': '{actress}/{code}', 'filename': ''}


def scan_roots(library, kind, scope=None):
    from .media_libraries import BUILTIN_SCOPE, list_libraries
    roots = set()
    if scope in (None, BUILTIN_SCOPE):
        roots.update(Path(row['path']) for row in library.setting('watched_folders', [])
                     if row.get('kind') == kind and row.get('path'))
    for item in list_libraries(library):
        if item['kind'] == kind and scope in (None, item['id']):
            roots.update(Path(row['path']) for row in item['config']['roots'])
    return sorted((path for path in roots if path.is_absolute()), key=lambda p: -len(p.parts))


def source_root(file, folder, configured):
    """Use lexical paths only: preview must also work on sleeping network drives."""
    source, root = Path(file['path']), Path(file['root'])
    if not root.is_absolute() or '..' in source.parts or '..' in root.parts or root not in source.parents:
        raise ValueError('文件不在登记的根目录内')
    for path in configured:
        if path in source.parents:
            return path
    # Strip only whole, known folder components, never a partial title or a drive.
    actor, code = folder.parts[-2:]
    def normalized(value):
        return value.casefold().replace('_', '-').replace(' ', '-')
    while root.name and (root.name.casefold() == actor.casefold() or normalized(root.name) == normalized(code)):
        if root.parent == root.parent.parent:
            break
        root = root.parent
    return root


def movie_root(work, configured, destination=None):
    from .organize_templates import context, movie_folder_code, render
    values = context(work, work['files'][0], 1, movie_folder_code(work))
    folder = render(ACTRESS_RULE['folder'], values)
    roots = {source_root(file, folder, configured) for file in work['files']}
    if destination:
        root = Path(destination)
        if not root.is_absolute() or '..' in root.parts:
            raise ValueError('请选择完整的整理根目录')
        return root
    if len(roots) != 1:
        raise ValueError('影片跨多个根目录，请指定统一的整理目标')
    return roots.pop()


def check_paths(library, pairs):
    for pair in pairs:
        source, target, root = (Path(pair[key]) for key in ('source', 'target', 'root'))
        original = Path(pair.get('original_root', root))
        if not target.resolve().is_relative_to(root) or not source.resolve().is_relative_to(original.resolve()):
            raise ValueError('路径已超出媒体根目录')
        if target.exists():
            raise FileExistsError(f'目标已存在：{target}')
        if pair['file_id'] is None:
            continue
        if not library.db.execute('SELECT 1 FROM files WHERE id=? AND path=?',
                                  (pair['file_id'], str(source))).fetchone():
            raise ValueError(f'原文件记录已改变：{source}')
        if library.db.execute('SELECT 1 FROM files WHERE path=?', (str(target),)).fetchone():
            raise ValueError(f'目标已有媒体记录：{target}')
        if library.db.execute('SELECT 1 FROM sessions WHERE file_id=? AND ended IS NULL',
                              (pair['file_id'],)).fetchone():
            raise ValueError(f'请先停止播放：{source}')


def database_plan(library, work, root, scope, occupied):
    from .organize_templates import destinations
    pairs = []
    for item in destinations(work, root, ACTRESS_RULE):
        file = item['file']
        source = Path(file['path'])
        target = item['folder'] / (item['stem'] + source.suffix)
        if source == target:
            continue
        if str(target).casefold() in occupied:
            raise ValueError(f'目标已有媒体记录：{target}')
        cache = library.db.execute('SELECT size,modified FROM import_cache WHERE file_id=?', (file['id'],)).fetchone()
        pairs.append(dict(source=str(source), target=str(target), file_id=file['id'], root=str(root),
                          snapshot=tuple(cache) if cache else None, work_id=work['id'], scope=scope))
    if len({pair['target'].casefold() for pair in pairs}) != len(pairs):
        raise ValueError('整理后出现同名冲突')
    return pairs


def expand_preview(library, pairs, cancelled, progress):
    groups = defaultdict(list)
    for pair in pairs:
        groups[pair['work_id']].append(pair)
    expanded = []
    for index, (identifier, expected) in enumerate(groups.items()):
        check_cancelled(cancelled)
        first = expected[0]
        if progress:
            progress(index, len(groups), '校验路径及配套文件 · ' + first['source'])
        actual = plan_move(library, identifier, first['root'], ACTRESS_RULE, cancelled,
                           first['scope'], preview_only=True)
        videos = {item['file_id']:item for item in actual if item['file_id'] is not None}
        if set(videos) != {item['file_id'] for item in expected}:
            raise ValueError('预览后影片文件已改变，请重新预览')
        for item in expected:
            current = videos[item['file_id']]
            if (any(current[key]!=item[key] for key in ('source','target','root'))
                    or item['snapshot'] and item['snapshot'] != current['snapshot'][2:4]):
                raise ValueError('文件或整理路径已改变，请重新扫描并预览：' + item['source'])
        expanded.extend(actual)
    if len({item['target'].casefold() for item in expanded}) != len(expanded):
        raise ValueError('配套文件目标冲突，请分开整理')
    return expanded


def execute_collection(library, pairs, cancelled=None, progress=None):
    """Isolate file errors per movie, retaining a recovery journal for each move."""
    groups = defaultdict(list)
    for pair in pairs:
        groups[pair['work_id']].append(pair)
    skipped, moves = [], []
    total = len(groups)
    for index, (identifier, group) in enumerate(groups.items()):
        check_cancelled(cancelled)
        def report(done, count, message):
            if progress:
                progress(index + done / max(count, 1), total, message)
        try:
            playing = library.db.execute("""
                SELECT f.path FROM files f JOIN sessions s ON s.file_id=f.id
                WHERE f.work_id=? AND s.ended IS NULL LIMIT 1
            """, (identifier,)).fetchone()
            if playing:
                raise ValueError('正在播放：' + playing[0])
            moves.append(_move_movie(library, group, cancelled, report))
        except (OSError, ValueError) as error:
            skipped.append({'work_id': identifier, 'source': group[0]['source'], 'reason': str(error)})
        if progress:
            progress(index + 1, total, f'已整理 {len(moves)} 部 · 跳过 {len(skipped)} 部')
    return {'completed': len(moves), 'skipped': skipped, 'move_tasks': moves}


def _move_movie(library, pairs, cancelled, progress):
    if 'scope' in pairs[0]:
        pairs = expand_preview(library, pairs, cancelled, progress)
    check_paths(library, pairs)
    verified = []
    for index, pair in enumerate(pairs):
        check_cancelled(cancelled)
        item = pair.copy()
        if 'snapshot' in item:
            source = Path(item['source'])
            snapshot = tuple(item['snapshot'])
            if source.is_symlink() or file_snapshot(source) != snapshot:
                raise ValueError(f'预览后文件已改变，请重新预览：{source}')
        verified.append(item)
    check_paths(library, verified)
    return execute_move(library, verified, cancelled=cancelled)


def plan_collection(library, kind, work_ids, scope=None, cancelled=None, progress=None, *, preview_only=False, destination=None):
    if kind not in {'movie', 'vr'}:
        raise ValueError('仅支持电影和 VR 电影')
    configured = scan_roots(library, kind, scope)
    candidates, skipped = {}, []
    targets, sources = defaultdict(set), defaultdict(set)
    occupied = {row[0].casefold() for row in library.db.execute('SELECT path FROM files')} if preview_only else set()
    unchanged = 0
    identifiers = list(dict.fromkeys(work_ids))
    for index, identifier in enumerate(identifiers):
        check_cancelled(cancelled)
        title = str(identifier)
        try:
            work = library.work(identifier, scope)
            title = work['title']
            if progress:
                progress(index, len(identifiers), title)
            if work['kind'] != kind or not work['files']:
                raise ValueError('不在当前媒体库范围内')
            root = movie_root(work, configured, destination)
            pairs = (database_plan(library, work, root, scope, occupied) if preview_only else
                     plan_move(library, identifier, root, ACTRESS_RULE, cancelled, scope))
            if not pairs:
                unchanged += 1
                continue
            if not preview_only:check_paths(library, pairs)
            candidates[identifier] = title, pairs
            for pair in pairs:
                pair['work_id'] = identifier
                targets[pair['target'].casefold()].add(identifier)
                sources[pair['source'].casefold()].add(identifier)
        except (OSError, ValueError, TypeError, AttributeError) as error:
            skipped.append(f'{title} · {error}')
    conflicts = set()
    for paths in (targets, sources):
        for owners in paths.values():
            if len(owners) > 1:
                conflicts.update(owners)
    plan = []
    for identifier, (title, pairs) in candidates.items():
        if identifier in conflicts:
            skipped.append(f'{title} · 与其他影片的源文件或目标路径冲突')
        else:
            plan.extend(pairs)
    return {'plan': plan, 'skipped': skipped, 'unchanged': unchanged,
            'count': len(candidates) - len(conflicts)}
