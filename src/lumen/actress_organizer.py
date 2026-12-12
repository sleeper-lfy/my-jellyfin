"""Plan scoped movie moves in each video's existing library root."""
from collections import defaultdict
from pathlib import Path

from .core import check_cancelled
from .files import execute_move, plan_move

ACTRESS_RULE = {'folder': '{actress}/{code}', 'filename': ''}


def check_paths(library, pairs):
    for pair in pairs:
        source, target, root = (Path(pair[key]) for key in ('source', 'target', 'root'))
        if not target.resolve().is_relative_to(root) or not source.resolve().is_relative_to(root):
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


def execute_collection(library, pairs, cancelled=None):
    check_paths(library, pairs)
    return execute_move(library, pairs, cancelled=cancelled)


def plan_collection(library, kind, work_ids, scope=None, cancelled=None, progress=None):
    if kind not in {'movie', 'vr'}:
        raise ValueError('仅支持电影和 VR 电影')
    candidates, skipped = {}, []
    targets, sources = defaultdict(set), defaultdict(set)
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
            roots = set()
            for file in work['files']:
                root = Path(file['root'])
                if not root.is_absolute() or not Path(file['path']).resolve().is_relative_to(root.resolve()):
                    raise ValueError('文件不在登记的根目录内')
                roots.add(root.resolve())
            if len(roots) != 1:
                raise ValueError('影片跨多个根目录，请在详情页指定统一的整理目标')
            pairs = plan_move(library, identifier, roots.pop(), ACTRESS_RULE, cancelled, scope)
            if not pairs:
                unchanged += 1
                continue
            check_paths(library, pairs)
            candidates[identifier] = title, pairs
            for pair in pairs:
                targets[pair['target'].casefold()].add(identifier)
                sources[pair['source'].casefold()].add(identifier)
        except (OSError, ValueError) as error:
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
