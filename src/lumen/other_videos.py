"""File-level browsing for miscellaneous videos on desktop and LAN clients."""
from hashlib import sha256
from os.path import normcase
from pathlib import Path

from .series import natural_key


PAGE_SIZE = 24


def _folders(works):
    folders = {}
    for work in works:
        for file in work['files']:
            path = Path(file['path'])
            root = Path(file['root'])
            parent = path.parent
            key = sha256(normcase(str(parent)).encode('utf-8', 'surrogatepass')).hexdigest()[:32]
            label = parent.name or root.name or '根目录'
            relative = parent.relative_to(root) if parent.is_relative_to(root) else Path(label)
            location = ' / '.join(part for part in (root.name, *relative.parts[:-1]) if part) if parent != root else ''
            folder = folders.setdefault(key, {'id': key, 'name': label, 'location': location, 'entries': []})
            folder['entries'].append((work, file, path.stem))
    return folders


def _by_name(entry):
    return natural_key(entry[2]), entry[1]['id']


def _latest_preview(entries):
    newest = max(entry[0]['added'] or '' for entry in entries)
    return min((entry for entry in entries if (entry[0]['added'] or '') == newest), key=_by_name)


def browse_other_videos(library, filters, *, mode='folders', folder_id='', offset=0,
                        limit=PAGE_SIZE, desktop=False, cancelled=None):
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
            check_cancelled(cancelled)
            try:
                image = file_thumbnail_path(library, work, file)
            except (OSError, ValueError):
                image = None
            record['thumbnail'] = str(image) if image else None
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

    def play_order(entries):
        return [(work['id'], file['id']) for work, file, _ in entries]

    if mode == 'folders' and not folder_id:
        groups = sorted(folders.values(), key=lambda group: (natural_key(group['name']), group['location'], group['id']))
        results = [(group, matches) for group in groups if (matches := matching(group))]
        page = [{**summary(group), 'videos': [serialize(group, _latest_preview(matches))]}
                for group, matches in results[offset:offset + limit]]
        snapshot = {'mode': 'folders', 'folder': None, 'items': page, 'total': len(results)}
        if desktop:
            snapshot['play_order'] = [play_order(sorted(matches, key=_by_name))
                                      for _, matches in results[offset:offset + limit]]
        return snapshot

    folder = folders.get(folder_id) if folder_id else None
    if folder_id:
        results = [(folder, entry) for entry in sorted(matching(folder), key=_by_name)] if folder else []
    else:
        pairs = [(group, entry) for group in folders.values() for entry in matching(group)]
        pairs.sort(key=lambda pair: _by_name(pair[1]))
        results = sorted(pairs, key=lambda pair: pair[1][0]['added'] or '', reverse=True)
    page = [serialize(group, entry) for group, entry in results[offset:offset + limit]]
    snapshot = {'mode': 'folder' if folder_id else 'all', 'folder': summary(folder) if folder else None,
                'items': page, 'total': len(results)}
    if desktop:
        snapshot['play_order'] = [play_order(entry for _, entry in results)]
    return snapshot
