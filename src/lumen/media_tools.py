"""Per-file playback data, bookmarks, directory monitoring and read-only audits."""
import hashlib
import json
import math
from pathlib import Path
import time
import uuid
from .file_index import enumerate_files
from .core import VIDEO_EXTENSIONS, check_cancelled, in_move_staging, now


def media_file(library, file_id):
    row = library.db.execute('SELECT * FROM files WHERE id=?', (file_id,)).fetchone()
    if not row: raise ValueError('视频不存在')
    return dict(row)


def preferences(library, file_id, changes=None):
    file = media_file(library, file_id)
    row = library.db.execute('SELECT value FROM playback_preferences WHERE file_id=?', (file_id,)).fetchone()
    value = json.loads(row[0]) if row else {}
    if changes is not None:
        # Older clients may echo the read-only defaults marker along with effective
        # values. Do not turn those unchanged defaults into per-file overrides.
        echoed_defaults = isinstance(changes, dict) and '_vr_inherited' in changes
        if echoed_defaults: changes = {key: val for key, val in changes.items() if key != '_vr_inherited'}
        if not isinstance(changes, dict) or not changes.keys() <= {'subtitle_delay','subtitle_size','subtitle_position','vr','beauty'}:
            raise ValueError('无效播放设置')
        if 'beauty' in changes:
            from .beauty import validate
            validate(changes['beauty'])
            changes={**changes,'beauty':validate({**value.get('beauty',{}),**changes['beauty']})}
        for key in ('subtitle_delay','subtitle_size','subtitle_position'):
            if key not in changes: continue
            number = changes[key]
            low, high = {'subtitle_delay':(-600,600),'subtitle_size':(12,64),'subtitle_position':(5,95)}[key]
            if type(number) not in (int,float) or not math.isfinite(number) or not low <= number <= high:
                raise ValueError('字幕参数超出范围')
        if 'vr' in changes:
            from .vr_presets import validate_vr
            if changes['vr'] is None:
                value.pop('vr', None)
                changes = {key: val for key, val in changes.items() if key != 'vr'}
            else:
                patch = validate_vr(changes['vr'])
                if echoed_defaults:
                    from .vr_presets import inherited_vr
                    defaults = inherited_vr(library, file['path'])
                    patch = {key: val for key, val in patch.items()
                             if key in value.get('vr', {}) or key not in defaults or val != defaults[key]}
                changes = {**changes, 'vr': {**value.get('vr', {}), **patch}}
        value.update(changes)
        with library.db:
            library.db.execute('INSERT OR REPLACE INTO playback_preferences VALUES (?,?)', (file_id,json.dumps(value)))
    from .vr_presets import inherited_vr
    inherited = inherited_vr(library, file['path'])
    if inherited:
        # Return effective settings but never persist the inherited fields.
        value = {**value, 'vr': {**inherited, **value.get('vr', {})}, '_vr_inherited': inherited}
    return value


def bookmarks(library, file_id):
    media_file(library,file_id)
    return [dict(row) for row in library.db.execute('SELECT * FROM bookmarks WHERE file_id=? ORDER BY position,created',(file_id,))]


def add_bookmark(library,file_id,position,title='',note=''):
    file = media_file(library,file_id)
    if type(position) not in (int,float) or not math.isfinite(position) or position < 0 or position > (file['duration'] or 864000):
        raise ValueError('书签时间超出范围')
    if not isinstance(title,str) or not isinstance(note,str) or len(title)>120 or len(note)>2000: raise ValueError('书签文字过长')
    if library.db.execute('SELECT COUNT(*) FROM bookmarks WHERE file_id=?',(file_id,)).fetchone()[0]>=500:raise ValueError('每个视频最多保存 500 个书签')
    item = {'id':uuid.uuid4().hex,'file_id':file_id,'position':position,'title':title.strip() or f'{int(position)//60:02}:{int(position)%60:02}',
            'note':note.strip(),'image':None,'created':now()}
    with library.db:
        library.db.execute('INSERT INTO bookmarks VALUES (:id,:file_id,:position,:title,:note,:image,:created)',item)
    return item


