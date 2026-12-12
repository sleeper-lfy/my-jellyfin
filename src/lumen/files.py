"""Journaled, no-overwrite file moves with verified cross-volume copies."""
import errno
import json
import os
from pathlib import Path
import re
import uuid
from .core import fingerprint, SIDECARS, check_cancelled, ImportCancelled


def related_files(source):
    """Sidecars that belong to one video: same stem in the same directory."""
    return [p for p in source.parent.iterdir() if p.suffix.lower() in SIDECARS and
            (p.stem == source.stem or p.name.startswith(source.stem + '.')) and p.is_file()]


def plan_delete(library, work_id, file_ids=None):
    """Recorded paths and cached sizes only: planning must not touch offline drives."""
    work = library.work(work_id)
    all_files=work['files']
    if file_ids is not None:
        wanted=set(file_ids)
        if not wanted or not wanted<={file['id'] for file in all_files}:raise ValueError('所选季集已改变或不属于当前作品，请重新选择')
        work={**work,'files':[file for file in all_files if file['id'] in wanted]}
    if not work['files']:
        raise ValueError('该条目没有本地视频文件')
    sizes = []
    for f in work['files']:
        cache = library.db.execute('SELECT size FROM import_cache WHERE file_id=?', (f['id'],)).fetchone()
        sizes.append(cache['size'] if cache and cache['size'] else None)
    total = sum(size for size in sizes if size is not None)
    return {'files': {f['id']:f['path'] for f in work['files']}, 'paths': [f['path'] for f in work['files']], 'known_size': all(size is not None for size in sizes), 'bytes': total}


def execute_delete(library, work_id, progress=None, cancelled=None, file_ids=None, *, confirmed_files=None):
    """Delete every recorded video plus its sidecars, then drop the library entry.

    Any missing or undeletable file aborts with the entry intact for a retry."""
    work = library.work(work_id)
    all_files=work['files']
    if file_ids is not None:
        wanted=set(file_ids)
        if not wanted or not wanted<={file['id'] for file in all_files}:raise ValueError('所选季集已改变或不属于当前作品，请重新选择')
        work={**work,'files':[file for file in all_files if file['id'] in wanted]}
    if not work['files']:
        raise ValueError('该条目没有本地视频文件')
    if confirmed_files is not None:
        if {f['id']:f['path'] for f in work['files']} != confirmed_files:
            raise ValueError('视频选择或路径已变更，请重新确认删除')
        # The UI has stopped local players and suspended LAN streams for these IDs.
        from .core import now
        with library.db:
            library.db.executemany('UPDATE sessions SET ended=? WHERE file_id=? AND ended IS NULL',
                                   [(now(), key) for key in confirmed_files])
    else:
        marks=','.join('?' for file in work['files'])
        if library.db.execute(f'SELECT 1 FROM sessions WHERE file_id IN ({marks}) AND ended IS NULL', [file['id'] for file in work['files']]).fetchone():
            raise ValueError('请先停止该作品的播放，再删除本地文件')
    videos, missing = [], []
    sidecars = []
    for f in work['files']:
        source = Path(f['path'])
        if source.is_file():
            videos.append(source)
            try:
                sidecars.extend(related_files(source))
            except OSError as error:
                raise ValueError(f'无法读取视频所在目录：{source}（{error}）')
        else:
            missing.append(str(source))
    if missing:
        raise ValueError('以下视频当前不存在或所在磁盘离线，未执行删除；如文件已永久移除请改用“仅移出媒体库”：\n' + '\n'.join(missing))
    untouched=[Path(file['path']) for file in all_files if file['id'] not in {item['id'] for item in work['files']}]
    sidecars=[path for path in sidecars if not any(path.parent==other.parent and (path.stem==other.stem or path.name.startswith(other.stem+'.')) for other in untouched)]
    targets = list(dict.fromkeys([*videos, *sidecars]))
    total = len(targets)
    errors = []
    for index, target in enumerate(targets):
        check_cancelled(cancelled)
        if progress:
            progress(index, total, target.name)
        for attempt in range(6):
            try:
                target.unlink()
                break
            except OSError as error:
                if isinstance(error, PermissionError) and attempt < 5:
                    import time
                    time.sleep(.1 * (attempt + 1))
                    check_cancelled(cancelled)
                    continue
                errors.append(f'{target}：{error}')
                break
        if errors:
            break
    if errors:
        raise ValueError('以下文件未能删除，条目已保留，可重试或改用“仅移出媒体库”：\n' + '\n'.join(errors))
    if progress:
        progress(total, total, '删除完成')
    if file_ids is None:
        library.remove_catalog(work_id)
        return {'deleted':total}
    result=library.remove_local_records(work_id,file_ids)
    return {'deleted':total,**result}


