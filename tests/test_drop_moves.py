import errno
from pathlib import Path

import pytest

from lumen import drop_moves
from lumen.core import ImportCancelled


@pytest.fixture(params=['same-volume', 'cross-volume'])
def transfer(tmp_path, monkeypatch, request):
    source = tmp_path / 'incoming' / 'Film'
    target = tmp_path / 'library' / 'Film'
    source.mkdir(parents=True)
    (source / 'video.mp4').write_bytes(b'video')
    (source / '.nfo').write_text('metadata')
    (source / 'extrafanart').mkdir()
    if request.param == 'cross-volume':
        rename = drop_moves._rename

        def different_volumes(old, new):
            if Path(old) == source and Path(new) == target:
                raise OSError(errno.EXDEV, 'different drives')
            rename(old, new)

        monkeypatch.setattr(drop_moves, '_rename', different_volumes)
    return source, target


def test_folder_commit_moves_sidecars_hidden_files_and_empty_folders(transfer):
    source, target = transfer
    with drop_moves.staged_moves([(source, target)]):
        assert not source.exists()
        assert (target / 'video.mp4').read_bytes() == b'video'
        assert (target / '.nfo').read_text() == 'metadata'
        assert (target / 'extrafanart').is_dir()
    assert not list(source.parent.iterdir())
    assert list(target.parent.iterdir()) == [target]


def test_catalog_failure_restores_source_without_publishing_a_partial_batch(transfer):
    source, target = transfer
    with pytest.raises(ValueError, match='catalog change'):
        with drop_moves.staged_moves([(source, target)]):
            raise ValueError('catalog change')
    assert (source / 'video.mp4').read_bytes() == b'video'
    assert not target.exists()
    assert list(source.parent.iterdir()) == [source]


def test_second_path_collision_undoes_first_move(transfer):
    source, target = transfer
    second = source.parent / 'Trailer.mkv'
    second.write_bytes(b'trailer')
    collision = target.parent / 'Trailer.mkv'
    collision.parent.mkdir()
    collision.write_bytes(b'existing')
    with pytest.raises(FileExistsError):
        with drop_moves.staged_moves([(source,target), (second,collision)]):
            pytest.fail('must not import')
    assert source.is_dir() and not target.exists()
    assert second.read_bytes() == b'trailer'
    assert collision.read_bytes() == b'existing'


def test_stop_after_publication_restores_file(tmp_path):
    source, target = tmp_path / 'before.mp4', tmp_path / 'after.mp4'
    source.write_bytes(b'film')
    with pytest.raises(ImportCancelled):
        with drop_moves.staged_moves([(source,target)], cancelled=target.exists):
            pytest.fail('cancel should roll back')
    assert source.read_bytes() == b'film'
    assert not target.exists()


def test_cross_volume_copy_error_preserves_original_and_cleans_stage(transfer, monkeypatch):
    source, target = transfer
    renamed = drop_moves._rename

    def different_volumes(old,new):
        if old == source and new == target:
            raise OSError(errno.EXDEV, 'different drives')
        renamed(old,new)

    def fail_copy(*args, **kwargs):
        raise OSError('copy failed')

    monkeypatch.setattr(drop_moves, '_rename', different_volumes)
    monkeypatch.setattr(drop_moves.shutil, 'copy2', fail_copy)
    with pytest.raises(OSError, match='copy failed'), drop_moves.staged_moves([(source,target)]):
        pytest.fail('failed copy must not import')
    assert (source / 'video.mp4').read_bytes() == b'video'
    assert not list(target.parent.iterdir())


def test_locked_cross_volume_backup_warns_and_new_file_is_indexed(library, tmp_path, monkeypatch):
    from lumen import media_libraries
    from lumen.drop_import import build_plan, execute_plan

    source = tmp_path / 'Incoming' / 'Harbor.mp4'
    source.parent.mkdir()
    source.write_bytes(b'film')
    archive = tmp_path / 'Archive'
    named = media_libraries.save(library, '家庭影片', 'movie', {'destination': str(archive)})
    plan = build_plan(library, [source], 'movie', named['id'], 'files', archive)
    rename = drop_moves._rename

    def different_volumes(old, new):
        if old == source and new == archive / source.name:
            raise OSError(errno.EXDEV, 'different drives')
        rename(old, new)

    def locked(path):
        raise PermissionError('file in use')

    monkeypatch.setattr(drop_moves, '_rename', different_volumes)
    monkeypatch.setattr(drop_moves, '_remove', locked)
    result = execute_plan(library, plan)
    assert result['imported'] == 1 and not result['errors']
    assert Path(result['warnings'][0]['path']).read_bytes() == b'film'
    indexed = library.work(result['work_ids'][0], named['id'])
    assert Path(indexed['files'][0]['path']) == archive / source.name