def capture_bookmark(library,bookmark_id,cancelled=None):
    from .core import thumbnail
    row = library.db.execute('SELECT b.*,f.path,f.root,f.duration FROM bookmarks b JOIN files f ON f.id=b.file_id WHERE b.id=?',(bookmark_id,)).fetchone()
    if not row: raise ValueError('书签不存在')
    path = Path(row['path']).resolve()
    if not path.is_relative_to(Path(row['root']).resolve()) or not path.is_file(): raise ValueError('视频离线或已移动')
    target = library.directory/'cache'/('bookmark-'+bookmark_id+'.jpg')
    second=min(row['position'],max(0,row['duration']-.1)) if row['duration']>0 else row['position']
    thumbnail(path,target,row['duration'],at=second,cancelled=cancelled)
    if not target.is_file() or not target.stat().st_size:raise ValueError('未能生成该时间点截图')
    with library.db: library.db.execute('UPDATE bookmarks SET image=? WHERE id=?',(str(target),bookmark_id))
    return str(target)


def delete_bookmark(library,bookmark_id):
    with library.db: library.db.execute('DELETE FROM bookmarks WHERE id=?',(bookmark_id,))


def watch_folders(library,progress=None,clock=time.time,cancelled=None):
    from .nfo import sidecar_signature
    result = {'imported':0,'updated':0,'waiting':0,'offline':[],'errors':[]}
    from .media_libraries import configs
    for config in configs(library):
        check_cancelled(cancelled)
        if not config.get('enabled',True): continue
        root = Path(config['path']).resolve()
        if not root.is_dir(): result['offline'].append(str(root));continue
        key = 'watch-state:'+hashlib.sha256((str(root)+config['kind']).encode()).hexdigest()
        previous = library.setting(key,{})
        state,ready,cache,signatures = {},[],{},{}
        for path in enumerate_files(library, root, cancelled, progress):
            check_cancelled(cancelled)
            if path.suffix.lower() not in VIDEO_EXTENSIONS or in_move_staging(path) or path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root): continue
            try:
                stat = path.stat()
                signature = f'{stat.st_size}:{stat.st_mtime_ns}:'+sidecar_signature(path,root,config['kind'],cache,signatures)
                old = previous.get(str(path),{})
                current = {'signature':signature,'since':old.get('since',clock()) if old.get('signature')==signature else clock(),
                           'imported':old.get('imported')}
                state[str(path)] = current
                if current['imported']==signature: continue
                if old.get('signature')==signature and clock()-current['since'] >= config.get('settle_seconds',15) and clock()-stat.st_mtime >= config.get('settle_seconds',15):
                    ready.append(path)
                else: result['waiting']+=1
            except OSError as exc: result['errors'].append({'path':str(path),'reason':str(exc)})
        if ready:
            batch = library.import_folder(root,config['kind'],progress,fast=True,cancelled=cancelled,candidates=ready)
            result['imported']+=batch['imported'];result['updated']+=batch.get('nfo_updated',0)
            result['errors'].extend(batch['errors'])
            from .ingestion import enqueue, task_identifier
            rule = library.setting('partition:' + config['kind'], {})
            plugin = config.get('plugin', rule.get('plugin', ''))
            destination = config.get('destination', rule.get('destination', ''))
            ready_paths = {str(path) for path in ready}
            for work in library.query({'kinds': [config['kind']], 'folder': str(root),**({'media_library_id':config['media_library_id']} if 'media_library_id' in config else {})}):
                if any(file['path'] in ready_paths for file in work['files']):
                    # A new file in an existing multi-part work needs a fresh organize pass.
                    old = library.db.execute('SELECT status FROM tasks WHERE id=?', (task_identifier(work['id'],config.get('media_library_id')),)).fetchone()
                    enqueue(library, work, plugin, destination, force=bool(old and old['status'] == 'done'), **({'fallback_plugins':config['fallback_plugins'],'media_library_id':config['media_library_id'],'naming_rule':config['naming']} if 'media_library_id' in config else {}))
            failed = {error['path'] for error in batch['errors']}
            for path in ready:
                if str(path) not in failed: state[str(path)]['imported']=state[str(path)]['signature']
        if state!=previous:library.set_setting(key,state)
    return result


