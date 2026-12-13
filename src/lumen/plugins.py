from __future__ import annotations
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.parse import urljoin, urlparse
import httpx
from .core import identity, now, check_cancelled, ImportCancelled, media_process
from . import bangumi, tmdb

CAPABILITIES = {'search', 'detail', 'discover', 'actors'}


def external_ids_conflict(stored, incoming):
    """Historical aliases may identify the same work; compare each namespace as a set."""
    def canonical(namespace, value):
        text = str(value).strip()
        if namespace in {'jav', 'dmm', 'product_code', 'catalog_number'}:
            from .javinizer import movie_code
            import re
            if re.fullmatch(r'FC2[-_ ]*(?:PPV[-_ ]*)?\d{5,9}|(?:\d{1,3})?[A-Z]{2,12}[-_ ]?\d{2,8}|[A-Z]\d{1,2}[-_ ]\d{2,8}|\d{6}[-_]\d{2,4}',text,re.I):
                try:return movie_code(text)
                except ValueError:pass
        if namespace == 'imdb':return text.casefold()
        if namespace in {'tmdb', 'tvdb'} and text.isdecimal():return str(int(text))
        return text
    known = {}
    for namespace, value in stored:
        known.setdefault(namespace, set()).add(canonical(namespace, value))
    return any(namespace in known and canonical(namespace, value) not in known[namespace]
               for namespace, value in incoming.items())

# Some sites redirect non-browser clients to a verification page. These are plain
# request headers; interactive challenges still fail instead of being bypassed.
BROWSER_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
    'Accept-Language': 'zh-CN,zh;q=0.9,ja;q=0.8,en;q=0.7',
}


def validate_actor(item):
    """Independent people records are not media records and never create works."""
    if not isinstance(item, dict) or not isinstance(item.get('name'), str) or not item['name'].strip() or len(item['name']) > 200 or not item.get('id'):
        raise ValueError('演员资料缺少 name / id')
    if item.get('gender', 'unknown') not in {'female', 'male', 'unknown'}:
        raise ValueError('无效演员性别')
    aliases = item.get('aliases', [])
    if not isinstance(aliases, list) or len(aliases) > 100 or any(not isinstance(name, str) or len(name) > 200 for name in aliases):
        raise ValueError('演员 aliases 须为至多 100 个姓名的数组')
    for field in ('url', 'photo', 'photo_page'):
        address = item.get(field)
        if field == 'url' or address:
            parsed = urlparse(address if isinstance(address, str) else '')
            if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username or parsed.password:
                raise ValueError('演员来源及头像须为完整 HTTP(S) URL')


def match_media_kind(library, plugin_id, record, work_id, kind, *, confirmed=False):
    """Keep a deliberately assigned local type for updates of the same source."""
    source_kind = record.get('kind', kind)
    if source_kind == kind or {source_kind, kind} == {'movie', 'vr'} or confirmed:
        return {**record, 'kind': kind}
    owner = library.db.execute('SELECT work_id FROM sources WHERE plugin=? AND source_id=?',
                               (plugin_id, str(record['id']))).fetchone()
    if owner and owner[0] == work_id:
        return {**record, 'kind': kind}
    return None


def validate_metadata(item):
    if not isinstance(item, dict) or not isinstance(item.get('title'), str) or not item['title'].strip() or not item.get('id'):
        raise ValueError('元数据缺少 title / id')
    if item.get('kind', 'movie') not in {'movie', 'series', 'vr'} or urlparse(item.get('url','')).scheme not in {'http','https'}:
        raise ValueError('无效媒体类型或来源 URL')
    stills=item.get('stills',[])
    if not isinstance(stills,list) or len(stills)>40 or any(not isinstance(url,str) or urlparse(url).scheme not in {'http','https'} for url in stills):
        raise ValueError('stills 须为至多 40 个 HTTP/HTTPS 图片 URL')
    method=item.get('download_method')
    if method is not None and method not in {'magnet','direct'}:
        raise ValueError('download_method 须为 magnet 或 direct')
    downloads=item.get('download_url',[])
    if not isinstance(downloads,list) or len(downloads)>40:
        raise ValueError('download_url 须为至多 40 项的数组')
    for entry in downloads:
        if not isinstance(entry,dict) or not isinstance(entry.get('url'),str) or not isinstance(entry.get('description',''),str):
            raise ValueError('下载项须包含 url，description 须为字符串')
        selected=entry.get('method',method)
        scheme=urlparse(entry['url']).scheme
        if selected not in {'magnet','direct'} or (selected=='magnet' and scheme!='magnet') or (selected=='direct' and scheme not in {'http','https'}):
            raise ValueError('下载方式与 URL 协议不匹配')
    for field in ['tags','aliases','directors']:
        if not isinstance(item.get(field,[]),list) or any(not isinstance(v,str) for v in item.get(field,[])):
            raise ValueError(field + ' 须为字符串数组')
    if not isinstance(item.get('actors',[]),list) or any(not isinstance(a,dict) or not isinstance(a.get('name'),str) or a.get('gender','unknown') not in {'female','male','unknown'} or not isinstance(a.get('aliases',[]),list) or any(not isinstance(n,str) for n in a.get('aliases',[])) for a in item.get('actors',[])):
        raise ValueError('无效演员数据')
    if not isinstance(item.get('external_ids',{}),dict) or any(not isinstance(k,str) or v is not None and not isinstance(v,(str,int)) for k,v in item.get('external_ids',{}).items()):
        raise ValueError('external_ids 须为命名空间到字符串/数字的映射')
    if item.get('year') is not None and (type(item['year']) is not int or not 1800 <= item['year'] <= 2200):
        raise ValueError('年份须为 1800–2200 的整数或空')
    if item.get('rating') is not None and (type(item['rating']) not in {float,int} or not 0 <= item['rating'] <= 10):
        raise ValueError('来源评分须归一到 0–10 或空')



