import pytest

from lumen import fans, series, vr_folders
from lumen.drop_import import build_plan, execute_plan


@pytest.mark.parametrize(('kind', 'folder_key'), [
    ('series', series.folder_key), ('vr', vr_folders.folder_key), ('fans', fans.folder_key),
])
def test_new_contents_at_old_location_get_a_new_work(library, tmp_path, kind, folder_key):
    old = tmp_path / 'Incoming' / 'Coast'
    relative = 'Season 02/S02E01.mp4' if kind == 'series' else 'Part 01.mp4'
    first = old / relative
    first.parent.mkdir(parents=True)
    first.write_bytes(b'original video')
    imported = library.import_folder(old, kind, fast=True, include_work_ids=True)
    assert imported['imported'] == 1
    work_id, = imported['work_ids']
    file_id = library.work(work_id)['files'][0]['id']

    root = tmp_path / 'Catalog'
    library.set_setting('partition:' + kind, {'destination': str(root)})
    plan = build_plan(library, [old], kind, mode='folder', destination=root)
    assert not plan.errors
    result = execute_plan(library, plan)
    assert not result['errors'] and result['work_ids'] == [work_id]
    new = root / old.name
    moved = library.work(work_id)['files'][0]
    assert moved['id'] == file_id and moved['path'] == str(new / relative)
    assert library.db.execute('SELECT identity FROM works WHERE id=?', (work_id,)).fetchone()[0] == folder_key(new)
    assert not library.db.execute('SELECT 1 FROM name_keys WHERE key=?', (folder_key(old),)).fetchone()
    first.parent.mkdir(parents=True)
    first.write_bytes(b'a different video from a different work')
    replacement = library.import_folder(old, kind, fast=True, include_work_ids=True)
    assert replacement['imported'] == 1 and not replacement['errors']
    assert replacement['work_ids'] != [work_id] and len(library.work(work_id)['files']) == 1


@pytest.mark.parametrize('collision', ['identity', 'alias'])
def test_old_destination_binding_rolls_back_physical_move(library, tmp_path, collision):
    root = tmp_path / 'Destination'
    library.set_setting('partition:vr', {'destination': str(root)})
    folders = [tmp_path / 'Incoming' / 'Coast', tmp_path / 'Other']
    ids = []
    for folder in folders:
        folder.mkdir(parents=True)
        (folder / 'clip.mp4').write_bytes(folder.name.encode())
        ids.extend(library.import_folder(folder, 'vr', fast=True, include_work_ids=True)['work_ids'])
    target = root / folders[0].name
    key = vr_folders.folder_key(target)
    with library.db:
        if collision == 'alias':
            library.db.execute('INSERT INTO name_keys(key,work_id) VALUES (?,?)', (key, ids[1]))
        else:
            library.db.execute('UPDATE works SET identity=? WHERE id=?', (key, ids[1]))
    plan = build_plan(library, [folders[0]], 'vr', mode='folder', destination=root)
    assert not plan.errors
    with pytest.raises(ValueError, match='已关联其他作品'):
        execute_plan(library, plan)
    assert not target.exists() and (folders[0] / 'clip.mp4').exists()
    assert library.work(ids[0])['files'][0]['path'] == str(folders[0] / 'clip.mp4')
