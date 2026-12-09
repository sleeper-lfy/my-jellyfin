"""File-level browsing for miscellaneous videos on desktop and LAN clients."""
from hashlib import sha256
from os.path import normcase
from pathlib import Path

from .series import natural_key


PAGE_SIZE = 24


def _folder_id(path):
    return sha256(normcase(str(path)).encode('utf-8', 'surrogatepass')).hexdigest()[:32]


def _folders(works):
    folders = {}
    for work in works:
        for file in work['files']:
            path = Path(file['path'])
            root = Path(file['root'])
            parent = path.parent
            key = _folder_id(parent)
            label = parent.name or root.name or '根目录'
            relative = parent.relative_to(root) if parent.is_relative_to(root) else Path(label)
            location = ' / '.join(part for part in (root.name, *relative.parts[:-1]) if part) if parent != root else ''
            folder = folders.setdefault(key, {'id': key, 'name': label, 'location': location,
                                              'path': parent, 'entries': []})
            folder['entries'].append((work, file, path.stem))
    return folders


def _by_name(entry):
    return natural_key(entry[2]), entry[1]['id']


def _latest_preview(entries):
    newest = max(entry[0]['added'] or '' for entry in entries)
    return min((entry for entry in entries if (entry[0]['added'] or '') == newest), key=_by_name)


def _play_order(entries):
    return [(work['id'], file['id']) for work, file, _ in entries]


def _mixed_view(folders, matching, serialize, folder_id, offset, limit, order, cancelled):
    """Merge the contents of import roots into one level while keeping real subdirectories."""
    from .core import check_cancelled

    roots = set()
    for group in folders.values():
        check_cancelled(cancelled)
        for _, file, _ in group['entries']:
            root = Path(file['root'])
            roots.add(root if file['root'] and group['path'].is_relative_to(root) else group['path'])
    roots = {root for root in roots if not any(parent in roots for parent in root.parents)}
    nodes = {}
    for group in folders.values():
        check_cancelled(cancelled)
        path = group['path']
        for directory in (path, *path.parents):
            if directory not in nodes:
                nodes[directory] = {'entries': [], 'children': []}
                if directory not in roots:
                    # The parent can be created on this iteration's next level.
                    continue
            break
        nodes[path]['entries'] = matching(group)

    for path, node in nodes.items():
        if path not in roots:
            nodes[path.parent]['children'].append(path)

    # Compute counts and the newest descendant without copying all descendants
    # into every ancestor. A folder's own footage takes precedence for its cover.
    for path in sorted(nodes, key=lambda folder: -len(folder.parts)):
        check_cancelled(cancelled)
        node = nodes[path]
        children = [nodes[child] for child in node['children'] if nodes[child]['count']]
        direct = _latest_preview(node['entries']) if node['entries'] else None
        candidates = ([direct] if direct else []) + [child['latest'] for child in children]
        latest = _latest_preview(candidates) if candidates else None
        node.update(count=len(node['entries']) + sum(child['count'] for child in children),
                    child_count=len(children), latest=latest, preview=direct or latest)

    def describe(path):
        anchor = next(parent for parent in (path, *path.parents) if parent in roots)
        relative = path.relative_to(anchor)
        return {'id': _folder_id(path), 'name': path.name or '根目录',
                'location': ' / '.join(filter(None, (anchor.name, *relative.parts[:-1]))) if path != anchor else ''}

    current = next((path for path in nodes if _folder_id(path) == folder_id), None) if folder_id else None
    level = [nodes[current]] if current is not None else [] if folder_id else [nodes[path] for path in roots]
    entries = [entry for node in level for entry in node['entries']]
    children = [path for node in level for path in node['children'] if nodes[path]['count']]
    crumbs = None if folder_id and current is None else []
    if current is not None:
        path = current
        while path not in roots:
            crumbs.append(describe(path))
            path = path.parent
        crumbs.reverse()

    cards = [(path.name, str(path), nodes[path]['latest'][0]['added'] or '', path, None) for path in children]
    cards.extend((entry[2], entry[1]['path'], entry[0]['added'] or '', None, entry) for entry in entries)
    cards.sort(key=lambda card: (natural_key(card[0]), natural_key(card[1])))
    if order != 'name':
        cards.sort(key=lambda card: card[2], reverse=True)
    play_order = [_play_order(card[4] for card in cards if card[4] is not None)] if entries else []
    previews = []
    for _, _, _, path, entry in cards[offset:offset + limit]:
        if entry is not None:
            source = folders[_folder_id(Path(entry[1]['path']).parent)]
            previews.append({'kind': 'video', **serialize(source, entry)})
        else:
            node = nodes[path]
            preview = node['preview']
            parent = Path(preview[1]['path']).parent
            source = folders[_folder_id(parent)]
            previews.append({'kind': 'folder', **describe(path), 'count': node['count'], 'child_count': node['child_count'],
                             'preview_path': ' / '.join((*parent.relative_to(path).parts, preview[2])),
                             'videos': [serialize(source, preview)]})
            play_order.append(_play_order(sorted(nodes[parent]['entries'], key=_by_name)))
    return {'mode': 'mixed', 'folder_id': folder_id, 'breadcrumbs': crumbs,
            'folder': describe(current) if current is not None else None, 'items': previews,
            'folder_count': len(children), 'video_count': len(entries), 'total': len(cards), 'play_order': play_order}