class Plugins:
    def __init__(self, library):
        self.library = library
        self.cancelled=getattr(library,'cancelled',None)
        self.root = library.directory / 'plugins'
        self.root.mkdir(exist_ok=True)

    def install(self, folder):
        folder = Path(folder)
        manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
        if manifest.get('id') == 'javsp-local' and folder.resolve() != self.builtin_numbered_plugin('javsp-local').resolve():
            raise ValueError('JavSP 本地引擎只能从应用内置副本安装')
        if manifest.get('id') == 'javinizer-go':
            raise ValueError('javinizer-go 是应用内置引擎的保留 ID，不能安装为脚本插件')
        if manifest.get('id') == tmdb.ID:
            raise ValueError('TMDB 是应用内置来源，请在“设置 → 影视刮削”配置')
        if manifest.get('id') == bangumi.ID:
            raise ValueError('Bangumi 是应用内置来源，请在“设置 → Bangumi”配置')
        import re
        if not re.fullmatch(r'[a-z][a-z0-9-]{1,50}', manifest['id']):
            raise ValueError('无效插件 ID')
        if not set(manifest['capabilities']) <= CAPABILITIES or manifest.get('api_version') != 1:
            raise ValueError('不支持的插件接口')
        from .discovery_feed import feed_spec
        feed_spec(manifest)
        filters = manifest.get('search_filters', ['name'])
        if not isinstance(filters, list) or not filters or any(not isinstance(field, str) for field in filters) or not set(filters) <= {'name', 'tag'}:
            raise ValueError('search_filters 须为 name / tag 数组')
        if not manifest.get('domains') or any('/' in d or '*' in d or ':' in d for d in manifest['domains']):
            raise ValueError('须声明精确网络主机名')
        script = (folder / 'plugin.js').read_text(encoding='utf-8')
        if len(script) > 1_000_000:
            raise ValueError('脚本过大')
        target = self.root / manifest['id']
        target.mkdir()  # Never overwrite an existing installation.
        (target / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False), encoding='utf-8')
        (target / 'plugin.js').write_text(script, encoding='utf-8')
        self.configure(manifest['id'], {'enabled': False, 'base_url': manifest.get('base_url', ''), 'category': '', 'priority': 100, 'proxy': 'inherit', 'interval_hours': 24})
        return manifest

    def installed(self):
        result = []
        for path in sorted(self.root.glob('*/manifest.json')):
            manifest = json.loads(path.read_text(encoding='utf-8'))
            if manifest['id'] in {tmdb.ID, bangumi.ID}:
                continue
            manifest['config'] = self.library.setting('plugin:' + manifest['id'], {})
            if manifest['id'] == 'javsp-local':
                from .javsp_bridge import settings
                hosts=settings(self.library).get('image_domains',[])
                if isinstance(hosts,list):
                    import re
                    manifest['domains']=list(dict.fromkeys(manifest['domains']+[host for host in hosts if isinstance(host,str) and re.fullmatch(r'[a-zA-Z0-9](?:[a-zA-Z0-9.-]*[a-zA-Z0-9])?',host)]))
            result.append(manifest)
        from .javinizer import provider
        native = provider(self.library)
        if native:
            result = [p for p in result if p['id'] != native['id']]
            result.append(native)
        config = tmdb.settings(self.library)
        if config.get('token'):
            folder = self._builtin_plugin_folder(tmdb.ID, {tmdb.ID})
            manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
            manifest['config'] = {'enabled': bool(config.get('enabled')), 'base_url': manifest['base_url']}
            result.append(manifest)
        animation = bangumi.provider(self.library)
        if animation:
            result.append(animation)
        return sorted(result, key=lambda p: p['config'].get('priority', 100))

    def configure(self, plugin_id, config):
        previous = self.library.setting('plugin:' + plugin_id, {})
        previous.update(config)
        self.library.set_setting('plugin:' + plugin_id, previous)

    @staticmethod
    def _builtin_plugin_folder(plugin_id, allowed):
        if not isinstance(plugin_id, str) or plugin_id not in allowed:
            raise ValueError('不是此功能随应用提供的内置插件')
        root = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[2])).resolve()
        base = (root / 'plugins').resolve()
        folder = (base / plugin_id).resolve()
        if not base.is_relative_to(root) or not folder.is_relative_to(base):
            raise ValueError('内置插件不在应用发布目录中')
        if not (folder / 'manifest.json').is_file() or not (folder / 'plugin.js').is_file():
            raise ValueError('当前安装包缺少内置插件文件')
        return folder

    @staticmethod
    def builtin_actor_plugin(plugin_id):
        """Locate a shipped provider; callers must show its permissions first."""
        return Plugins._builtin_plugin_folder(plugin_id, {'tvmaze', 'wikimedia-actors', 'javbus-actors', 'javdb-actors', 'javrate-actors'})

    @staticmethod
    def builtin_search_plugin(plugin_id):
        """Only the TVmaze/IA copies shipped with the application can be updated."""
        return Plugins._builtin_plugin_folder(plugin_id, {'tvmaze', 'internet-archive'})

    @staticmethod
    def builtin_numbered_plugin(plugin_id):
        """Metadata-only numbered-film providers bundled with this application."""
        return Plugins._builtin_plugin_folder(plugin_id, {'javbus-films', 'javdb-films', 'javsp-local'})

    def update_builtin_numbered_plugin(self, plugin_id):
        """Explicit install/update; callers show domains and enable separately."""
        return self._update_builtin_plugin(plugin_id, self.builtin_numbered_plugin(plugin_id), 'search')

    def update_builtin_actor_plugin(self, plugin_id):
        """Explicitly install/update shipped code, preserving enabled/proxy config.

        This never runs automatically and never enables a newly installed plugin.
        The UI must display the shipped manifest's domains before invoking it.
        """
        return self._update_builtin_plugin(plugin_id, self.builtin_actor_plugin(plugin_id), 'actors')

    def update_builtin_search_plugin(self, plugin_id):
        """Explicit shipped-source update; keep configuration and never auto-enable."""
        return self._update_builtin_plugin(plugin_id, self.builtin_search_plugin(plugin_id), 'search')

    def _update_builtin_plugin(self, plugin_id, folder, capability):
        manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
        if manifest.get('id') != plugin_id or manifest.get('api_version') != 1 or capability not in manifest.get('capabilities', []):
            raise ValueError('内置插件清单与所选功能不匹配')
        if not set(manifest['capabilities']) <= CAPABILITIES:
            raise ValueError('内置插件包含不支持的接口')
        domains = manifest.get('domains')
        if not isinstance(domains, list) or not domains or any(not isinstance(domain, str) or not domain or any(char in domain for char in '/*:') for domain in domains):
            raise ValueError('内置插件须声明精确网络主机名')
        from .discovery_feed import feed_spec
        feed_spec(manifest)
        filters = manifest.get('search_filters', ['name'])
        if not isinstance(filters, list) or not filters or any(not isinstance(field, str) for field in filters) or not set(filters) <= {'name', 'tag'}:
            raise ValueError('search_filters 须为 name / tag 数组')
        script = (folder / 'plugin.js').read_bytes()
        if len(script) > 1_000_000:
            raise ValueError('内置插件脚本过大')
        target = self.root / plugin_id
        if target.resolve() != self.root.resolve() / plugin_id:
            raise ValueError('插件安装目录不能链接到其他目录')
        if not target.exists():
            return self.install(folder)
        # Two atomically replaced files, no deletion of user plugin configuration.
        import tempfile
        for name in ('plugin.js', 'manifest.json'):
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(dir=target, prefix=name+'.', suffix='.updating', delete=False) as stream:
                    temporary = Path(stream.name)
                    stream.write(script if name == 'plugin.js' else json.dumps(manifest, ensure_ascii=False).encode('utf-8'))
                temporary.replace(target / name)
            finally:
                if temporary is not None: temporary.unlink(missing_ok=True)
        return manifest

    def uninstall(self, plugin_id):
        if plugin_id == bangumi.ID:
            raise ValueError('Bangumi 随应用提供，可在“设置 → Bangumi”停用')
        if plugin_id == tmdb.ID:
            raise ValueError('TMDB 随应用提供，可在“设置 → 影视刮削”停用')
        if plugin_id == 'javinizer-go':
            from .javinizer import save_settings
            config = save_settings(self.library, {'enabled': False})
            self.library.set_setting('plugin:javinizer-go', {**config, 'configured': False})
            return
        found = next(p for p in self.installed() if p['id'] == plugin_id)
        shutil.rmtree(self.root / found['id'])
        self.library.set_setting('plugin:' + plugin_id, {})
        self.library.set_setting('plugin-access:' + plugin_id, {})

    def javascript(self, plugin_id, function, argument):
        folder = self._builtin_plugin_folder(tmdb.ID, {tmdb.ID}) if plugin_id == tmdb.ID else self.root / plugin_id
        script = (folder / 'plugin.js').read_text(encoding='utf-8')
        command = [sys.executable, '--plugin-worker'] if getattr(sys, 'frozen', False) else [sys.executable, '-m', 'lumen.js_worker']
        # File IPC also works in PyInstaller's Windows windowed mode, where stdio is absent.
        import tempfile
        with tempfile.TemporaryDirectory(prefix='plugin-', dir=self.library.directory) as directory:
            input_path, output_path = Path(directory) / 'input.json', Path(directory) / 'output.json'
            input_path.write_text(json.dumps({'script': script, 'function': function, 'argument': argument}), encoding='utf-8')
            if getattr(self,'cancelled',None):
                try:result=media_process([*command,str(input_path),str(output_path)],8,self.cancelled)
                except subprocess.CalledProcessError as error:result=subprocess.CompletedProcess(error.cmd,error.returncode,error.stdout,error.stderr)
                result.stderr=result.stderr.decode('utf-8','replace')
            else:
                result = subprocess.run([*command, str(input_path), str(output_path)], text=True, capture_output=True, timeout=8,
                                        creationflags=0x08000000 if sys.platform == 'win32' else 0)
            if result.returncode:
                raise RuntimeError(result.stderr[-2000:] or f'插件进程被终止（资源限制 / exit={result.returncode}）')
            if not output_path.is_file() or output_path.stat().st_size > 4_000_000:
                raise ValueError('插件未返回有效大小的响应')
            output = json.loads(output_path.read_text(encoding='utf-8'))
            if 'error' in output:
                raise RuntimeError(output['error'])
            return output['result']

    @staticmethod
    def _approved_url(plugin, url):
        parsed = urlparse(url)
        if parsed.scheme not in {'https', 'http'} or parsed.hostname not in plugin['domains'] or parsed.username or parsed.password:
            raise ValueError('插件请求不在声明的网络权限内：' + url[:200])
        if plugin.get('id') == tmdb.ID:
            from .plugin_access import origin
            if origin(url) not in {tmdb.API_ORIGIN, tmdb.IMAGE_ORIGIN}:
                raise ValueError('TMDB 请求必须使用官方 HTTPS 地址')
        if plugin.get('id') == bangumi.ID:
            from .plugin_access import origin
            if origin(url) not in {bangumi.API_ORIGIN, bangumi.IMAGE_ORIGIN}:
                raise ValueError('Bangumi 请求必须使用官方 HTTPS 地址')

    @staticmethod
    def _curl_binary():
        found = shutil.which('curl')
        if found:
            return found
        if sys.platform == 'win32':
            candidate = Path(r'C:\Windows\System32\curl.exe')
            if candidate.is_file():
                return str(candidate)
        return None

    def fetch(self, plugin, url, image=False):
        check_cancelled(getattr(self,'cancelled',None))
        from .plugin_access import session
        transport=session(self.library,plugin).get('transport','auto')
        proxy = plugin['config'].get('proxy', 'inherit')
        if proxy == 'inherit':
            proxy = self.library.setting('proxy', '')
        if proxy and urlparse(proxy).scheme not in {'http', 'https', 'socks5', 'socks5h'}:
            raise ValueError('代理协议须为 HTTP、HTTPS 或 SOCKS5')
        maximum = 10_000_000 if image else 4_000_000
        if transport=='browser' or transport=='auto' and plugin.get('id') in {'javbus-films','javdb-films','javbus-actors','javdb-actors'}:
            return self._fetch_browser(plugin,url,proxy,maximum)
        curl = self._curl_binary()
        if curl:
            return self._fetch_curl(plugin, url, proxy, maximum, curl)
        return self._fetch_httpx(plugin, url, proxy, maximum)

    def _request_headers(self,plugin,url,browser=False):
        from .plugin_access import origin, request_headers
        defaults={key:value for key,value in BROWSER_HEADERS.items() if not browser or key!='User-Agent'}
        if plugin.get('id') == tmdb.ID:
            token = tmdb.settings(self.library).get('token')
            if token and origin(url) == tmdb.API_ORIGIN:
                defaults.update(Authorization='Bearer ' + token, Accept='application/json')
            return defaults
        if plugin.get('id') == bangumi.ID:
            defaults['User-Agent'] = bangumi.USER_AGENT
            token = bangumi.settings(self.library).get('token')
            if token and origin(url) == bangumi.API_ORIGIN:
                defaults.update(Authorization='Bearer ' + token, Accept='application/json')
            return defaults
        headers=request_headers(self.library,plugin,url,defaults)
        # DMM image CDNs reject requests without a same-site Referer.
        if plugin.get('id')=='javinizer-go' and urlparse(url).hostname in {'pics.dmm.co.jp','awsimgsrc.dmm.com','awsimgsrc.dmm.co.jp','pics.r18.com'}:
            headers['Referer']='https://www.dmm.co.jp/'
        return headers

    def _fetch_browser(self,plugin,url,proxy,maximum):
        from .plugin_access import check_response
        current=url
        for redirects in range(4):
            check_cancelled(self.cancelled);self._approved_url(plugin,current)
            with tempfile.TemporaryDirectory(prefix='plugin-browser-',dir=self.library.directory) as temporary:
                folder=Path(temporary);source,result,body=folder/'request.json',folder/'result.json',folder/'body'
                source.write_text(json.dumps({'url':current,'proxy':proxy,'maximum':maximum,'headers':self._request_headers(plugin,current,True)}),encoding='utf-8')
                source.chmod(0o600)
                command=([sys.executable,'--browser-http-worker'] if getattr(sys,'frozen',False) else [sys.executable,'-m','lumen.browser_http_worker'])
                try:media_process([*command,str(source),str(result),str(body)],25,self.cancelled)
                except subprocess.TimeoutExpired:raise ValueError('浏览器兼容请求超时')
                except subprocess.CalledProcessError:raise ValueError('浏览器兼容请求进程异常退出，请更新完整安装包')
                if not result.is_file() or result.stat().st_size>16000:raise ValueError('兼容请求未返回有效响应')
                response=json.loads(result.read_text(encoding='utf-8'))
                if response.get('error'):raise ValueError(response['error'])
                status=response['status'];headers=response['headers']
                if status in {301,302,303,307,308}:
                    location=headers.get('location','')
                    if not location:raise ValueError('重定向缺少目标地址')
                    if redirects>=3:raise ValueError('重定向次数过多（最多 3 次）')
                    current=urljoin(current,location);continue
                if not body.is_file() or body.stat().st_size>maximum:raise ValueError('响应大小超限')
                data=body.read_bytes();check_response(status,headers,data,current)
                return data,headers.get('content-type','')
        raise ValueError('重定向次数过多（最多 3 次）')

    def _fetch_httpx(self, plugin, url, proxy, maximum):
        from .plugin_access import check_response
        if getattr(self,'cancelled',None):return self._fetch_httpx_cancellable(plugin,url,proxy,maximum)
        current = url
        with httpx.Client(proxy=proxy or None, trust_env=False, timeout=20, follow_redirects=False) as client:
            for redirects in range(4):
                self._approved_url(plugin, current)
                with client.stream('GET', current, headers=self._request_headers(plugin,current)) as response:
                    if response.status_code in {301, 302, 303, 307, 308}:
                        location = response.headers.get('location', '')
                        if not location:
                            raise ValueError('重定向缺少目标地址')
                        if redirects >= 3:
                            raise ValueError('重定向次数过多（最多 3 次）')
                        current = urljoin(current, location)
                        continue
                    data = bytearray()
                    deadline = time.monotonic() + 30
                    for block in response.iter_bytes():
                        data.extend(block)
                        if len(data) > maximum or time.monotonic() > deadline:
                            raise ValueError('响应大小或时间超限')
                    check_response(response.status_code,response.headers,bytes(data),current)
                    return bytes(data), response.headers.get('content-type', '')
        raise ValueError('重定向次数过多（最多 3 次）')

    def fetch_bangumi(self, plugin, url, body):
        from .plugin_access import origin
        if plugin.get('id') != bangumi.ID or origin(url) != bangumi.API_ORIGIN:
            raise ValueError('Bangumi API 请求地址无效')
        data, _ = self._fetch_httpx_cancellable(plugin, url, self.library.setting('proxy', ''), 4_000_000,
                                                json_body=body, follow_redirects=False)
        return data

    def _fetch_httpx_cancellable(self,plugin,url,proxy,maximum,*,json_body=None,follow_redirects=True):
        import asyncio
        from .plugin_access import check_response
        async def fetch():
            current=url
            async with httpx.AsyncClient(proxy=proxy or None,trust_env=False,timeout=20,follow_redirects=False) as client:
                for redirects in range(4):
                    self._approved_url(plugin,current)
                    options = {'json': json_body} if json_body is not None else {}
                    method = 'POST' if json_body is not None else 'GET'
                    async with client.stream(method,current,headers=self._request_headers(plugin,current),**options) as response:
                        if response.status_code in {301,302,303,307,308}:
                            if not follow_redirects:
                                raise ValueError('Bangumi API 返回了未预期的跳转')
                            location=response.headers.get('location','')
                            if not location:raise ValueError('重定向缺少目标地址')
                            if redirects>=3:raise ValueError('重定向次数过多（最多 3 次）')
                            current=urljoin(current,location);continue
                        data=bytearray();deadline=time.monotonic()+30
                        async for block in response.aiter_bytes():
                            data.extend(block)
                            if len(data)>maximum or time.monotonic()>deadline:raise ValueError('响应大小或时间超限')
                        check_response(response.status_code,response.headers,bytes(data),current)
                        return bytes(data),response.headers.get('content-type','')
        async def controlled():
            task=asyncio.create_task(fetch())
            cancelled=getattr(self.cancelled,'process_cancelled',self.cancelled)
            try:
                while not task.done():
                    check_cancelled(cancelled)
                    await asyncio.wait({task},timeout=.1)
                check_cancelled(cancelled)
                return await task
            finally:
                if not task.done():task.cancel()
                await asyncio.gather(task,return_exceptions=True)
        return asyncio.run(controlled())

    def _fetch_curl(self, plugin, url, proxy, maximum, curl):
        """Use the system curl when available: some sites reject Python's TLS fingerprint."""
        from .plugin_access import check_response
        current = url
        for redirects in range(4):
            self._approved_url(plugin, current)
            with tempfile.TemporaryDirectory(prefix='plugin-http-', dir=self.library.directory) as directory:
                body_path, header_path = Path(directory) / 'body', Path(directory) / 'headers'
                request_headers=Path(directory)/'request-headers'
                request_headers.write_text(''.join(key+': '+value+'\n' for key,value in self._request_headers(plugin,current).items()),encoding='utf-8')
                request_headers.chmod(0o600)
                command = [curl, '-q', '-sS', '--proto', '=http,https', '--connect-timeout', '10', '--max-time', '20',
                           '--max-filesize', str(maximum), '--compressed',
                           '-D', str(header_path), '-o', str(body_path),
                           '-w', '%{http_code}\n%{content_type}\n%{redirect_url}',
                           '-H', '@'+str(request_headers)]
                command += ['--proxy', proxy] if proxy else ['--noproxy', '*']
                command.append(current)
                try:
                    if getattr(self,'cancelled',None):
                        try:result=media_process(command,25,self.cancelled)
                        except subprocess.CalledProcessError as error:result=subprocess.CompletedProcess(error.cmd,error.returncode,error.stdout,error.stderr)
                        result.stdout=result.stdout.decode('utf-8','replace');result.stderr=result.stderr.decode('utf-8','replace')
                    else:
                        result = subprocess.run(command, capture_output=True, text=True, timeout=25, stdin=subprocess.DEVNULL,
                                                creationflags=0x08000000 if sys.platform == 'win32' else 0)
                except subprocess.TimeoutExpired:
                    raise ValueError('插件请求超时')
                if result.returncode:
                    detail = (result.stderr or result.stdout or '').strip().splitlines()
                    if result.returncode == 63:
                        raise ValueError('响应大小超限')
                    raise ValueError('插件请求失败（curl exit=%d）：%s' % (result.returncode, detail[-1][:300] if detail else '无输出'))
                info = result.stdout.strip().splitlines()
                status = int(info[0]) if info and info[0].strip().isdigit() else 0
                content_type = info[1].strip() if len(info) > 1 else ''
                if status in {301, 302, 303, 307, 308}:
                    location = ''
                    for line in header_path.read_bytes().decode('latin-1', 'replace').splitlines():
                        if line.lower().startswith('location:'):
                            location = line.split(':', 1)[1].strip()
                    if not location:
                        raise ValueError('重定向缺少目标地址')
                    if redirects >= 3:
                        raise ValueError('重定向次数过多（最多 3 次）')
                    current = urljoin(current, location)
                    continue
                data = body_path.read_bytes() if body_path.is_file() else b''
                if len(data) > maximum:
                    raise ValueError('响应大小超限')
                headers={}
                if header_path.is_file():
                    for line in header_path.read_bytes().decode('latin-1','replace').splitlines():
                        if line.startswith('HTTP/'):headers={}
                        elif ':' in line:
                            key,value=line.split(':',1);headers[key.lower()]=value.strip()
                check_response(status,headers,data,current)
                return data, content_type
        raise ValueError('重定向次数过多（最多 3 次）')

    def run(self, plugin_id, operation, *, cancelled=None, progress=None, match_task_id=None, **parameters):
        self.cancelled=cancelled if cancelled is not None else getattr(self.library,'cancelled',None)
        plugin = next(p for p in self.installed() if p['id'] == plugin_id)
        if not plugin['config'].get('enabled'):
            raise ValueError('插件未启用')
        if operation not in plugin['capabilities']:
            raise ValueError('插件不支持该功能')
        if plugin_id == 'javsp-local':
            from .javsp_bridge import run
            return run(self.library,operation,parameters,self.cancelled)
        import uuid
        task_id = uuid.uuid4().hex
        payload = {'plugin': plugin_id, 'operation': operation, 'parameters': parameters}
        if match_task_id:payload['match_task_id']=match_task_id
        self.library.task(task_id, 'scrape', 'running', payload)
        try:
            check_cancelled(cancelled)
            if plugin_id == bangumi.ID:
                result = bangumi.run(self, plugin, operation, parameters)
                for item in result:
                    validate_metadata(item)
                self.library.task(task_id, 'scrape', 'done', payload, {'count': len(result)})
                return result
            if plugin_id == 'javinizer-go' and plugin.get('engine') == plugin_id:
                if parameters.get('tag'):
                    raise ValueError('番号引擎不支持站点标签搜索')
                from .javinizer import lookup
                result = lookup(self.library, parameters.get('query', ''), cancelled, progress,
                                refresh=bool(parameters.get('refresh')))
                for item in result:
                    validate_metadata(item)
                self.library.task(task_id, 'scrape', 'done', payload, {'count': len(result)})
                return result
            request = self.javascript(plugin_id, 'buildRequest', {'operation': operation, 'config': plugin['config'], **parameters})
            pending = [request]
            visited = set()
            result = []
            deadline = time.monotonic() + 180
            while pending:
                check_cancelled(cancelled)
                request = pending.pop(0)
                url = request['url']
                if url in visited:
                    continue
                if len(visited) >= 20 or time.monotonic() > deadline:
                    raise ValueError('插件请求预算超限（20 次 / 180 秒）')
                visited.add(url)
                data, content_type = self.fetch(plugin, url)
                check_cancelled(cancelled)
                parsed = self.javascript(plugin_id, 'parseResponse', {'operation': operation, 'url': url, 'body': data.decode('utf-8-sig'), 'content_type': content_type,
                                                                     'config': plugin['config'], 'context': request.get('context')})
                if isinstance(parsed, dict):
                    followups = parsed.get('followups', [])
                    if not isinstance(followups, list) or len(followups) > 19 or any(not isinstance(r,dict) or not isinstance(r.get('url'),str) for r in followups):
                        raise ValueError('无效后续请求')
                    pending.extend(followups)
                    parsed = parsed.get('records', [])
                if not isinstance(parsed, list) or len(parsed) + len(result) > 1000:
                    raise ValueError('插件必须返回至多 1000 条元数据记录')
                result.extend(parsed)
            for item in result:
                check_cancelled(cancelled)
                if operation == 'actors':
                    validate_actor(item)
                    continue
                if not isinstance(item, dict) or not isinstance(item.get('title'), str) or not item['title'].strip() or not item.get('id'):
                    raise ValueError('元数据缺少 title / id')
                if item.get('kind', 'movie') not in {'movie', 'series', 'vr'}:
                    raise ValueError('刮削只用于电影和电视剧')
                if urlparse(item.get('url', '')).scheme not in {'http', 'https'}:
                    raise ValueError('来源必须包含完整 HTTP(S) URL')
                validate_metadata(item)
            self.library.task(task_id, 'scrape', 'done', payload, {'count': len(result)})
            return result
        except Exception as exc:
            self.library.task(task_id, 'scrape', 'cancelled' if isinstance(exc, ImportCancelled) else 'failed', payload, error=str(exc))
            raise

    def merge_actor(self, plugin_id, metadata, actor_name, *, replace=False, exact_name=False, work_ids=None, cancelled=None):
        self.cancelled=cancelled if cancelled is not None else getattr(self.library,'cancelled',None)
        """Cache a confirmed portrait once, then update matching local cast entries.

        Run this on a worker: downloading/decoding happens before any write
        transaction so a slow provider cannot hold SQLite's writer lock.
        """
        validate_actor(metadata)
        if not isinstance(actor_name, str) or not actor_name.strip() or type(replace) is not bool:
            raise ValueError('须指定本地演员姓名及是否覆盖')
        plugin = next(p for p in self.installed() if p['id'] == plugin_id)
        if not plugin['config'].get('enabled') or 'actors' not in plugin['capabilities']:
            raise ValueError('演员资料插件未启用或不支持此功能')
        if not metadata.get('photo'):
            raise ValueError('所选演员没有头像')
        wanted = actor_name.strip().casefold()
        def matches(actor):
            names=[actor.get('name', '')] if exact_name else [actor.get('name', ''), *actor.get('aliases', [])]
            return wanted in {str(name).strip().casefold() for name in names}
        eligible = []
        skipped = 0
        # Stream cast metadata: a large library need not hold every NFO in RAM.
        rows=self.library.db.execute('SELECT id,metadata,locked FROM works') if work_ids is None else (
            self.library.db.execute('SELECT id,metadata,locked FROM works WHERE id=?',(identifier,)).fetchone()
            for identifier in dict.fromkeys(work_ids))
        for row in rows:
            check_cancelled(cancelled)
            if row is None:continue
            details = json.loads(row['metadata'])
            if not any(matches(actor) for actor in details.get('actors', [])):
                continue
            if 'actors' in json.loads(row['locked']):
                skipped += 1
                continue
            targets = [actor for actor in details.get('actors', []) if matches(actor)]
            if not replace and all(actor.get('photo_cache') and Path(actor['photo_cache']).is_file() for actor in targets):
                skipped += 1
                continue
            eligible.append(row['id'])
        if not eligible:
            return {'updated': 0, 'skipped': skipped, 'name': actor_name}
        check_cancelled(cancelled)
        data, content_type = self.fetch(plugin, metadata['photo'], image=True)
        check_cancelled(cancelled)
        if not content_type.lower().startswith('image/'):
            raise ValueError('演员头像响应类型错误')
        from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QSaveFile
        from PySide6.QtGui import QImageReader
        buffer = QBuffer(); buffer.setData(QByteArray(data)); buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        reader = QImageReader(buffer); reader.setAutoTransform(True); size = reader.size()
        if not size.isValid() or size.width() * size.height() > 40_000_000:
            raise ValueError('演员头像尺寸无效或过大')
        # Portrait tiles never need an original 40 MP image in memory/cache.
        if max(size.width(), size.height()) > 1200:
            from PySide6.QtCore import QSize, Qt
            reader.setScaledSize(size.scaled(QSize(1200, 1200), Qt.AspectRatioMode.KeepAspectRatio))
        picture = reader.read()
        if picture.isNull():
            raise ValueError('演员头像无法解码')
        revision = hashlib.sha256(data).hexdigest()
        path = self.library.directory / 'cache' / ('actor-' + revision + '.jpg')
        output = QSaveFile(str(path))
        if not output.open(QIODevice.OpenModeFlag.WriteOnly) or not picture.save(output, 'JPG') or not output.commit():
            raise ValueError('演员头像缓存未能保存')
        updated = 0
        check_cancelled(cancelled)
        with self.library.db:
            for work_id in eligible:
                check_cancelled(cancelled)
                # Read again after the network request, preserving concurrent edits.
                row = self.library.db.execute('SELECT metadata,locked FROM works WHERE id=?', (work_id,)).fetchone()
                if not row or 'actors' in json.loads(row['locked']):
                    skipped += 1
                    continue
                details = json.loads(row['metadata']); changed = False
                for actor in details.get('actors', []):
                    if not matches(actor) or not replace and actor.get('photo_cache') and Path(actor['photo_cache']).is_file():
                        continue
                    actor.update(photo=metadata['photo'], photo_cache=str(path), photo_revision=revision, photo_source=plugin_id,
                                 photo_source_id=str(metadata['id']), photo_source_url=metadata['url'])
                    actor.pop('photo_local',None)
                    import html
                    import re
                    for field in ('photo_page', 'photo_license', 'photo_attribution'):
                        actor.pop(field, None)
                        value = metadata.get(field)
                        if isinstance(value, str):
                            actor[field] = html.unescape(re.sub(r'<[^>]*>', '', value))[:4000]
                    changed = True
                if changed:
                    self.library.db.execute('UPDATE works SET metadata=? WHERE id=?', (json.dumps(details, ensure_ascii=False), work_id))
                    updated += 1
        return {'updated': updated, 'skipped': skipped, 'name': actor_name}

    def merge(self, plugin_id, metadata, work_id=None, *, replace_nfo=False, cancelled=None):
        check_cancelled(cancelled)
        if plugin_id == 'javinizer-go':
            with self.library.db:
                identifier = self._merge(plugin_id, metadata, work_id, replace_nfo=replace_nfo, cache_images=None)
            from .javinizer import cache_images
            cache_images(self.library, metadata, identifier, replace_nfo, cancelled)
            return identifier
        with self.library.db:
            return self._merge(plugin_id,metadata,work_id,replace_nfo=replace_nfo)

    def _merge(self, plugin_id, metadata, work_id=None, *, replace_nfo=False, cache_images=True):
        if work_id and self.library.work(work_id)['kind'] in {'other', 'fans'}:
            raise ValueError('其他视频和 Fans 分区不执行影视刮削')
        metadata = {key:value for key,value in metadata.items() if key not in {'poster_cache','cover_cache','stills_cache','nfo_stills','episode_stills','episode_details','nfo_fields','nfo_poster','nfo_backdrop','nfo_thumbnails','download_plugin'}}
        validate_metadata(metadata)
        plugin = next(p for p in self.installed() if p['id'] == plugin_id)
        existing = self.library.db.execute('SELECT work_id FROM sources WHERE plugin=? AND source_id=?', (plugin_id, str(metadata['id']))).fetchone()
        if existing and self.library.work(existing[0])['kind'] in {'other', 'fans'}:
            raise ValueError('该来源关联其他视频或 Fans 作品，不执行影视刮削')
        target_id = work_id or (existing[0] if existing else None)
        if target_id:
            target_kind = self.library.work(target_id)['kind']
            aligned = match_media_kind(self.library, plugin_id, metadata, target_id, target_kind)
            if aligned is None:
                raise ValueError('候选媒体类型不匹配。请在单片刮削中确认是否保留本地分类')
            metadata = aligned
        kind = metadata.get('kind', 'movie')
        external = {str(k).lower():str(v) for k,v in metadata.get('external_ids',{}).items() if v is not None and str(v)}
        if target_id and external_ids_conflict(
                self.library.db.execute('SELECT namespace,value FROM external_ids WHERE work_id=?',(target_id,)), external):
            raise ValueError('影片的外部标识存在冲突，未自动合并；请在单片刮削中选择保留原编号或采用所选编号')
        if existing and work_id and existing[0] != work_id:
            source = self.library.work(existing[0])
            if source['files']:
                raise ValueError('该来源已经关联另一部本地媒体，请人工核对，未自动合并')
            self.library.merge_works(existing[0], work_id, commit=False, allow_movie_vr=True)
        key = identity(metadata['title'], metadata.get('year'), kind)
        matching = self.library.db.execute('SELECT work_id FROM name_keys WHERE key=?', (key,)).fetchone()
        if not matching:
            matching = self.library.db.execute('SELECT id FROM works WHERE identity=?', (key,)).fetchone()
        linked = set()
        for namespace,value in external.items():
            row = self.library.db.execute('SELECT work_id FROM external_ids WHERE kind=? AND namespace=? AND value=?',(kind,namespace,value)).fetchone()
            if row:
                linked.add(row[0])
        if len(linked)>1:
            raise ValueError('外部标识指向多个实体，请人工核对')
        linked_id = next(iter(linked),None)
        work_id = work_id or (existing[0] if existing else linked_id or (matching[0] if matching else None))
        if linked_id and linked_id != work_id:
            if self.library.work(linked_id)['files']:
                raise ValueError('外部标识已关联另一部本地媒体，请人工核对')
            self.library.merge_works(linked_id,work_id,commit=False)
        if work_id:
            stored_external = list(self.library.db.execute('SELECT namespace,value FROM external_ids WHERE work_id=?',(work_id,)))
            if external_ids_conflict(stored_external, external):
                raise ValueError('影片的外部标识存在冲突，未自动合并；请在单片刮削中选择保留原编号或采用所选编号')
        if matching and work_id and matching[0] != work_id:
            other = self.library.work(matching[0])
            if not other['files']:
                self.library.merge_works(matching[0], work_id, commit=False)
            else:
                raise ValueError('同标题与年份已存在另一部本地作品，请先人工合并核对')
        if work_id and self.library.work(work_id)['kind'] == 'other':
            raise ValueError('其他分区不执行联网刮削')
        with self.library.db:
            if not work_id:
                cursor = self.library.db.execute('INSERT INTO works(identity,kind,title,year,added,discovered) VALUES (?,?,?,?,?,?)',
                                                (key, kind, metadata['title'], metadata.get('year'), now(), now()))
                work_id = cursor.lastrowid
            item = self.library.work(work_id)
            if item['kind'] != kind:
                raise ValueError('候选媒体类型不匹配')
            protected = set(item['locked']) | (set() if replace_nfo else set(item['metadata'].get('nfo_fields', [])))
            merged = {**item['metadata'], **{k: v for k, v in metadata.items() if k not in protected and v not in (None, [], '')}}
            merged['external_ids'] = {**item['metadata'].get('external_ids',{}), **metadata.get('external_ids',{})}
            if 'aliases' not in protected:
                merged['aliases'] = list(dict.fromkeys(item['metadata'].get('aliases',[]) + metadata.get('aliases',[]) + ([item['title']] if item['title'] != metadata['title'] else [])))
            else:
                merged.setdefault('aliases', [])
            if metadata.get('download_url'):
                merged['download_plugin'] = plugin_id
            merged['discovery_categories'] = list(dict.fromkeys(item['metadata'].get('discovery_categories', []) + metadata.get('discovery_categories', [])))
            self.library.db.execute('UPDATE works SET identity=?,metadata=?,title=?,year=? WHERE id=?',
                                    (key, json.dumps(merged, ensure_ascii=False), item['title'] if 'title' in protected else metadata['title'],
                                     item['year'] if 'year' in protected else metadata.get('year', item['year']), work_id))
            if cache_images is False and 'poster' not in protected and metadata.get('poster') and metadata['poster'] != item['metadata'].get('poster'):
                self.library.db.execute('UPDATE works SET thumbnail=NULL WHERE id=?', (work_id,))
            self.library.db.execute('INSERT OR IGNORE INTO name_keys VALUES (?,?)',(key,work_id))
            for alias in merged['aliases']:
                self.library.db.execute('INSERT OR IGNORE INTO name_keys VALUES (?,?)',(identity(alias,metadata.get('year'),kind),work_id))
            for namespace,value in external.items():
                self.library.db.execute('INSERT OR IGNORE INTO external_ids VALUES (?,?,?,?)',(kind,namespace,value,work_id))
            self.library.db.execute('INSERT INTO sources VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(plugin,source_id) DO UPDATE SET url=excluded.url,updated=excluded.updated,site_added=excluded.site_added,rating=excluded.rating',
                                    (work_id, plugin_id, plugin['name'], str(metadata['id']), metadata['url'], now(), metadata.get('site_added'), metadata.get('rating')))
        if not cache_images:
            return work_id
        # Images use exactly the same network policy and proxy as metadata.
        custom=self.library.setting(f'artwork_{work_id}',{}).get('poster')
        keep_poster=('poster' in protected or bool(item['metadata'].get('nfo_poster') and not replace_nfo)
                     or bool(custom and Path(custom).is_file()))
        for image_url, actor in [(metadata.get('poster'), None), *[(a.get('photo'), a) for a in merged.get('actors', [])]]:
            if not image_url or actor is None and keep_poster:
                continue
            try:
                data, content_type = self.fetch(plugin, image_url, image=True)
                if not content_type.startswith('image/'):
                    raise ValueError('图片响应类型错误')
                from PySide6.QtGui import QImage
                picture = QImage.fromData(data)
                if picture.isNull() or picture.width() * picture.height() > 40_000_000:
                    raise ValueError('图片无效或过大')
                filename = 'actor-' + hashlib.sha256(data).hexdigest() if actor is not None else hashlib.sha256(image_url.encode()).hexdigest()
                path = self.library.directory / 'cache' / (filename + '.jpg')
                picture.save(str(path), 'JPG')
                with self.library.db:
                    if actor is None and 'poster' not in item['locked']:
                        if replace_nfo: merged.pop('nfo_poster', None)
                        self.library.db.execute('UPDATE works SET thumbnail=? WHERE id=?', (str(path), work_id))
                    elif actor is not None:
                        actor['photo_cache'] = str(path)
                        actor['photo_revision'] = hashlib.sha256(data).hexdigest()
                        self.library.db.execute('UPDATE works SET metadata=? WHERE id=?', (json.dumps(merged, ensure_ascii=False), work_id))
            except ImportCancelled:raise
            except Exception as exc:
                import uuid
                self.library.task(uuid.uuid4().hex, 'image', 'failed', {'url': image_url, 'plugin': plugin_id}, error=str(exc))
        if 'stills' not in item['locked']:
            cached={entry['url']:entry for entry in item['metadata'].get('stills_cache',[]) if isinstance(entry,dict) and entry.get('url') and entry.get('path')}
            for image_url in dict.fromkeys(metadata.get('stills',[])):
                if image_url in cached and Path(cached[image_url]['path']).is_file():
                    continue
                try:
                    data, content_type = self.fetch(plugin,image_url,image=True)
                    if not content_type.startswith('image/'):
                        raise ValueError('剧照响应类型错误')
                    from PySide6.QtCore import QByteArray, QBuffer, QIODevice
                    from PySide6.QtGui import QImageReader
                    buffer=QBuffer();buffer.setData(QByteArray(data));buffer.open(QIODevice.OpenModeFlag.ReadOnly)
                    reader=QImageReader(buffer);size=reader.size()
                    if size.width()<=0 or size.height()<=0 or size.width()*size.height()>40_000_000:
                        raise ValueError('剧照无效或像素过大')
                    if size.width()>1920:
                        from PySide6.QtCore import QSize
                        reader.setScaledSize(QSize(1920,max(1,size.height()*1920//size.width())))
                    picture=reader.read()
                    path=self.library.directory/'cache'/('still-'+hashlib.sha256(image_url.encode()).hexdigest()+'.jpg')
                    if picture.isNull() or not picture.save(str(path),'JPG'):
                        raise ValueError('剧照解码或保存失败')
                    cached[image_url]={'url':image_url,'path':str(path)}
                except ImportCancelled:raise
                except Exception as exc:
                    import uuid
                    self.library.task(uuid.uuid4().hex,'image','failed',{'url':image_url,'plugin':plugin_id,'role':'still'},error=str(exc))
            merged['stills_cache']=[cached[url] for url in dict.fromkeys(merged.get('stills',[])) if url in cached]
        with self.library.db:
            self.library.db.execute('UPDATE works SET metadata=? WHERE id=?',(json.dumps(merged,ensure_ascii=False),work_id))
        if not keep_poster:
            try:
                from .artwork import scraped_poster_path
                current=self.library.work(work_id)
                poster=scraped_poster_path(self.library,current,current['thumbnail'])
                if poster and poster!=current['thumbnail']:
                    with self.library.db:
                        self.library.db.execute('UPDATE works SET thumbnail=? WHERE id=?',(poster,work_id))
            except ImportCancelled:raise
            except Exception as exc:
                import uuid
                self.library.task(uuid.uuid4().hex,'image','failed',{'plugin':plugin_id,'role':'poster-from-still'},error=str(exc))
        return work_id

    def refresh(self, plugin_id, category=None, *, discovery_only=False):
        parameters = {'category': category} if category is not None else {}
        self.configure(plugin_id, {'last_attempt': time.time()})
        configuration = self.library.setting('plugin:' + plugin_id, {})
        categories = [category] if category is not None else [c.strip() for c in configuration.get('category', '').split(',') if c.strip()] or [None]
        result = []
        for category in categories:
            records = self.run(plugin_id, 'discover', **({'category': category} if category is not None else {}))
            for record in records:
                record['discovery_categories'] = [plugin_id + ':' + (category or 'default')]
            result.extend(records)
        if discovery_only:
            from .discovery_search import _merge_discovered
            matches = []
            for item in result:
                check_cancelled(getattr(self.library,'cancelled',None))
                matches.extend(_merge_discovered(self,plugin_id,item)[0])
            ids = list(dict.fromkeys(matches))
        else:
            ids = list(dict.fromkeys(self.merge(plugin_id, item) for item in result))
        self.configure(plugin_id, {'last_refresh': time.time()})
        return ids