def audit_library(library,progress=None,cancelled=None):
    from . import nfo
    report = {'checked':0,'issues':[],'duplicates':[],'created':now()}
    from .ingestion import work_codes
    rows = []
    works = {}
    for row in library.db.execute("""
        SELECT f.*, w.thumbnail, w.title, w.kind, w.metadata AS work_metadata,
               s.work_id IS NOT NULL AS sourced
        FROM files f JOIN works w ON w.id=f.work_id
        LEFT JOIN (SELECT DISTINCT work_id FROM sources) s ON s.work_id=f.work_id
    """):
        check_cancelled(cancelled)
        file = dict(row)
        metadata = file.pop('work_metadata')
        rows.append(file)
        if file['kind'] in ('movie', 'vr'):
            key = file['work_id']
            if key not in works:
                works[key] = dict(kind=file['kind'], title=file['title'], metadata=json.loads(metadata), files=[])
            works[key]['files'].append(file)
    roots = {}
    groups = {}
    checked_nfo=set();checked_covers=set();online_parts=[];checked_meta=set()
    for index,file in enumerate(rows):
        check_cancelled(cancelled)
        root = Path(file['root']);path=Path(file['path'])
        if str(root) not in roots: roots[str(root)]=root.is_dir()
        if not roots[str(root)]: status='directory_offline'
        elif not path.is_file(): status='file_missing'
        elif not path.resolve().is_relative_to(root.resolve()): status='outside_root'
        else: status=None
        if status: report['issues'].append({'kind':status,'file_id':file['id'],'path':str(path),'title':file['title']})
        else:
            if file['kind'] in ('movie','vr'):
                online_parts.append(file)
                if file['work_id'] not in checked_meta:
                    checked_meta.add(file['work_id'])
                    work=works[file['work_id']]
                    def issue(kind,reason):
                        report['issues'].append(dict(kind=kind,file_id=file['id'],path=str(path),title=file['title'],reason=reason))
                    if not file['sourced'] and not work['metadata'].get('nfo_fields'):
                        issue('unmatched','未记录刮削来源或 NFO 资料')
                    if not work_codes(work) and (file['kind']=='vr' or work['metadata'].get('actors')):
                        issue('missing_code','按番号整理时需要补充编号')
            if file['work_id'] not in checked_covers and (not file['thumbnail'] or not Path(file['thumbnail']).is_file()):
                report['issues'].append({'kind':'missing_cover','file_id':file['id'],'path':str(path),'title':file['title']})
            checked_covers.add(file['work_id'])
            sidecars={path.with_suffix('.nfo'),path.parent/'movie.nfo'}
            sidecars.update(parent/'tvshow.nfo' for parent in (path.parent,*path.parents) if parent.is_relative_to(root))
            for sidecar in sidecars:
                if sidecar not in checked_nfo and sidecar.is_file():
                    checked_nfo.add(sidecar)
                    try: nfo.read(sidecar)
                    except Exception as exc:
                        report['issues'].append({'kind':'invalid_nfo','file_id':file['id'],'path':str(sidecar),'reason':str(exc),'title':file['title']})
        if file['digest'] and not file['digest'].startswith('fast-'): groups.setdefault(file['digest'],[]).append(file['id'])
        report['checked']+=1
        if progress: progress(index+1,len(rows),'媒体体检 · '+str(path))
    from .movie_parts import missing_parts
    for file,missing in missing_parts(online_parts):
        report['issues'].append(dict(kind='missing_parts',file_id=file['id'],path=file['path'],
                                     title=file['title'],reason='缺少分片 '+', '.join(map(str,missing))))
    report['duplicates']=[{'file_ids':ids,'basis':'full_sha256'} for ids in groups.values() if len(ids)>1]
    # Report only: never delete records or change a source video/NFO.
    library.set_setting('last_audit',report)
    return report