def browse_other_videos(library, filters, *, mode='folders', folder_id='', offset=0,
                        limit=PAGE_SIZE, desktop=False, order='recent', cancelled=None):
    """Summarize each actual containing folder, then prepare only the visible previews."""
    filters = {**filters, 'kinds': ['other']}
    term = (filters.pop('query', '') or '').strip().casefold()
    legacy_folder = filters.pop('folder', '')
    works = library.query(filters)
    folders = _folders(works)

    def serialize(folder, entry):
        work, file, title = entry
        record = {
            'work_id': work['id'], 'file_id': file['id'], 'title': title,
            'duration': file['duration'], 'position': file['position'], 'completed': bool(file['completed']),
            'added': (work['added'] or '')[:10], 'folder_name': folder['name'], 'folder_location': folder['location'],
        }
        if desktop:
            from .artwork import file_thumbnail_path
            from .core import check_cancelled
            from .images import image_aspect_ratio
            check_cancelled(cancelled)
            try:
                image = file_thumbnail_path(library, work, file)
            except (OSError, ValueError):
                image = None
            record['thumbnail'] = str(image) if image else None
            record['aspect_ratio'] = image_aspect_ratio(image) if image else 0
        else:
            record['thumbnail'] = f"/api/files/{file['id']}/thumbnail"
        return record

    def matching(folder):
        folder_text = folder['location'] + ' ' + folder['name']
        return [entry for entry in folder['entries']
                if (not legacy_folder or Path(entry[1]['path']).is_relative_to(legacy_folder))
                and (not term or any(term in text.casefold() for text in (entry[2], entry[0]['title'], folder_text)))]

    def summary(folder):
        return {key: folder[key] for key in ('id', 'name', 'location')} | {'count': len(folder['entries'])}

    if mode == 'mixed':
        return _mixed_view(folders, matching, serialize, folder_id, offset, limit, order, cancelled)

    if mode == 'folders' and not folder_id:
        groups = sorted(folders.values(), key=lambda group: (natural_key(group['name']), group['location'], group['id']))
        results = [(group, matches) for group in groups if (matches := matching(group))]
        page = [{**summary(group), 'videos': [serialize(group, _latest_preview(matches))]}
                for group, matches in results[offset:offset + limit]]
        snapshot = {'mode': 'folders', 'folder': None, 'items': page, 'total': len(results)}
        if desktop:
            snapshot['play_order'] = [_play_order(sorted(matches, key=_by_name))
                                      for _, matches in results[offset:offset + limit]]
        return snapshot

    folder = folders.get(folder_id) if folder_id else None
    if folder_id:
        results = [(folder, entry) for entry in sorted(matching(folder), key=_by_name)] if folder else []
    else:
        pairs = [(group, entry) for group in folders.values() for entry in matching(group)]
        pairs.sort(key=lambda pair: _by_name(pair[1]))
        results = pairs if desktop and order == 'name' else sorted(pairs, key=lambda pair: pair[1][0]['added'] or '', reverse=True)
    page = [serialize(group, entry) for group, entry in results[offset:offset + limit]]
    snapshot = {'mode': 'folder' if folder_id else 'all', 'folder': summary(folder) if folder else None,
                'items': page, 'total': len(results)}
    if desktop:
        snapshot['play_order'] = [_play_order(entry for _, entry in results)]
    return snapshot
