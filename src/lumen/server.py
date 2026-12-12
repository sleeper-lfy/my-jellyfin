"""Authenticated LAN API and byte-range streaming for the companion Android client."""
from __future__ import annotations
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
import hmac
import hashlib
import json
import logging
import math
import mimetypes
import random
import re
import secrets
import socket
import threading
import time
import uuid
from .presentation import display_title
from .core import Library, now
from .media_date import release_day
from .media_libraries import BUILTIN_SCOPE, scoped_files
from . import playback_recovery


class ApiError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


def playable_queue_ids(rows):
    """Queue eligibility needs file locations, not artwork/metadata/history graphs."""
    ids=[];seen=set();roots={}
    for work_id,path,root in rows:
        if work_id in seen:continue
        try:
            if root not in roots:roots[root]=Path(root).resolve()
            target=Path(path).resolve()
            if target.is_relative_to(roots[root]) and target.is_file():
                ids.append(work_id);seen.add(work_id)
        except (OSError,ValueError,RuntimeError):
            continue
    return ids


def ensure_token(library):
    token = library.setting('lan_token')
    if not token:
        token = secrets.token_urlsafe(32)
        library.set_setting('lan_token', token)
    return token


def local_addresses():
    addresses = {'127.0.0.1'}
    try:
        addresses.update(row[4][0] for row in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET))
    except OSError:
        pass
    return sorted(addresses)


def parse_range(value, size):
    if not value:
        return 0, size-1, 200
    match = re.fullmatch(r'bytes=(\d*)-(\d*)', value.strip())
    if not match or not any(match.groups()) or size == 0:
        raise ApiError(416, '无效 Range 请求')
    left, right = match.groups()
    if not left:
        count = int(right)
        if count <= 0:
            raise ApiError(416, '无效后缀范围')
        return max(0, size-count), size-1, 206
    start, end = int(left), min(int(right) if right else size-1, size-1)
    if start >= size or end < start:
        raise ApiError(416, '请求范围超出文件')
    return start, end, 206


def artwork_url(route, selected=None):
    """Version selected artwork without exposing filenames or absolute paths."""
    if selected is not None:
        try:
            stat = selected.stat()
        except OSError:
            return route
        revision = hashlib.sha256(f'{selected.name}:{stat.st_mtime_ns}:{stat.st_size}'.encode()).hexdigest()
        return f'{route}?v={revision}'
    return route


def advertised_artwork(library, work, role):
    from .artwork import selected_artwork_path
    try:
        return selected_artwork_path(library, work, role)
    except (OSError, ValueError):
        return None


def public_resume(library, work, resume):
    from .artwork import uses_work_thumbnail
    selected = advertised_artwork(library, work, 'thumbnail') if uses_work_thumbnail(work) else None
    return {**resume, 'thumbnail': artwork_url(f"/api/files/{resume['file_id']}/thumbnail", selected)}


def public_work(work, detail=False, *, library=None):
    result = {key: work[key] for key in ['id','kind','title','year','rating','favorite','watchlist','disliked','liked','added']}
    result['title'] = display_title(work)
    if work.get('reasons'):result['reasons']=work['reasons']
    result['release_date'] = release_day(work)
    cover_route = f"/api/works/{work['id']}/cover"
    remote = work['sources'] and isinstance(work['metadata'].get('poster'), str) and work['metadata']['poster'] and 'poster' not in work['locked']
    result.update(cover=cover_route if work['thumbnail'] or remote else None,
                  file_count=len(work['files']), tags=work['metadata'].get('tags', []),
                  position=max((f['position'] for f in work['files']),default=0))
    if library is not None:
        manual = advertised_artwork(library, work, 'poster')
        if work['kind'] in {'movie','vr'}:
            from .artwork import poster_path
            try:cached = poster_path(library, work, probe=False)
            except (OSError, ValueError):cached = None
            result['cover'] = artwork_url(cover_route, manual if cached == str(manual) else None) if cached or remote else None
        elif manual:
            result['cover'] = artwork_url(cover_route, manual)
        if detail:
            thumbnail = advertised_artwork(library, work, 'thumbnail')
            if thumbnail:
                result['thumbnail'] = artwork_url(f"/api/works/{work['id']}/thumbnail", thumbnail)
    from .catalog import watch_state
    result['watch_state']=watch_state(work['files'])
    if work['kind']=='fans':result['creator']=work['metadata'].get('creator') or work['title']
    result['community_rating']=next((source['rating'] for source in work.get('sources',[]) if source.get('rating') is not None),None)
    if detail:
        from .artwork import still_paths
        result['stills']=[f"/api/works/{work['id']}/stills/{i}" for i,_ in enumerate(still_paths(work))]
        result['download_method']=work['metadata'].get('download_method')
        result['download_url']=work['metadata'].get('download_url',[])
        result.update(overview=work['metadata'].get('overview',''),
                      actors=[{**{k:a[k] for k in ['name','gender','aliases','photo_source_url','photo_page','photo_license','photo_attribution'] if k in a},
                               'photo':(f"/api/works/{work['id']}/actors/{index}/photo"+
                                        ('?v='+a['photo_revision'] if isinstance(a.get('photo_revision'),str) and re.fullmatch(r'[a-f0-9]{64}',a['photo_revision']) else '')) if a.get('photo_cache') else None}
                              for index,a in enumerate(work['metadata'].get('actors',[]))],
                      sources=[{k:s[k] for k in ['site','url','rating']} for s in work['sources']],
                      files=[{**{k:f[k] for k in ['id','season','episode','duration','position','completed']},
                              'preview':f"/api/files/{f['id']}/preview",'part_number':f.get('part_number'),
                              'overview':f.get('overview',''),'stills':[f"/api/files/{f['id']}/stills/{index}" for index,_ in enumerate(f.get('stills',[])[:40])],
                              'name':f.get('title') or Path(f['path']).name,'stream':f"/api/files/{f['id']}/stream"} for f in work['files']])
        if library:
            from .mobile_video import phone_copy
            for record, file in zip(result['files'], work['files']):
                if phone_copy(library, file):
                    record['mobile_stream'] = f"/api/files/{file['id']}/mobile4k"
        if work['kind'] == 'fans':
            from .fans import FansDirectories
            directories = FansDirectories(work)
            result['fans_folders'] = list(directories.folders.values())
            for record, file in zip(result['files'], work['files']):
                record.update(folder_id=directories.file_folders[file['id']], filename=Path(file['path']).name,
                              thumbnail=f"/api/files/{file['id']}/thumbnail?frame=1")
    return result


