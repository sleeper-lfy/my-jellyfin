"""Drop a selection through the same plan and execution used by the desktop dialog."""
from pathlib import Path

from PySide6.QtGui import QColor, QImage

from lumen import media_libraries
from lumen.artwork import poster_path
from lumen.drop_import import build_plan, execute_plan
from lumen.media_tools import add_bookmark, bookmarks


def complete_drop(library, paths, library_id, mode, destination=None):
    plan = build_plan(library, paths, 'movie', media_library_id=library_id,
                      mode=mode, destination=destination)
    assert not plan.errors, plan.errors
    result = execute_plan(library, plan)
    assert not result['errors'], result['errors']
    return result


def test_moving_parent_of_an_indexed_file_preserves_personal_data_and_artwork(library, tmp_path):
    folder = tmp_path / 'Incoming' / 'Harbor'
    folder.mkdir(parents=True)
    film = folder / 'Harbor.2025.mp4'
    film.write_bytes(b'selected video')
    subtitle = folder / 'Harbor.2025.zh.srt'
    subtitle.write_text('subtitles', encoding='utf-8')
    poster = folder / 'my-cover.png'
    image = QImage(60, 90, QImage.Format.Format_RGB32)
    image.fill(QColor('blue'))
    assert image.save(str(poster))
    extra = folder / 'Bonus.mkv'
    extra.write_bytes(b'unselected bonus')

    library.import_folder(film, 'movie', fast=True)
    work = library.query()[0]
    file_id = work['files'][0]['id']
    library.update_personal(work['id'], favorite=True, rating=8)
    library.set_setting(f'artwork_{work["id"]}', {'poster': str(poster)})
    with library.db:
        library.db.execute('UPDATE files SET position=83 WHERE id=?', (file_id,))
    mark = add_bookmark(library, file_id, 32, 'Harbor entrance')
    archive = tmp_path / 'Movie archive'
    archive.mkdir()
    named = media_libraries.save(library, '家庭收藏', 'movie', {'destination': str(archive)})

    complete_drop(library, [film], named['id'], 'folder', archive)

    moved = archive / folder.name
    assert not folder.exists()
    assert (moved / extra.name).read_bytes() == b'unselected bonus'
    assert (moved / subtitle.name).read_text(encoding='utf-8') == 'subtitles'
    assert not library.query({'media_library_id': media_libraries.BUILTIN_SCOPE})
    scoped = library.query({'media_library_id': named['id']})
    assert [entry['id'] for entry in scoped] == [work['id']]
    current = library.work(work['id'], named['id'])
    assert current['favorite'] == 1 and current['rating'] == 8
    assert [(row['id'], Path(row['path']), row['position']) for row in current['files']] == [
        (file_id, moved / film.name, 83),
    ]
    assert bookmarks(library, file_id) == [mark]
    assert poster_path(library, current, cache_only=False, probe=False) == str(moved / poster.name)


def test_reference_keeps_original_and_explicit_library_even_with_identical_builtin_copy(library, tmp_path):
    filename = 'Harbor.2025.mp4'
    builtin_copy = tmp_path / 'Already indexed' / filename
    selected_copy = tmp_path / 'Incoming' / filename
    for path in (builtin_copy, selected_copy):
        path.parent.mkdir()
        path.write_bytes(b'same bytes')
    library.import_folder(builtin_copy, 'movie', fast=True)
    target = tmp_path / 'Organized movies'
    target.mkdir()
    named = media_libraries.save(library, '家庭收藏', 'movie', {'destination': str(target)})

    complete_drop(library, [selected_copy], named['id'], 'reference')

    for scope, path in [(media_libraries.BUILTIN_SCOPE, builtin_copy), (named['id'], selected_copy)]:
        works = library.query({'media_library_id': scope})
        assert len(works) == 1
        assert [Path(f['path']) for f in works[0]['files']] == [path]
        assert path.read_bytes() == b'same bytes'
    assert not list(target.glob('**/*.mp4'))


def test_files_only_in_a_mixed_download_directory_moves_just_selected_video(library, tmp_path):
    incoming = tmp_path / 'Downloads'
    incoming.mkdir()
    selected = incoming / 'North.mp4'
    selected.write_bytes(b'north')
    other = incoming / 'South.mp4'
    other.write_bytes(b'south')
    note = incoming / 'Travel notes.txt'
    note.write_text('other project', encoding='utf-8')
    target = tmp_path / 'Movies'
    target.mkdir()
    named = media_libraries.save(library, '片库', 'movie', {'roots': [{'path': str(target)}]})

    complete_drop(library, [selected], named['id'], 'files', target)

    assert not selected.exists()
    assert other.read_bytes() == b'south'
    assert note.read_text(encoding='utf-8') == 'other project'
    works = library.query({'media_library_id': named['id']})
    assert len(works) == 1 and len(works[0]['files']) == 1
    imported = Path(works[0]['files'][0]['path'])
    assert imported.is_relative_to(target) and imported.name == selected.name
    assert imported.read_bytes() == b'north'


def test_explicit_move_between_named_libraries_preserves_unselected_sibling(library, tmp_path):
    source = tmp_path / 'Library A'
    target = tmp_path / 'Library B'
    double_feature = source / 'Double feature'
    double_feature.mkdir(parents=True)
    target.mkdir()
    selected = double_feature / 'North.mp4'
    sibling = double_feature / 'South.mp4'
    selected.write_bytes(b'north')
    sibling.write_bytes(b'south')
    a = media_libraries.save(library, 'A', 'movie', {'roots': [{'path': str(source)}]})['id']
    b = media_libraries.save(library, 'B', 'movie', {'roots': [{'path': str(target)}]})['id']
    assert library.import_folder(source, 'movie', fast=True)['imported'] == 2
    files = {Path(file['path']): file['id'] for work in library.query({'media_library_id': a})
             for file in work['files']}
    mark = add_bookmark(library, files[selected], 23, 'North Harbor')
    with library.db:
        library.db.execute('UPDATE files SET position=56 WHERE id=?', (files[sibling],))

    whole_folder = build_plan(library, [selected], 'movie', media_library_id=b,
                              mode='folder', destination=target)
    assert any('只移' in reason for reason in whole_folder.errors), whole_folder.errors
    assert sibling.is_file() and selected.is_file()
    complete_drop(library, [selected], b, 'files', target)

    assert not selected.exists() and sibling.read_bytes() == b'south'
    remaining, = library.query({'media_library_id': a})
    retained, = remaining['files']
    assert (Path(retained['path']), retained['id'], retained['position']) == (sibling, files[sibling], 56)
    transferred, = library.query({'media_library_id': b})
    moved, = transferred['files']
    assert moved['id'] == files[selected]
    assert Path(moved['path']).is_relative_to(target)
    assert Path(moved['path']).read_bytes() == b'north'
    assert bookmarks(library, moved['id']) == [mark]
    assert not library.query({'media_library_id': media_libraries.BUILTIN_SCOPE})
