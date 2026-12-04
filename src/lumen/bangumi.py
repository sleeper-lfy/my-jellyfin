"""Bangumi's official subject API for explicitly enabled series libraries."""
import json
import re
from urllib.parse import urlsplit

ID = 'bangumi'
API = 'https://api.bgm.tv'
API_ORIGIN = API + ':443'
IMAGE_ORIGIN = 'https://lain.bgm.tv:443'
USER_AGENT = 'sleeper-lfy/Lumen (+https://github.com/sleeper-lfy/my-jellyfin)'
SUBJECT_HOSTS = {'bgm.tv', 'bangumi.tv', 'chii.in'}


def settings(library):
    return library.setting(ID, {})


def validate_token(token, required=False):
    token = token.strip()
    if token and (len(token) > 4096 or not re.fullmatch(r'[A-Za-z0-9._~-]+', token)):
        raise ValueError('请输入 Bangumi 个人访问令牌，格式为一行且不含 Bearer 前缀。')
    if required and not token:
        raise ValueError('启用 Bangumi 前，请填写个人访问令牌。')
    return token


def save_settings(library, token, enabled):
    token = validate_token(token, enabled)
    library.set_setting(ID, {'token': token, 'enabled': bool(enabled)})


def provider(library):
    if not settings(library).get('enabled'):
        return None
    return {'id': ID, 'name': 'Bangumi · 动画', 'version': '1.0.0',
            'domains': ['api.bgm.tv', 'lain.bgm.tv'], 'capabilities': ['search', 'detail'],
            'media_kinds': ['series'], 'input_hint': '输入中文名、日文原名或 Bangumi 条目链接',
            'config': {'enabled': True, 'base_url': API}}


def subject_id(url):
    from .plugin_access import origin

    allowed = {f'{scheme}://{host}:{port}' for host in SUBJECT_HOSTS
               for scheme, port in [('https', 443), ('http', 80)]}
    if origin(url) not in allowed:
        raise ValueError('请输入 Bangumi 的 /subject/数字 条目链接。')
    match = re.fullmatch(r'/subject/([1-9][0-9]{0,9})/?', urlsplit(url).path)
    if not match:
        raise ValueError('请输入 Bangumi 的 /subject/数字 条目链接。')
    return int(match[1])


def record(row):
    from .plugin_access import origin

    if not isinstance(row, dict) or row.get('type') != 2 or type(row.get('id')) is not int or row['id'] <= 0:
        return None
    original = (row.get('name') or '').strip()
    chinese = (row.get('name_cn') or '').strip()
    title = chinese or original
    if not title:
        return None
    released = row.get('date')
    year = int(released[:4]) if isinstance(released, str) and re.fullmatch(r'[0-9]{4}(?:-[0-9]{2}-[0-9]{2})?', released) else None
    rating = (row.get('rating') or {}).get('score')
    tags = [tag['name'] for tag in row.get('tags', []) if isinstance(tag, dict) and isinstance(tag.get('name'), str)]
    images = row.get('images') or {}
    poster = next((images[key] for key in ('large', 'common', 'medium')
                   if images.get(key) and origin(images[key]) == IMAGE_ORIGIN), None)
    identifier = str(row['id'])
    episode_count = row.get('total_episodes') or row.get('eps')
    return {'id': identifier, 'title': title, 'kind': 'series',
            'aliases': [original] if original and original != title else [],
            'year': year if year and 1800 <= year <= 2200 else None, 'released': released,
            'url': 'https://bgm.tv/subject/' + identifier, 'external_ids': {ID: identifier},
            'overview': row.get('summary') or '', 'poster': poster, 'tags': tags[:40],
            'episode_count': episode_count if type(episode_count) is int and episode_count > 0 else None,
            'rating': rating if type(rating) in {int, float} and 0 < rating <= 10 else None}


def run(manager, plugin, operation, parameters):
    explicit_id = None
    if operation == 'detail':
        explicit_id = subject_id(parameters.get('url', ''))
        url = f'{API}/v0/subjects/{explicit_id}'
        body = None
    else:
        keyword = parameters.get('query', '').strip()
        if not keyword or len(keyword) > 200:
            raise ValueError('请输入不超过 200 字的 Bangumi 片名。')
        url = API + '/v0/search/subjects?limit=15'
        body = {'keyword': keyword, 'sort': 'match', 'filter': {'type': [2]}}
    data = json.loads(manager.fetch_bangumi(plugin, url, body))
    if explicit_id is not None:
        match = record(data)
        if match is None or match['id'] != str(explicit_id):
            raise ValueError('Bangumi 条目与所请求的动画编号不一致。')
        return [match]
    rows = data.get('data') if isinstance(data, dict) else None
    if not isinstance(rows, list):
        raise ValueError('Bangumi 未返回有效的搜索结果。')
    return [mapped for row in rows[:15] if (mapped := record(row)) is not None]