TASK_STATES = {
    'active': ('queued', 'running', 'importing', 'paused'),
    'pending': ('pending', 'retry'),
    'failed': ('failed', 'partial'),
    'history': ('done', 'cancelled', 'external'),
}
TASK_LABELS = {'ingest': '自动入库', 'import': '扫描入库', 'move': '整理文件',
               'media': '读取媒体信息', 'inspect': '目录巡检', 'match': '刮削匹配',
               'download-library': '下载与入库', 'download': '下载', 'magnet': '外部下载',
               'health-image': '图片修复', 'discovery-search': '站点搜索', 'background': '后台任务'}
TASK_STATUS_LABELS = {'queued': '等待执行', 'running': '正在处理', 'importing': '正在入库',
                      'paused': '已暂停', 'retry': '等待自动重试', 'pending': '待确认',
                      'failed': '失败', 'partial': '部分完成', 'done': '已完成',
                      'cancelled': '已停止', 'external': '已交给外部程序'}


def public_tasks(library, query):
    """Bounded, read-only task status. Raw reports can contain paths and credentials."""
    state = query.get('state', ['all'])[0]
    if state not in {'all', *TASK_STATES}: raise ApiError(400, '无效任务分类')
    offset = max(0, int(query.get('offset', ['0'])[0]))
    limit = max(1, min(100, int(query.get('limit', ['30'])[0])))
    work_id = int(query.get('work_id', ['0'])[0])
    if work_id < 0: raise ApiError(400, '无效影片编号')
    # JSON fields are optional on old/background tasks; malformed payloads stay visible.
    payload = "CASE WHEN length(t.payload)<=32768 AND json_valid(t.payload) THEN t.payload ELSE '{}' END"
    work = f"CASE WHEN json_type({payload},'$.work_id')='integer' THEN json_extract({payload},'$.work_id') END"
    where, values = [], []
    if state != 'all':
        where.append('t.status IN (' + ','.join('?' for _ in TASK_STATES[state]) + ')')
        values.extend(TASK_STATES[state])
    if work_id:
        where.append(work + '=?'); values.append(work_id)
    condition = ' WHERE ' + ' AND '.join(where) if where else ''
    total = library.db.execute('SELECT COUNT(*) FROM tasks t' + condition, values).fetchone()[0]
    rows = library.db.execute(f'''SELECT t.id,t.kind,t.status,t.updated,
        substr(t.error,1,2000) AS error,{payload} AS payload,w.id AS work_id,w.title AS work_title
        FROM tasks t LEFT JOIN works w ON w.id={work}{condition}
        ORDER BY t.updated DESC,t.id DESC LIMIT ? OFFSET ?''', [*values, limit, offset]).fetchall()
    items = []
    for row in rows:
        data = json.loads(row['payload'])
        data = data if isinstance(data, dict) else {}
        status = row['status'] if row['status'] in TASK_STATUS_LABELS else 'unknown'
        reason = ''
        error = (row['error'] or '').lower()
        # Do not pass through exception strings, URLs, payload titles or file locations.
        if status in {'pending', 'retry', 'failed', 'partial'}:
            if row['kind'] == 'inspect' and status == 'pending': reason = '发现缺失文件，请在电脑核对后处理。'
            elif any(word in error for word in ('唯一匹配', '候选', '多个编号', 'ambiguous')): reason = '影片匹配需要确认，请在电脑选择正确的资料。'
            elif any(word in error for word in ('timeout', 'timed out', 'network', '连接', '网络', 'tls', 'http')): reason = '来源或网络请求未完成，请检查电脑端网络与来源设置。'
            elif any(word in error for word in ('permission', '权限', '拒绝访问')): reason = '电脑无法访问所需文件或目录，请检查访问权限。'
            elif any(word in error for word in ('file exists', '同名', '已存在', '冲突')): reason = '文件或资料存在冲突，请在电脑核对。'
            elif status == 'pending': reason = '需要在电脑确认后继续。'
            elif status == 'retry': reason = '等待电脑自动重试；详细原因可在电脑任务中心查看。'
            else: reason = '有未完成项，请在电脑任务中心查看详情与重试。'
        elif status == 'external': reason = '已交给外部程序，后续进度请在电脑查看。'
        stage = data.get('stage')
        stage_label = {'identify':'识别与补充资料','organize':'整理文件',
                       'transfer':'传输视频','register':'已下载 · 入库'}.get(stage,'') if isinstance(stage,str) else ''
        label = TASK_LABELS.get(row['kind'], '后台任务')
        if row['kind'] == 'background' and isinstance(data.get('title'), str):
            for prefix, name in [('检查缺失影片资料', '资料检查'), ('补全缺失影片资料', '资料补全'), ('强制更新影片资料', '资料更新'),
                                 ('重试缺失图片', '图片修复'), ('读取视频版本', '版本检查'),
                                 ('检查重复候选', '重复检查'), ('导出 NFO', 'NFO 导出'),
                                 ('自动识别', '自动入库'), ('快速导入', '扫描入库'),
                                 ('刮削', '刮削匹配'), ('整理', '整理文件')]:
                if data['title'].startswith(prefix): label = name; break
        progress = data.get('progress')
        if (not isinstance(progress, dict) or
            any(type(progress.get(key)) not in (int, float) or not math.isfinite(progress[key]) or not 0 <= progress[key] <= 9e15
                for key in ('completed', 'total'))):
            progress = None
        else:
            progress = {key: progress[key] for key in ('completed', 'total')}
            progress['unit'] = 'bytes' if data['progress'].get('unit') == 'bytes' else 'items'
        identifier = row['id']
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,160}', identifier): identifier = hashlib.sha256(identifier.encode()).hexdigest()
        items.append({'id': identifier, 'kind': row['kind'] if row['kind'] in TASK_LABELS else 'background',
                      'label': label, 'status': status,
                      'status_label': TASK_STATUS_LABELS.get(status, '状态未知'), 'updated': row['updated'],
                      'work_id': row['work_id'], 'work_title': row['work_title'], 'stage': stage_label,
                      'reason': reason, 'progress': progress, 'device': 'computer', 'actions': []})
    return {'items': items, 'total': total, 'offset': offset, 'limit': limit, 'read_only': True}


