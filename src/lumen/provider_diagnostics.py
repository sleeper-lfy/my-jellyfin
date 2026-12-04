import json

import httpx

from . import bangumi, tmdb
from .plugin_access import check_response


def check_connection(provider, token, proxy):
    module, url = {
        bangumi.ID: (bangumi, bangumi.API + '/v0/me'),
        tmdb.ID: (tmdb, 'https://api.themoviedb.org/3/authentication'),
    }[provider]
    token = module.validate_token(token, required=True)
    try:
        with httpx.Client(proxy=proxy or None, trust_env=False, timeout=10, follow_redirects=False) as client:
            with client.stream('GET', url, headers={'Authorization': 'Bearer ' + token,
                               'User-Agent': bangumi.USER_AGENT, 'Accept': 'application/json'}) as response:
                check_response(response.status_code, response.headers, b'', url)
                if response.status_code != 200:
                    raise ValueError('来源返回了未预期的响应。')
                body = bytearray()
                for chunk in response.iter_bytes():
                    if len(body) + len(chunk) > 65536:
                        raise ValueError('来源返回的验证数据过大。')
                    body.extend(chunk)
                result = json.loads(body)
    except httpx.RequestError:
        raise ValueError('无法连接到来源，请检查网络和刮削代理。') from None
    except (json.JSONDecodeError, UnicodeError):
        raise ValueError('来源未返回有效的验证结果。') from None
    if not isinstance(result, dict) or not (type(result.get('id')) is int if provider == bangumi.ID else result.get('success') is True):
        raise ValueError('来源未确认此令牌有效。')
    return '连接成功，令牌有效。条目是否可搜到仍取决于来源收录范围和账号权限。'
