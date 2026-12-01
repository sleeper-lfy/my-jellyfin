"""Relocate catalog identities derived from the directory of a work."""
from pathlib import Path

from . import fans, series, vr_folders


def relocate_folder_keys(library, moves, kind, rows):
    """Update directory bindings in the same transaction as the file records."""
    folder_key = {'series': series.folder_key, 'vr': vr_folders.folder_key, 'fans': fans.folder_key}.get(kind)
    if not folder_key:
        return
    directories = {source: target for source, target in moves.items() if target.is_dir()}
    if not directories:
        return

    # The old directories and show NFOs have already moved. Check actual persisted
    # bindings for the parent folders, including show roots above season folders.
    candidates = {}
    for row in rows:
        if row['kind'] != kind:
            continue
        parents = Path(row['path']).parents
        source = next((parent for parent in parents if parent in directories), None)
        if source is None:
            continue
        for parent in parents:
            target = directories[source] / parent.relative_to(source)
            candidates.setdefault((parent, target), set()).add(row['work_id'])
            if parent == source:
                break

    db = library.db
    lookup = 'SELECT work_id FROM name_keys WHERE key=? UNION SELECT id FROM works WHERE identity=?'
    for (parent, target), work_ids in candidates.items():
        old_key, new_key = folder_key(parent), folder_key(target)
        owners = {row[0] for row in db.execute(lookup, (old_key, old_key))}
        if not owners.intersection(work_ids) or old_key == new_key:
            continue
        if len(owners) != 1:
            raise ValueError('原目录关联多个作品，请先核对目录：' + str(parent))
        work_id = owners.pop()
        if any(row[0] != work_id for row in db.execute(lookup, (new_key, new_key))):
            raise ValueError('目标目录已关联其他作品，请更改目标目录：' + str(target))
        db.execute('UPDATE works SET identity=? WHERE id=? AND identity=?', (new_key, work_id, old_key))
        db.execute('DELETE FROM name_keys WHERE key=? AND work_id=?', (old_key, work_id))
        db.execute('INSERT OR IGNORE INTO name_keys(key,work_id) VALUES (?,?)', (new_key, work_id))