class LanServer:
    def __init__(self, directory, host='0.0.0.0', port=8097, clock=time.monotonic, discovery_port=8098, remote=None, budget=None):
        self.directory, self.host, self.port, self.clock = Path(directory), host, port, clock
        lib = Library(directory)
        self.token = ensure_token(lib)
        from .task_journal import TaskBudget
        self.budget=budget or TaskBudget(lib.setting('background_concurrency',1))
        lib.close()
        self.lock = threading.RLock()
        self.sessions = {}
        self.file_connections = {}
        self.deleting = {}
        self.http = None
        self.thread = None
        self.discovery = None
        self.discovery_port = discovery_port
        self.downloads = None
        self.remote = remote
        self.discovery_jobs = None
        self.cover_slots = threading.BoundedSemaphore(3)
        self.active_covers = set()
        self.thumbnail_slots = threading.BoundedSemaphore(1)
        self.thumbnail_failures = {}
        from concurrent.futures import ThreadPoolExecutor
        self.bookmark_pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix='Bookmark')
        self.bookmark_slots=threading.BoundedSemaphore(8)
        self.closing=threading.Event()

    def check_playable(self, file_id):
        # Called with self.lock held. Expiry recovers from a lost GUI process.
        if self.deleting.get(file_id, 0) > self.clock():
            raise ApiError(409, '正在删除此视频')
        self.deleting.pop(file_id, None)

    def prepare_delete(self, file_ids, active):
        selected = set(file_ids)
        with self.lock:
            if not active:
                for key in selected:
                    self.deleting.pop(key, None)
                return
            deadline = self.clock() + 120
            self.deleting.update(dict.fromkeys(selected, deadline))
            for key, state in list(self.sessions.items()):
                if state['file_id'] in selected:
                    self.sessions.pop(key)
            connections = [conn for conn, key in self.file_connections.items() if key in selected]
        for conn in connections:
            try:
                conn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def capture_bookmark(self,identifier):
        if self.closing.is_set() or not self.bookmark_slots.acquire(blocking=False):return
        slots=self.bookmark_slots;closing=self.closing
        def run():
            library=Library(self.directory,initialize=False)
            acquired=False
            try:
                self.budget.acquire(closing.is_set,resource='cpu');acquired=True
                from .media_tools import capture_bookmark
                capture_bookmark(library,identifier,closing.is_set)
            except Exception:pass  # A saved time bookmark remains usable without its optional screenshot.
            finally:
                library.close();slots.release()
                if acquired:self.budget.release()
        try:self.bookmark_pool.submit(run)
        except RuntimeError:slots.release()

    def start(self):
        if self.http:
            return
        if self.closing.is_set():
            from concurrent.futures import ThreadPoolExecutor
            self.closing=threading.Event();self.bookmark_slots=threading.BoundedSemaphore(8)
            self.bookmark_pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix='Bookmark')
        from .downloads import DownloadQueue
        self.downloads = DownloadQueue(self.directory,budget=self.budget)
        from .discovery_search import DiscoverySearchJobs
        self.discovery_jobs = DiscoverySearchJobs(self.directory, self.budget)
        service = self
        class Handler(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'
            server_version = 'LumenLAN/1'
            sys_version = ''

            def setup(self):
                super().setup()
                self.connection.settimeout(25)

            def log_message(self, *_):
                pass  # Never log auth headers or URLs containing user search terms.

            def send_json(self, status, value):
                data = json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8')
                self.send_response(status)
                self.send_header('Content-Type','application/json; charset=utf-8')
                self.send_header('Content-Length',str(len(data)))
                self.send_header('Cache-Control','no-store')
                self.send_header('X-Content-Type-Options','nosniff')
                self.send_header('Connection','close')
                self.end_headers()
                if self.command != 'HEAD':
                    self.wfile.write(data)
                self.close_connection = True

            def do_GET(self): self.dispatch()
            def do_HEAD(self): self.dispatch()
            def do_POST(self): self.dispatch()

            def dispatch(self):
                library = None
                try:
                    supplied = self.headers.get('Authorization','')
                    if not hmac.compare_digest(supplied.encode(), ('Bearer '+service.token).encode()):
                        raise ApiError(401,'访问密钥不正确，请在电脑端设置中查看')
                    parts = urlsplit(self.path)
                    query = parse_qs(parts.query,keep_blank_values=True)
                    path = parts.path
                    library = Library(service.directory, initialize=False)
                    body = {}
                    if self.command == 'POST':
                        length = int(self.headers.get('Content-Length','0'))
                        if not 0 < length <= 16384 or self.headers.get('Transfer-Encoding'):
                            raise ApiError(413,'请求内容大小无效')
                        body = json.loads(self.rfile.read(length))
                        if not isinstance(body,dict): raise ApiError(400,'请求内容须为对象')
                    if self.command == 'POST' and path.startswith('/api/media-libraries'):
                        raise ApiError(403,'媒体库配置仅可在电脑端修改')
                    if self.command in {'GET','HEAD'}:
                        if path == '/api/media-libraries':
                            from .media_libraries import list_libraries
                            return self.send_json(200,{'items':list_libraries(library,public=True)})
                        if path == '/api/discovery/providers':
                            from .discovery_search import search_providers
                            return self.send_json(200, {'items': search_providers(library)})
                        match = re.fullmatch(r'/api/discovery/search/([a-f0-9]{32})', path)
                        if match:
                            state = service.discovery_jobs.status(library, match[1])
                            if state is None: raise ApiError(404, '站点搜索任务不存在')
                            return self.send_json(200, state)
                        if path == '/api/queue-titles':
                            ids=[int(v) for v in query.get('ids',[''])[0].split(',') if v]
                            if len(ids)>10000:raise ApiError(400,'队列过长')
                            rows=library.db.execute("SELECT id,title,kind,json_extract(metadata,'$.external_ids') FROM works WHERE id IN ("+','.join('?' for _ in ids)+')',ids) if ids else []
                            return self.send_json(200,{'titles':{str(r[0]):display_title({'title':r[1],'kind':r[2],'external_ids':json.loads(r[3] or '{}')}) for r in rows}})
                        if path == '/api/lists':
                            return self.send_json(200, {'items':[{'name':r[0],'filters':json.loads(r[1])} for r in library.db.execute('SELECT name,filters FROM lists ORDER BY name')]})
                        if path == '/api/play-queue':
                            return self.send_json(200,library.setting('queue',{'ids':[],'index':0,'repeat':'off'}))
                        if path == '/api/remote':
                            if not service.remote or not library.setting('remote_enabled',False):raise ApiError(403,'请在电脑设置中启用手机遥控')
                            return self.send_json(200,service.remote.state())
                        match=re.fullmatch(r'/api/files/(\d+)/(preferences|bookmarks)',path)
                        if match:
                            from .media_tools import preferences,bookmarks
                            return self.send_json(200,preferences(library,int(match[1])) if match[2]=='preferences' else {'items':self.bookmarks(library,int(match[1]))})
                        match=re.fullmatch(r'/api/bookmarks/([a-f0-9]{32})/image',path)
                        if match:
                            row=library.db.execute('SELECT image FROM bookmarks WHERE id=?',(match[1],)).fetchone()
                            if not row or not row['image']:raise ApiError(404,'书签截图尚未生成')
                            target=Path(row['image']).resolve()
                            if not target.is_relative_to((service.directory/'cache').resolve()):raise ApiError(403,'截图不在缓存内')
                            return self.send_file(target,'image/jpeg')
                        if path == '/api/info':
                            return self.send_json(200,{'name':'Lumen','api_version':1,'streaming':'direct','server_time':now(),'media_libraries':True,'builtin_library_scope':True,'playback_recovery':True})
                        if path == '/api/tasks':
                            return self.send_json(200, public_tasks(library, query))
                        if path == '/api/filters':
                            discovered=query.get('discover',['false'])[0]=='true'
                            filters = self.filters(query,discovery=discovered)
                            if discovered:
                                from .discovery_catalog import discovery_facets
                                return self.send_json(200,discovery_facets(library,filters.get('kinds')))
                            return self.send_json(200, library.filter_options(filters.get('kinds'),media_library_id=filters.get('media_library_id')))
                        if path == '/api/continue':
                            from .continuation import continue_works
                            limit=max(1,min(100,int(query.get('limit',['24'])[0])))
                            items=continue_works(library,limit)
                            return self.send_json(200,{'items':[{**public_work(work,library=library),
                                'resume':public_resume(library,work,work['_resume'])} for work in items],'limit':limit})
                        if path == '/api/other-videos':
                            from .other_videos import PAGE_SIZE, browse_other_videos
                            mode = query.get('mode', ['folders'])[0]
                            folder = query.get('folder', [''])[0]
                            if mode not in {'folders', 'all'} or (folder and (
                                    mode != 'folders' or not re.fullmatch(r'[0-9a-f]{32}', folder))):
                                raise ApiError(400, '无效文件夹')
                            return self.send_json(200, browse_other_videos(
                                library, self.filters(query), mode=mode, folder_id=folder,
                                offset=max(0, int(query.get('offset', ['0'])[0])),
                                limit=max(1, min(60, int(query.get('limit', [str(PAGE_SIZE)])[0])))))
                        if path == '/api/actresses':
                            minimum = max(0, int(query.get('minimum', ['0'])[0]))
                            sort = query.get('sort', ['average'])[0]
                            if sort not in {'average', 'count', 'rated', 'name'}:raise ApiError(400, '无效排序')
                            needle = query.get('q', [''])[0].casefold().strip()
                            result = []
                            for actress in library.actresses(minimum=minimum, order=sort,media_library_id=self.media_id(query)):
                                if needle and needle not in actress['name'].casefold():continue
                                photo = None
                                for work_id in actress.get('work_ids', []):
                                    try:work = library.work(work_id)
                                    except ValueError:continue
                                    for index, actor in enumerate(work['metadata'].get('actors', [])):
                                        if actor.get('name') == actress['name'] and actor.get('photo_cache'):
                                            photo = f'/api/works/{work_id}/actors/{index}/photo';break
                                    if photo:break
                                result.append({'name': actress['name'], 'average': actress.get('average'),
                                               'count': actress.get('count'), 'rated': actress.get('rated'),
                                               'work_ids': actress.get('work_ids', []), 'photo': photo})
                            return self.send_json(200, {'total': len(result), 'items': result})
                        if path in {'/api/works','/api/recommendations','/api/discover'}:
                            items = self.browse_items(library, path, query)
                            offset = max(0,int(query.get('offset',['0'])[0])); limit=max(1,min(100,int(query.get('limit',['40'])[0])))
                            return self.send_json(200,{'total':len(items),'items':[public_work(w,library=library) for w in items[offset:offset+limit]],'offset':offset,'limit':limit})
                        match = re.fullmatch(r'/api/downloads/([a-f0-9]{32})',path)
                        if match:
                            row=library.db.execute('SELECT * FROM tasks WHERE id=? AND kind=?',(match[1],'download-library')).fetchone()
                            if not row: raise ApiError(404,'下载任务不存在')
                            result={key:json.loads(row[key]) if key in {'payload','result'} else row[key] for key in row.keys()}
                            if service.downloads.paused.is_set() and result['status'] in {'queued','running','importing'}:result['status']='paused'
                            return self.send_json(200,result)
                        if path == '/api/stats':
                            return self.send_json(200,library.stats())
                        match = re.fullmatch(r'/api/works/(\d+)/actors/(\d+)/photo',path)
                        if match:
                            work=library.work(int(match[1])); actors=work['metadata'].get('actors',[]); index=int(match[2])
                            if index>=len(actors) or not actors[index].get('photo_cache'):
                                raise ApiError(404,'暂无演员头像')
                            target=Path(actors[index]['photo_cache']).resolve()
                            if not target.is_relative_to((service.directory/'cache').resolve()):
                                raise ApiError(403,'演员头像不在缓存内')
                            return self.send_file(target,'image/jpeg')
                        match = re.fullmatch(r'/api/works/(\d+)/stills/(\d+)',path)
                        if match:
                            from .artwork import still_paths
                            work=library.work(int(match[1]));images=still_paths(work);index=int(match[2])
                            if index>=len(images):raise ApiError(404,'剧照不存在')
                            target=Path(images[index]).resolve()
                            if not target.is_relative_to((service.directory/'cache').resolve()):raise ApiError(403,'剧照路径不在缓存内')
                            return self.send_file(target,'image/jpeg')
                        match = re.fullmatch(r'/api/works/(\d+)(/cover|/thumbnail)?',path)
                        if match:
                            scope=self.media_id(query)
                            work = library.work(int(match[1]),scope) if scope is not None else library.work(int(match[1]))
                            if match[2] == '/thumbnail':
                                from .artwork import selected_artwork_path
                                try:target = selected_artwork_path(library, work, 'thumbnail')
                                except ValueError:raise ApiError(403,'缩略图路径无效')
                                if target is None:raise ApiError(404,'暂无手选缩略图')
                                return self.send_file(target, 'image/jpeg')
                            if match[2] == '/cover':
                                poster_only = work['kind'] in {'movie','vr'}
                                from .artwork import poster_path, PosterPathError, selected_artwork_path
                                try:
                                    cover = poster_path(library, work) if poster_only else (
                                        selected_artwork_path(library, work, 'poster') or work['thumbnail'])
                                except ValueError:raise ApiError(403,'封面路径无效')
                                if not cover:
                                    if not service.cover_slots.acquire(blocking=False):raise ApiError(503,'封面正在载入，请稍后重试')
                                    with service.lock:
                                        duplicate = work['id'] in service.active_covers
                                        if not duplicate: service.active_covers.add(work['id'])
                                    if duplicate:
                                        service.cover_slots.release();raise ApiError(503,'此封面正在载入，请稍后重试')
                                    try:
                                        from .discovery_search import cache_discovery_cover
                                        try:cover = cache_discovery_cover(library, work['id'],poster_only=poster_only)
                                        except PosterPathError:raise ApiError(403,'封面路径无效')
                                        except Exception:raise ApiError(404,'来源封面暂不可用')
                                    finally:
                                        with service.lock:service.active_covers.discard(work['id'])
                                        service.cover_slots.release()
                                if not cover:raise ApiError(404,'暂无封面')
                                target=Path(cover).resolve()
                                if not target.is_relative_to((service.directory/'cache').resolve()):raise ApiError(403,'封面路径不在缓存内')
                                return self.send_file(target,'image/jpeg')
                            result=public_work(work,True,library=library)
                            prefix, parameters = scoped_files(library, scope)
                            rows = library.db.execute(prefix + 'SELECT b.* FROM bookmarks b JOIN files f ON f.id=b.file_id '
                                                      'WHERE f.work_id=? ORDER BY b.file_id,b.position LIMIT 300', [*parameters, work['id']])
                            result['bookmarks']=[{**{key:row[key] for key in row.keys() if key!='image'},'image':f"/api/bookmarks/{row['id']}/image" if row['image'] else None} for row in rows]
                            target=library.resume_file(work['id'],media_library_id=scope) if work['files'] else None
                            result['resume_file_id']=target['id'] if target else None
                            if target:
                                from .continuation import describe
                                result['resume']=describe(target,work['kind'])
                            if work['kind'] in {'movie','series','vr'}:
                                from .downloads import download_choices, download_folder
                                result['download_directory']=str(download_folder(library,work['id']))
                                result['download_targets']=download_choices(library,work)
                                result['external_download_pending']=bool(library.setting('external-download-target:' + str(work['id'])))
                            return self.send_json(200,result)
                        match = re.fullmatch(r'/api/files/(\d+)/stills/(\d+)',path)
                        if match:
                            file=self.file(library,int(match[1]));work=library.work(file['work_id'])
                            images=work['metadata'].get('episode_stills',{}).get(str(file['id']),[])[:40];index=int(match[2])
                            if index>=len(images):raise ApiError(404,'单集剧照不存在')
                            target=Path(images[index]).resolve()
                            if not target.is_relative_to((service.directory/'cache').resolve()):raise ApiError(403,'剧照路径不在缓存内')
                            return self.send_file(target,'image/jpeg')
                        match = re.fullmatch(r'/api/files/(\d+)/preview',path)
                        if match:
                            from .timeline import frame
                            import subprocess
                            file=self.file(library,int(match[1]))
                            second=int(query.get('second',['-1'])[0])
                            if not 0<=second<=864000:raise ApiError(400,'预览时间无效')
                            with service.lock:service.check_playable(file['id'])
                            try:target=frame(service.directory,file,second,service.closing.is_set)
                            except (OSError,ValueError,subprocess.SubprocessError):
                                raise ApiError(503,'未能获取视频预览')
                            return self.send_file(target,'image/jpeg')
                        match = re.fullmatch(r'/api/files/(\d+)/thumbnail',path)
                        if match:
                            from .artwork import file_thumbnail_path, capture_file_thumbnail
                            file=self.file(library,int(match[1]));work=library.work(file['work_id'])
                            fans_file = work['kind'] == 'fans'
                            use_work_artwork = not (fans_file and query.get('frame') == ['1'])
                            try:target=file_thumbnail_path(library,work,file,allow_work_artwork=use_work_artwork)
                            except ValueError:raise ApiError(403,'缩略图路径无效')
                            if target is None:
                                if self.command=='HEAD':raise ApiError(404,'视频缩略图尚未生成')
                                with service.lock:
                                    cooling=service.thumbnail_failures.get(file['id'],0)>service.clock()
                                if cooling:raise ApiError(404,'视频缩略图暂不可用')
                                if not service.thumbnail_slots.acquire(timeout=2):raise ApiError(503,'视频缩略图正在生成，请稍后重试')
                                try:
                                    # Another request may have finished while this one was
                                    # checking its cache; never extract the same frame twice.
                                    try:target=file_thumbnail_path(library,work,file,allow_work_artwork=use_work_artwork)
                                    except ValueError:raise ApiError(403,'缩略图路径无效')
                                    with service.lock:
                                        cooling=service.thumbnail_failures.get(file['id'],0)>service.clock()
                                    if target is None and cooling:raise ApiError(404,'视频缩略图暂不可用')
                                    # Frame extraction stays out of listing requests and is bounded
                                    # even when many home cards request missing thumbnails together.
                                    if target is None:
                                        deadline=time.monotonic()+8
                                        cancelled=lambda:service.closing.is_set() or time.monotonic()>deadline
                                        acquired=False
                                        try:
                                            service.budget.acquire(cancelled,resource='cpu');acquired=True
                                            target=capture_file_thumbnail(library,file,cancelled)
                                        except Exception:
                                            if not acquired:raise ApiError(503,'缩略图生成资源暂忙')
                                            with service.lock:
                                                if len(service.thumbnail_failures)>=256:
                                                    service.thumbnail_failures.pop(next(iter(service.thumbnail_failures)))
                                                service.thumbnail_failures[file['id']]=service.clock()+30
                                            raise ApiError(404,'视频缩略图暂不可用')
                                        finally:
                                            if acquired:service.budget.release()
                                finally:service.thumbnail_slots.release()
                            from .fans import file_modified_day
                            date = file_modified_day(file['path']) if fans_file else ''
                            return self.send_file(target, 'image/jpeg', modified_date=date)
                        match = re.fullmatch(r'/api/files/(\d+)/(stream|mobile4k|subtitles)(?:/(\d+))?',path)
                        if match:
                            file=self.file(library,int(match[1])); target=Path(file['path']).resolve()
                            if match[2]=='mobile4k' and match[3] is None:
                                from .mobile_video import phone_copy
                                copy = phone_copy(library,file)
                                if not copy:raise ApiError(404,'4K 副本不可用，请刷新影片')
                                return self.send_media(file['id'],copy,'video/mp4')
                            if match[2]=='stream' and match[3] is None:
                                return self.send_media(file['id'],target,mimetypes.guess_type(target.name)[0] or 'application/octet-stream')
                            subtitles=sorted(p for p in target.parent.iterdir() if p.is_file() and not p.is_symlink() and p.suffix.lower() in {'.srt','.vtt','.ass','.ssa'} and (p.stem==target.stem or p.name.startswith(target.stem+'.')))
                            types={'.srt':'application/x-subrip','.vtt':'text/vtt','.ass':'text/x-ssa','.ssa':'text/x-ssa'}
                            if match[3] is not None:
                                index=int(match[3])
                                if index>=len(subtitles):raise ApiError(404,'字幕不存在')
                                return self.send_media(file['id'],subtitles[index],types[subtitles[index].suffix.lower()])
                            return self.send_json(200,{'items':[{'name':p.name,'mime':types[p.suffix.lower()],'url':f'/api/files/{file["id"]}/subtitles/{i}'} for i,p in enumerate(subtitles)]})
                    else:
                        if path == '/api/discovery/search':
                            try:
                                identifier = service.discovery_jobs.submit(body.get('query',''),body.get('tag',''),body.get('plugin',''))
                            except OverflowError as error:raise ApiError(429,str(error))
                            except RuntimeError as error:raise ApiError(503,str(error))
                            return self.send_json(202,{'task_id':identifier})
                        if path=='/api/remote':
                            if not service.remote or not library.setting('remote_enabled',False):raise ApiError(403,'请在电脑设置中启用手机遥控')
                            if body.get('action')=='shutdown' and not library.setting('remote_shutdown_enabled',False):raise ApiError(403,'请在电脑设置中允许手机关机')
                            return self.send_json(202,{'command_id':service.remote.submit(body)})
                        match=re.fullmatch(r'/api/files/(\d+)/(preferences|bookmarks)',path)
                        if match:
                            from .media_tools import preferences,add_bookmark
                            if match[2]=='preferences':return self.send_json(200,preferences(library,int(match[1]),body))
                            if not body.keys()<={'position','title','note'}:raise ApiError(400,'无效书签参数')
                            item=add_bookmark(library,int(match[1]),body.get('position'),body.get('title',''),body.get('note',''))
                            service.capture_bookmark(item['id'])
                            return self.send_json(201,{'id':item['id']})
                        match=re.fullmatch(r'/api/bookmarks/([a-f0-9]{32})/(delete|capture)',path)
                        if match:
                            from .media_tools import delete_bookmark
                            if match[2]=='capture':
                                if not library.db.execute('SELECT 1 FROM bookmarks WHERE id=?',(match[1],)).fetchone():raise ApiError(404,'书签不存在')
                                service.capture_bookmark(match[1]);return self.send_json(202,{'ok':True})
                            delete_bookmark(library,match[1]);return self.send_json(200,{'ok':True})
                        match=re.fullmatch(r'/api/works/(\d+)/(downloads|download-directory|import-downloads)',path)
                        if match:
                            work_id=int(match[1]);library.work(work_id)
                            if match[2]=='download-directory':
                                from .downloads import set_download_folder
                                directory=body.get('directory','')
                                if not isinstance(directory,str): raise ApiError(400,'目录须为文本')
                                return self.send_json(200,{'directory':set_download_folder(library,work_id,directory)})
                            task_id=service.downloads.submit(work_id,body.get('index'),action='import' if match[2]=='import-downloads' else 'download',
                                                             kind=body.get('kind'),media_library_id=body.get('media_library_id'))
                            return self.send_json(202,{'task_id':task_id})
                        if path == '/api/lists':
                            name=body.get('name','')
                            if not isinstance(name,str):raise ApiError(400,'片单名称无效')
                            name=name.strip()
                            if not name or len(name)>100:raise ApiError(400,'片单名称无效')
                            filters=body.get('filters')
                            from .catalog import validate_filters
                            validate_filters(filters)
                            with library.db:library.db.execute('INSERT OR REPLACE INTO lists VALUES (?,?)',(name,json.dumps(filters,ensure_ascii=False)))
                            return self.send_json(200,{'ok':True})
                        if path == '/api/play-queue':
                            return self.send_json(200,library.edit_queue(body.get('ids'),body.get('repeat')))
                        if path == '/api/fans/merge':
                            merged=library.merge_fans_folders(body.get('ids'),body.get('target_id'),creator=body.get('creator'))
                            return self.send_json(200,{'ok':True,'result':merged,'work':public_work(library.work(merged['work_id']),detail=True,library=library)})
                        match=re.fullmatch(r'/api/works/(\d+)/watched',path)
                        if match:
                            library.set_watched(int(match[1]),body.get('state'),body.get('file_id'),media_library_id=self.media_id(query))
                            return self.send_json(200,{'ok':True})
                        if path == '/api/queue':
                            filters=self.filters({k:[str(v)] for k,v in body.items() if k in {'kind','q','favorite','watchlist','disliked','tag','actor','year_min','year_max','rating_min','tags_all','tags_any','tags_not','sort','direction','watch_state','media_library_id'}})
                            ids=[w['id'] for w in library.query(filters)]
                            random.SystemRandom().shuffle(ids)
                            return self.send_json(200,{'ids':ids})
                        if path == '/api/queue/from-browse':
                            browse_path = body.get('browse_path')
                            ordered=body.get('ordered',False)
                            if (type(ordered) is not bool or set(body)-{'browse_path','ordered'} or not isinstance(browse_path,str) or
                                not browse_path.startswith('/api/') or len(browse_path)>16000 or
                                any(ord(char)<32 for char in browse_path)):
                                raise ApiError(400,'无效媒体列表路径')
                            browse = urlsplit(browse_path)
                            if browse.scheme or browse.netloc or browse.fragment or browse.path not in {'/api/works','/api/discover','/api/recommendations'}:
                                raise ApiError(400,'不支持的媒体列表路径')
                            parameters = parse_qs(browse.query,keep_blank_values=True,max_num_fields=40)
                            allowed = {'offset','limit','kind','q','favorite','watchlist','disliked','tag','actor','year',
                                       'year_min','year_max','rating_min','tags_all','tags_any','tags_not','sort','direction','watch_state',
                                       'list','ids','source','category','tag_q','media_library_id'}
                            if not parameters.keys() <= allowed or any(len(values)!=1 for values in parameters.values()):
                                raise ApiError(400,'无效媒体列表参数')
                            # The full matching collection is used, regardless of the visible page.
                            # This only returns an Android queue; the PC queue remains untouched.
                            if not ordered and browse.path=='/api/works' and parameters.keys()<={'kind'}:
                                filters=self.filters(parameters);kinds=filters.get('kinds',[])
                                condition=' WHERE w.kind=?' if kinds else ''
                                rows=library.db.execute('SELECT f.work_id,f.path,f.root FROM files f JOIN works w ON w.id=f.work_id'+condition,kinds)
                            else:
                                items=self.browse_items(library,browse.path,parameters)
                                rows=((work['id'],file['path'],file['root']) for work in items for file in work['files'])
                            ids=playable_queue_ids(rows)
                            if not ordered:random.SystemRandom().shuffle(ids)
                            return self.send_json(200,{'ids':ids})
                        match=re.fullmatch(r'/api/works/(\d+)/personal',path)
                        if match:
                            library.work(int(match[1]))
                            if not body or not body.keys()<={'rating','favorite','watchlist','disliked','liked'}:raise ApiError(400,'无效个人字段')
                            for key in ['favorite','watchlist','disliked','liked']:
                                if key in body and type(body[key]) is not bool:raise ApiError(400,'标记须为布尔值')
                            library.update_personal(int(match[1]),**body)
                            work=library.work(int(match[1]))
                            return self.send_json(200,{'ok':True,'personal':{key:work[key] for key in ['rating','favorite','watchlist','liked','disliked']}})
                        if path == '/api/playback/start':
                            file=self.file(library,int(body.get('file_id',0)))
                            if file['duration'] <= 0:
                                from .core import probe
                                file['duration'] = probe(file['path'])
                                with library.db:
                                    library.db.execute('UPDATE files SET duration=? WHERE id=?',(file['duration'],file['id']))
                            with service.lock:
                                service.check_playable(file['id'])
                                service.expire(library)
                                if len(service.sessions)>=128:raise ApiError(429,'活动播放会话过多')
                                session=uuid.uuid4().hex
                                with library.db:library.db.execute('INSERT INTO sessions(id,file_id,started) VALUES (?,?,?)',(session,file['id'],now()))
                                revision=str(playback_recovery.revision(library,file['id']))
                                service.sessions[session]={'file_id':file['id'],'time':service.clock(),'position':file['position'],'playing':False,'seq':-1,'duration':file['duration'],'revision':revision}
                            return self.send_json(200,{'session_id':session,'revision':revision,'identity':file['digest']})
                        if path == '/api/playback/recover':
                            return self.send_json(200,playback_recovery.recover(library,body))
                        match=re.fullmatch(r'/api/playback/([a-f0-9]{32})/(tick|stop)',path)
                        if match:
                            return self.send_json(200,service.tick(library,match[1],body,match[2]=='stop'))
                    raise ApiError(404,'接口不存在')
                except ApiError as exc:
                    self.send_json(exc.status,{'error':exc.message})
                except (ValueError,TypeError,KeyError,OverflowError):
                    self.send_json(400,{'error':'请求参数无效或媒体不存在'})
                except (BrokenPipeError,ConnectionResetError,TimeoutError):
                    pass
                except FileNotFoundError:
                    self.send_json(404,{'error':'文件离线或已移动'})
                except Exception:
                    logging.exception('LAN request failed')
                    self.send_json(500,{'error':'服务端处理失败，请查看电脑端日志'})
                finally:
                    if library: library.close()

            def browse_items(self,library,path,query):
                """One unpaginated collection for browsing and Android's scoped shuffle."""
                filters = self.filters(query,discovery=path=='/api/discover')
                saved_ids = None
                if query.get('list',[''])[0]:
                    row = library.db.execute('SELECT filters FROM lists WHERE name=?',(query['list'][0],)).fetchone()
                    if not row:raise ApiError(404,'片单不存在')
                    saved = json.loads(row[0])
                    from .catalog import validate_filters
                    validate_filters(saved)
                    saved_scope = saved.get('media_library_id')
                    if saved_scope is not None:
                        if filters.get('media_library_id', saved_scope) != saved_scope:
                            return []
                        filters['media_library_id'] = saved_scope
                    saved_ids = {work['id'] for work in library.query({**saved,'local':True})}
                    # Empty/default client controls never erase the saved constraints.
                    # Current filters are intersected rather than merged by field name.
                    if 'sort' not in query:filters['sort'] = saved.get('sort','added')
                    if 'direction' not in query:filters['descending'] = saved.get('descending',True)
                if path == '/api/discover':
                    from .discovery_catalog import query_discovery
                    items = query_discovery(library,filters,source=query.get('source',[''])[0],
                                            category=query.get('category',[''])[0],tag_query=query.get('tag_q',[''])[0])
                else:
                    items = library.query(filters)
                if saved_ids is not None:items = [work for work in items if work['id'] in saved_ids]
                if path == '/api/recommendations':
                    selected = {work['id']:work for work in items}
                    items = [{**selected[work['id']],'reasons':work.get('reasons',[])} for work in library.recommendations() if work['id'] in selected]
                return items

            def media_id(self,query):
                raw=query.get('media_library_id',[''])[0]
                if raw=='':return None
                if raw==BUILTIN_SCOPE:return BUILTIN_SCOPE
                try:value=int(raw)
                except (ValueError,TypeError):raise ApiError(400,'无效媒体库编号')
                if value<1:raise ApiError(400,'无效媒体库编号')
                return value

            def filters(self,query,discovery=False):
                filters={'query':query.get('q',[''])[0]}
                scope=self.media_id(query)
                if scope is not None:filters['media_library_id']=scope
                kind=query.get('kind',[''])[0]
                if kind:
                    if kind not in {'movie','series','other','vr','fans'}:raise ApiError(400,'无效媒体类型')
                    filters['kinds']=[kind]
                if query.get('favorite',[''])[0].lower() in {'true','1'}:filters['favorite']=True
                if query.get('watchlist',[''])[0].lower() in {'true','1'}:filters['watchlist']=True
                if query.get('disliked',[''])[0].lower() in {'true','1'}:filters['disliked']=True
                if query.get('tag', [''])[0]:
                    filters['tags_all'] = [query['tag'][0]]
                if query.get('tags_all', [''])[0]:
                    tags = [tag.strip() for tag in query['tags_all'][0].replace('，',',').split(',') if tag.strip()]
                    if tags:filters['tags_all'] = filters.get('tags_all', []) + tags
                for field in ('tags_any','tags_not'):
                    if query.get(field,[''])[0]:
                        tags=[tag.strip() for tag in query[field][0].replace('，',',').split(',') if tag.strip()]
                        if tags:filters[field]=tags
                if query.get('actor', [''])[0]:
                    filters['actor'] = query['actor'][0]
                if query.get('year', [''])[0]:
                    year = int(query['year'][0])
                    if not 1800 <= year <= 2200: raise ApiError(400, '无效年份')
                    filters.update(year_min=year, year_max=year)
                for field, low, high in [('year_min', 1800, 2200), ('year_max', 1800, 2200), ('rating_min', 0, 10)]:
                    if query.get(field, [''])[0]:
                        value = int(query[field][0])
                        if not low <= value <= high: raise ApiError(400, '无效筛选数值')
                        filters[field] = value
                sort=query.get('sort',['discovered' if discovery else 'added'])[0]
                from .catalog import SORTS
                from .discovery_catalog import DISCOVERY_SORTS
                if sort not in (DISCOVERY_SORTS if discovery else SORTS):raise ApiError(400,'无效排序')
                if 'ids' in query:
                    raw=query['ids'][0]
                    entries=raw.split(',') if raw else []
                    if len(entries)>1000 or any(not value.isdecimal() or int(value)<=0 for value in entries):raise ApiError(400,'无效搜索结果编号')
                    filters['ids']=list(dict.fromkeys(int(value) for value in entries))
                state=query.get('watch_state',[''])[0]
                if state not in {'','unwatched','progress','completed'}:raise ApiError(400,'无效观看状态')
                filters.update(sort=sort,descending=query.get('direction',['desc'])[0]!='asc',watch_state=state)
                return filters

            def bookmarks(self,library,file_id):
                from .media_tools import bookmarks
                return [{**{k:v for k,v in row.items() if k!='image'},'image':f"/api/bookmarks/{row['id']}/image" if row['image'] else None} for row in bookmarks(library,file_id)]

            def file(self,library,file_id):
                row=library.db.execute('SELECT * FROM files WHERE id=?',(file_id,)).fetchone()
                if not row:raise ApiError(404,'媒体文件不存在')
                target=Path(row['path']).resolve()
                if not target.is_relative_to(Path(row['root']).resolve()):raise ApiError(403,'文件不在媒体目录内')
                if not target.is_file():raise ApiError(404,'媒体文件离线')
                return dict(row)

            def send_media(self, file_id, path, mime):
                with service.lock:
                    service.check_playable(file_id)
                    service.file_connections[self.connection] = file_id
                try:
                    return self.send_file(path, mime)
                finally:
                    with service.lock:
                        service.file_connections.pop(self.connection, None)

            def send_file(self,path,mime,*,modified_date=''):
                with path.open('rb') as stream:
                    size=path.stat().st_size
                    try:
                        start,end,status=parse_range(self.headers.get('Range'),size)
                    except ApiError:
                        self.send_response(416)
                        self.send_header('Content-Range',f'bytes */{size}')
                        self.send_header('Content-Length','0')
                        self.send_header('Connection','close')
                        self.end_headers();self.close_connection=True
                        return
                    self.send_response(status)
                    self.send_header('Content-Type',mime)
                    self.send_header('Accept-Ranges','bytes')
                    self.send_header('Content-Length',str(max(0,end-start+1)))
                    self.send_header('X-Content-Type-Options','nosniff')
                    self.send_header('Cache-Control','private, max-age=300' if mime.startswith('image/') else 'no-store')
                    if modified_date:self.send_header('X-Lumen-Video-Modified-Date',modified_date)
                    self.send_header('Connection','close')
                    if status==206:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
                    self.end_headers();self.close_connection=True
                    if self.command=='HEAD':return
                    stream.seek(start);remaining=end-start+1
                    while remaining>0:
                        data=stream.read(min(256*1024,remaining))
                        if not data:break
                        self.wfile.write(data);remaining-=len(data)

        self.http=ThreadingHTTPServer((self.host,self.port),Handler)
        self.http.daemon_threads=True
        self.port=self.http.server_port
        self.thread=threading.Thread(target=self.http.serve_forever,name='LumenLAN',daemon=True)
        self.thread.start()
        if self.discovery_port is not None:
            from .discovery import DiscoveryResponder
            try:
                self.discovery = DiscoveryResponder(self.host, self.port, self.discovery_port)
            except OSError:
                logging.getLogger(__name__).warning('局域网发现不可用，仍可手动输入服务端地址')

    def expire(self,library):
        expired=[key for key,s in self.sessions.items() if self.clock()-s['time']>3600]
        for key in expired:
            with library.db:library.db.execute('UPDATE sessions SET ended=? WHERE id=?',(now(),key))
            self.sessions.pop(key)

    def tick(self,library,key,body,stop=False):
        with self.lock:
            self.expire(library)
            state=self.sessions.get(key)
            if state is None:raise ApiError(404,'播放会话已结束，请重新播放')
            position=float(body.get('position',0)); seq=int(body.get('seq',-1));rate=float(body.get('rate',1))
            if not math.isfinite(position) or not math.isfinite(rate) or not 0<=position<=state['duration']+10 or not .25<=rate<=4:
                raise ApiError(400,'播放位置或速度无效')
            if seq<=state['seq']:return {'ok':True,'duplicate':True,'revision':state['revision']}
            for field in ['playing','seeking','completed']:
                if field in body and type(body[field]) is not bool:raise ApiError(400,'播放状态须为布尔值')
            playing=body.get('playing',False)
            elapsed=self.clock()-state['time'];advance=position-state['position'];watched=0
            if state['playing'] and playing and not body.get('seeking') and 0<elapsed<=3 and 0<advance<=elapsed*rate+.6:
                watched=min(elapsed,advance/rate)
            with library.db:
                library.db.execute('UPDATE sessions SET watched=watched+? WHERE id=?',(watched,key))
                if watched:
                    library.db.execute('INSERT INTO activity VALUES (?,?,?) ON CONFLICT(session_id,day) DO UPDATE SET watched=watched+excluded.watched',(key,datetime.now().date().isoformat(),watched))
                completed=bool(body.get('completed') and state['duration']>0 and position>=state['duration']-3)
                revision=playback_recovery.write_position(library,state['file_id'],position,completed)
                if stop:library.db.execute('UPDATE sessions SET ended=? WHERE id=?',(now(),key))
            state.update(time=self.clock(),position=position,playing=playing,seq=seq,revision=revision)
            if stop:self.sessions.pop(key,None)
            return {'ok':True,'revision':revision}

    def stop(self):
        self.closing.set()
        if self.discovery_jobs:
            self.discovery_jobs.stop();self.discovery_jobs = None
        self.bookmark_pool.shutdown(wait=False,cancel_futures=True)
        if self.remote:self.remote.clear()
        if self.downloads:
            self.downloads.stop()
            self.downloads = None
        if self.discovery:
            self.discovery.stop()
            self.discovery = None
        if self.http:
            self.http.shutdown();self.http.server_close();self.thread.join(timeout=5)
            self.http=None
            library=Library(self.directory)
            with self.lock,library.db:
                for key in self.sessions:library.db.execute('UPDATE sessions SET ended=? WHERE id=?',(now(),key))
                self.sessions.clear()
            library.close()
