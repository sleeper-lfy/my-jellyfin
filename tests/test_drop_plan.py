import pytest

from lumen.drop_import import build_plan, execute_plan, target_roots
from lumen import media_libraries


def test_one_move_for_siblings_and_validation_includes_nonvideo_files(library, tmp_path):
    folder = tmp_path / 'Incoming' / 'Coast'
    folder.mkdir(parents=True)
    clip = folder / 'Film.mp4'
    extra = folder / 'Extras.mkv'
    clip.write_bytes(b'film')
    extra.write_bytes(b'extras')
    out = tmp_path / 'Movies'
    collection = media_libraries.save(library, '收藏', 'movie', {'destination': str(out)})
    plan = build_plan(library, [clip, extra, clip], 'movie', collection['id'], 'folder', out)
    assert not plan.errors
    assert len(plan.moves) == 1 and plan.video_count == 2 and len(plan.paths) == 2
    (folder / 'notes.txt').write_text('new file', encoding='utf-8')
    with pytest.raises(ValueError, match='变化'):
        execute_plan(library, plan)
    assert clip.exists() and extra.exists() and not out.exists()
    assert not library.query()


def test_existing_target_folder_blocks_whole_batch_before_any_move(library, tmp_path):
    root = tmp_path / 'Archive'
    (root / 'Second').mkdir(parents=True)
    paths = []
    for name in ('First', 'Second'):
        incoming = tmp_path / name
        incoming.mkdir()
        video = incoming / 'Video.mp4'
        video.write_bytes(name.encode())
        paths.append(video)
    collection = media_libraries.save(library, '资料', 'movie', {'roots': [{'path': str(root)}]})
    plan = build_plan(library, paths, 'movie', collection['id'], 'folder', root)
    assert plan.errors
    with pytest.raises(ValueError, match='目标已存在'):
        execute_plan(library, plan)
    assert all(path.is_file() for path in paths) and not (root / 'First').exists()


def test_already_in_target_is_in_place_and_multiple_roots_require_choice(library, tmp_path):
    folders = [tmp_path / 'One', tmp_path / 'Two']
    for folder in folders:
        folder.mkdir()
    library_id = media_libraries.save(library, '两个目录', 'movie', {'roots': [{'path': str(folder)} for folder in folders]})['id']
    assert target_roots(library, 'movie', library_id) == list(map(str, folders))
    clip = folders[1] / 'Already.mp4'
    clip.write_bytes(b'film')
    assert build_plan(library, [clip], 'movie', library_id, 'folder').errors
    plan = build_plan(library, [clip], 'movie', library_id, 'folder', folders[1])
    assert not plan.errors and not plan.moves
    assert execute_plan(library, plan)['imported'] == 1
    assert clip.exists()


def test_folder_mode_refuses_to_move_an_entire_configured_library_root(library, tmp_path):
    a, b = tmp_path / 'A', tmp_path / 'B'
    a.mkdir()
    film = a / 'Movie.mp4'
    film.write_bytes(b'film')
    media_libraries.save(library, 'A', 'movie', {'roots': [{'path': str(a)}]})
    other = media_libraries.save(library, 'B', 'movie', {'destination': str(b)})
    preview = build_plan(library, [film], 'movie', other['id'], 'folder', b)
    assert any('媒体库根目录' in e for e in preview.errors)
    assert film.exists() and not b.exists()


def test_drop_into_named_library_from_builtin_root_previews_only_authorized_scope(library, tmp_path):
    source = tmp_path / 'Movies'
    source.mkdir()
    film = source / 'First.mp4'
    film.write_bytes(b'first')
    other = source / 'Other.mp4'
    other.write_bytes(b'other')
    library.import_folder(source, 'movie', fast=True)
    target = tmp_path / 'Favorites'
    scope = media_libraries.save(library, '家庭影片', 'movie', {'destination': str(target)})['id']
    preview = build_plan(library, [film], 'movie', scope, 'folder', target)
    assert any('其他库' in issue for issue in preview.errors)
    library.set_setting('partition:movie', {'destination': str(source)})
    preview = build_plan(library, [film], 'movie', scope, 'folder', target)
    assert any('媒体库根目录' in issue for issue in preview.errors)
    assert not build_plan(library, [film], 'movie', scope, 'files', target).errors


def test_source_changes_after_execution_recheck_never_move_unconfirmed_files(library, tmp_path):
    source = tmp_path / 'Downloads' / 'Coast'
    source.mkdir(parents=True)
    clip = source / 'Film.mp4'
    clip.write_bytes(b'film')
    out = tmp_path / 'Movies'
    named = media_libraries.save(library, '收藏', 'movie', {'destination': str(out)})
    plan = build_plan(library, [clip], 'movie', named['id'], 'folder', out)
    assert not plan.errors

    def add_file_between_recheck_and_move(*args):
        (source / 'new.srt').write_bytes(b'new')

    with pytest.raises((ValueError, OSError)):
        execute_plan(library, plan, progress=add_file_between_recheck_and_move)
    assert (source / 'new.srt').exists() and clip.exists()
    assert not (out / source.name).exists()


def test_scans_ignore_active_copies_and_rollback_directories(library, tmp_path):
    from lumen.directory_sync import scan_tree
    from lumen.media_tools import watch_folders

    root = tmp_path / 'library-root'
    root.mkdir()
    for transient in ('.lumen-copy-abc12345', '.lumen-original-abc12345'):
        staging = root / transient / 'Coast'
        staging.mkdir(parents=True)
        (staging / 'Partial.mp4').write_bytes(b'partial')
    assert scan_tree(root) == []
    library.set_setting('watched_folders', [{'path': str(root), 'kind': 'movie', 'enabled': True}])
    watched = watch_folders(library)
    assert watched['waiting'] == 0 and watched['imported'] == 0
    for kind in ('movie', 'fans'):
        assert library.import_folder(root, kind, fast=True)['imported'] == 0
    assert library.query() == []


def test_reference_import_ignores_explorer_cache_but_rechecks_video(library, tmp_path):
    source = tmp_path / 'source'
    source.mkdir()
    video = source / 'movie.mp4'
    video.write_bytes(b'film')
    original = build_plan(library, [source], 'movie', None, 'reference')
    assert not original.errors
    (source / 'Thumbs.db').write_bytes(b'cache')
    assert original == build_plan(library, [source], 'movie', None, 'reference')
    video.write_bytes(b'changed film')
    with pytest.raises(ValueError, match='变化'):
        execute_plan(library, original)