def safe_name(value):
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', value).strip(' .')[:150] or 'Untitled'
    if value.upper().split('.')[0] in {'CON','PRN','AUX','NUL', *[f'COM{i}' for i in range(1,10)], *[f'LPT{i}' for i in range(1,10)]}:
        value = '_' + value
    return value


def file_snapshot(path):
    info = path.stat()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def plan_move(library, work_id, destination, rule=None, cancelled=None, media_library_id=None, file_ids=None, *, preview_only=False):
    """Build a read-only, fully checked move plan; execution revalidates its hashes."""
    from .organize_templates import load_rule, validate_rule, destinations, companion_copies
    def hash_file(path):return fingerprint(path,cancelled=cancelled) if cancelled else fingerprint(path)
    check_cancelled(cancelled)
    work = library.work(work_id,media_library_id) if media_library_id is not None else library.work(work_id)
    if file_ids is not None:work={**work,'files':[f for f in work['files'] if f['id'] in file_ids]}
    if not work['files']:raise ValueError('没有属于当前整理范围的文件')
    root = Path(destination).resolve()
    selected = load_rule(library, work['kind'], root) if rule is None else validate_rule(rule)
    pairs = []
    items = destinations(work, root, selected)
    cleanup = {}
    if work['kind'] in ('movie', 'vr') and selected['folder'] == '{actress}/{code}':
        from .actress_organizer import scan_roots, source_root
        configured = scan_roots(library, work['kind'], media_library_id)
        for item in items:
            file = item['file']
            boundary = source_root(file, item['folder'], configured)
            if not Path(file['path']).resolve().is_relative_to(boundary.resolve()):
                raise ValueError('源文件超出整理范围')
            cleanup[file['id']] = str(boundary)
    for item in items:
        check_cancelled(cancelled)
        f, folder, stem = item['file'], item['folder'], item['stem']
        source = Path(f['path'])
        if source.is_symlink():
            raise ValueError('不整理符号链接视频：' + str(source))
        related = related_files(source)
        for p in [source, *related]:
            if p.is_symlink():
                raise ValueError('不整理符号链接附属文件：' + str(p))
            # Keep language/forced subtitles and other same-stem sidecar suffixes intact.
            suffix = p.name[len(source.stem):]
            target = folder / (stem + suffix)
            if not target.resolve().is_relative_to(root):
                raise ValueError('目标目录包含指向分区外部的符号链接')
            if p.resolve() == target.resolve():
                continue
            if target.exists():
                raise FileExistsError(f'目标已存在：{target}')
            verification = {'snapshot': file_snapshot(p)}
            if f['id'] in cleanup:
                verification['cleanup_root'] = cleanup[f['id']]
            pairs.append({'source': str(p), 'target': str(target), **verification,
                          'file_id': f['id'] if p == source else None, 'original_root': f['root'], 'root': str(root), 'state': 'pending'})
    copies = companion_copies(work, items, pairs, root)
    shared = {str(source) for source, target in copies}
    for pair in pairs:
        if pair['source'] in shared:
            pair['keep_source'] = True
    for source, target in copies:
        if not target.resolve().is_relative_to(root):
            raise ValueError('NFO 配套图片目标越过整理根目录')
        if source.resolve() == target.resolve():
            continue
        digest = hash_file(source)
        if target.exists():
            if not target.is_symlink() and target.is_file() and hash_file(target) == digest:
                continue
            raise FileExistsError('配套资料目标已存在：' + str(target))
        original = next((f['root'] for f in work['files'] if source.is_relative_to(f['root'])), str(root))
        pairs.append({'source':str(source),'target':str(target),'digest':digest,'file_id':None,
                      'original_root':original,
                      'root':str(root),'state':'pending','keep_source':True})
    # Shared assets may be copied to multiple seasons; moving a source twice is forbidden.
    sources = {}; unique = {}
    for pair in pairs:
        previous = sources.get(pair['source'])
        if previous and previous['target'] != pair['target'] and not (previous.get('keep_source') and pair.get('keep_source')):
            raise FileExistsError('附属文件对应多个目标，请先确认：' + pair['source'])
        sources[pair['source']] = pair
        unique[(pair['source'],pair['target'])] = pair
    pairs = list(unique.values())
    targets = [p['target'].casefold() for p in pairs]
    if len(set(targets)) != len(targets):
        raise FileExistsError('整理后出现同名冲突')
    return pairs


