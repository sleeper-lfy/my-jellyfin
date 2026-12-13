"""Opt-in paged discovery for v1 plugins. One explicit request per page."""
from .core import check_cancelled


def feed_spec(manifest):
    spec = manifest.get('discovery')
    if spec is None:
        return {}
    if not isinstance(spec, dict) or 'discover' not in manifest['capabilities']:
        raise ValueError('discovery 需要 discover 能力')
    size = spec.get('page_size')
    if type(size) is not int or not 1 <= size <= 100:
        raise ValueError('page_size 须为 1–100')
    for key in ('feeds', 'categories'):
        entries = spec.get(key, {})
        if (not isinstance(entries, dict) or len(entries) > 200 or
                any(not isinstance(v, str) or not v.strip() or len(v)>100 or
                    not k.strip() or len(k)>100 for k,v in entries.items())):
            raise ValueError(key+' 须为标识到显示名的映射')
    if not spec.get('feeds'):
        raise ValueError('至少声明一个栏目')
    fields = spec.get('filters', [])
    if not isinstance(fields,list) or any(f not in ('query','tag','actor') for f in fields):
        raise ValueError('无效的栏目筛选条件')
    return spec


def browse_feed(library, progress, *, source, feed, category='', page=1, abort=None, **terms):
    from .plugins import Plugins
    from .discovery_search import _merge_discovered
    manager = Plugins(library)
    plugin = next((p for p in manager.installed() if p['id']==source and p['config'].get('enabled')), None)
    if not plugin:
        raise ValueError('请先启用来源')
    spec = feed_spec(plugin)
    if feed not in spec.get('feeds', {}) or category and category not in spec.get('categories', {}):
        raise ValueError('来源不支持所选栏目或分类')
    if type(page) is not int or not 1 <= page <= 10000:
        raise ValueError('无效页码')
    params = dict(feed=feed, page=page, page_size=spec['page_size'])
    if category:
        params['category'] = category
    for key,value in terms.items():
        if not isinstance(value,str) or len(value)>200:
            raise ValueError('筛选条件最多 200 字符')
        if value.strip():
            if key not in spec.get('filters', []):
                raise ValueError('此栏目不支持筛选条件 '+key)
            params[key] = value.strip()
    interrupted = getattr(progress,'cancelled',None)
    def cancel():
        return bool((abort and abort()) or (interrupted and interrupted()))
    check_cancelled(cancel)
    records = manager.run(source,'discover',cancelled=cancel,**params)
    if len(records)>spec['page_size']:
        raise ValueError('站点返回条数超过声明的分页大小')
    ids, errors = {}, []
    for index,record in enumerate(records):
        check_cancelled(cancel)
        record['discovery_categories'] = [source+':'+(category or 'default')]
        try:
            matches,_,_ = _merge_discovered(manager,source,record)
            ids.update(dict.fromkeys(matches))
        except ValueError as exc:
            errors.append(str(exc))
        if progress:
            progress(index+1,len(records),'保存发现资料')
    if errors and not ids:
        raise ValueError(errors[0])
    return dict(ids=list(ids), more=len(records)==spec['page_size'] and page<10000, errors=errors)