def _try_rename(item, source, target, save, cancelled):
    """Persist intent first, so a crash after rename can be reconciled by file ID."""
    from .drop_moves import _rename
    expected = tuple(item['snapshot'])
    if source.is_symlink() or target.is_symlink():
        raise ValueError('不移动符号链接')
    if source.exists():
        if not source.is_file() or file_snapshot(source) != expected:
            raise ValueError(f'源文件已改变：{source}')
        if target.exists():
            raise FileExistsError(f'目标已存在：{target}')
        if not expected[1] or expected[0] != target.parent.stat().st_dev:
            return False
        if item['state'] == 'pending':
            item['state'] = 'renaming'
            save('running')
        check_cancelled(cancelled)
        if file_snapshot(source) != expected:
            raise ValueError(f'源文件已改变：{source}')
        try:
            _rename(source, target)
        except OSError as error:
            if error.errno in (errno.EXDEV, errno.ENOTSUP, errno.ENOSYS) or getattr(error, 'winerror', None) == 17:
                return False
            raise
    elif item['state'] != 'renaming':
        raise FileNotFoundError(f'源文件不存在：{source}')
    # POSIX rename changes ctime. Store the new value for subsequent undo checks.
    if not target.is_file() or target.is_symlink() or file_snapshot(target)[:4] != expected[:4]:
        raise ValueError(f'移动后文件身份不匹配，请检查：{target}')
    item['snapshot'] = file_snapshot(target)
    return True


def execute_move(library, pairs=None, task_id=None, cancelled=None):
    def hash_file(path):return fingerprint(path,cancelled=cancelled) if cancelled else fingerprint(path)
    task_id = task_id or uuid.uuid4().hex
    if pairs is None:
        row = library.db.execute('SELECT payload FROM tasks WHERE id=? AND kind="move"', (task_id,)).fetchone()
        if not row:
            raise ValueError('整理任务不存在')
        data = json.loads(row[0])
        pairs = data if isinstance(data,list) else data['pairs']
    def save(status, error=None):
        payload={'title':'撤销文件整理' if task_id.startswith('undo-') else '文件整理', 'pairs':pairs}
        library.task(task_id, 'move', status, payload, {'completed': sum(p['state'] == 'done' for p in pairs), 'total': len(pairs)}, error)
    save('running')
    try:
        for p in pairs:
            check_cancelled(cancelled)
            if p['state'] == 'done':
                continue
            source, target = Path(p['source']), Path(p['target'])
            target.parent.mkdir(parents=True, exist_ok=True)
            if 'snapshot' in p and p['state'] in {'pending', 'renaming'}:
                if p.get('keep_source') or not _try_rename(p, source, target, save, cancelled):
                    expected = tuple(p['snapshot'])
                    p['digest'] = hash_file(source)
                    if file_snapshot(source) != expected:
                        raise ValueError(f'源文件已改变：{source}')
                    del p['snapshot']
                    p['state'] = 'pending'
            if p['state'] in {'pending', 'copying'}:
                if not source.is_file() or hash_file(source) != p['digest']:
                    raise ValueError(f'源文件已改变：{source}')
                if p['state'] == 'pending':
                    if target.exists():
                        raise FileExistsError(f'目标已存在：{target}')
                    p['temporary'] = str(target.parent / ('.lumen-' + uuid.uuid4().hex + '.partial'))
                    p['state'] = 'copying'
                    save('running')
                temporary = Path(p['temporary'])
                # Only the uniquely journaled temporary file belongs to this task.
                with source.open('rb') as incoming, temporary.open('wb') as outgoing:
                    for block in iter(lambda: incoming.read(4 * 1024 * 1024), b''):
                        check_cancelled(cancelled)
                        outgoing.write(block)
                    outgoing.flush()
                    os.fsync(outgoing.fileno())
                if hash_file(temporary) != p['digest'] or hash_file(source) != p['digest']:
                    raise IOError('复制校验失败，原文件保留')
                p['state'] = 'verified'
                save('running')
            if p['state'] == 'verified':
                temporary = Path(p['temporary'])
                # Hard-link publication is atomic and refuses to overwrite existing files.
                # Both files are in the same destination directory / filesystem.
                if temporary.exists():
                    if target.exists():
                        if not os.path.samefile(temporary, target):
                            raise FileExistsError(f'目标已存在：{target}')
                    else:
                        if os.name == 'nt':
                            os.rename(temporary, target)  # Windows rename refuses overwrite, including on exFAT.
                        else:
                            os.link(temporary, target)
                    p['state'] = 'published'
                    save('running')
                    if temporary.exists():
                        temporary.unlink()
                elif os.name == 'nt' and target.is_file() and hash_file(target) == p['digest']:
                    # Recover a crash immediately after the atomic Windows rename.
                    p['state'] = 'published'
                    save('running')
                else:
                    raise IOError('校验后的临时文件丢失；保留原文件，需人工检查')
            if p['state'] == 'published':
                if not target.is_file() or hash_file(target) != p['digest']:
                    raise IOError('目标文件校验失败，原文件保留')
                temporary = Path(p.get('temporary', ''))
                if temporary.is_file() and os.path.samefile(temporary, target):
                    temporary.unlink()
                if source.exists() and not p.get('keep_source',False):
                    if hash_file(source) != p['digest']:
                        raise IOError('源文件在整理期间发生改变，保留两份文件')
                    source.unlink()
            if p['state'] in {'published', 'renaming'}:
                if p['file_id']:
                    with library.db:
                        library.db.execute('UPDATE files SET path=?,root=? WHERE id=?', (str(target), p['root'], p['file_id']))
                p['state'] = 'done'
                save('running')
        save('done')
        # Only prune ancestors of moved files. rmdir never removes remaining content.
        for item in pairs:
            if not item.get('cleanup_root') or item.get('keep_source'):
                continue
            boundary = Path(item['cleanup_root'])
            folder = Path(item['source']).parent
            while folder != boundary and folder.is_relative_to(boundary):
                try:
                    if folder.is_symlink() or folder.resolve() != folder:
                        break
                    folder.rmdir()
                except OSError:
                    break
                folder = folder.parent
    except ImportCancelled:
        save('cancelled','整理已停止，原文件保留，可恢复任务');raise
    except Exception as exc:
        save('failed', str(exc))
        raise
    return task_id

def undo_move(library, identifier, cancelled=None, progress=None):
    """Validate the entire inverse before publishing any file. Shared copies stay put."""
    row=library.db.execute("SELECT payload FROM tasks WHERE id=? AND kind='move' AND status='done'",(identifier,)).fetchone()
    if not row or identifier.startswith('undo-'):
        raise ValueError('只能撤销已完成的整理任务')
    undo_id='undo-'+identifier
    if library.db.execute('SELECT 1 FROM tasks WHERE id=?',(undo_id,)).fetchone():
        raise ValueError('已创建撤销任务，请查看该任务或恢复未完成的撤销')
    payload=json.loads(row[0])
    items=payload if isinstance(payload,list) else payload['pairs']
    reverse=[]
    for index,item in enumerate(items):
        check_cancelled(cancelled)
        if item.get('keep_source'):continue
        source=Path(item['target']);target=Path(item['source'])
        if progress:progress(index,len(items),'检查撤销 · '+source.name)
        if not item.get('original_root'):
            raise ValueError('旧记录缺少原媒体根目录，不能安全撤销')
        root=Path(item['original_root'])
        boundary = Path(item.get('cleanup_root', root))
        if (not boundary.is_dir() or not target.resolve().is_relative_to(boundary.resolve())
                or target.is_symlink() or target.exists()
                or not target.resolve().is_relative_to(root.resolve())
                or library.db.execute('SELECT 1 FROM files WHERE path=?',(str(target),)).fetchone()):
            raise ValueError('原目录不可用或位置已被占用：'+str(target))
        if (source.is_symlink() or not source.is_file() or not source.resolve().is_relative_to(Path(item['root']).resolve())
                or (file_snapshot(source) != tuple(item['snapshot']) if 'snapshot' in item
                    else fingerprint(source,cancelled=cancelled)!=item['digest'])):
            raise ValueError('整理后的文件缺失或已改变：'+str(source))
        if item['file_id'] is not None:
            file=library.db.execute('SELECT path,root FROM files WHERE id=?',(item['file_id'],)).fetchone()
            if not file or tuple(file)!=(str(source),item['root']):
                raise ValueError('媒体记录已改变，请重新核对')
            if library.db.execute('SELECT 1 FROM sessions WHERE file_id=? AND ended IS NULL',(item['file_id'],)).fetchone():
                raise ValueError('视频仍在播放，请停止后再撤销')
        reverse.append(dict(source=str(source),target=str(target),root=str(root),file_id=item['file_id'],
                            state='pending', **({'snapshot':item['snapshot']} if 'snapshot' in item
                                                else {'digest':item['digest']})))
    if not reverse:raise ValueError('没有可撤销的移动文件')
    return execute_move(library,reverse,task_id=undo_id,cancelled=cancelled)
