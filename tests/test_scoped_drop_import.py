import json

import pytest

from lumen import ingestion, media_libraries
from lumen.media_libraries import BUILTIN_SCOPE


def new_library(library, name, kind='movie', *roots):
    config = {'roots': [{'path': str(root)} for root in roots]}
    return media_libraries.save(library, name, kind, config)['id']


def clip(directory, filename='Shared.2024.mp4', content=b'video'):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / filename
    path.write_bytes(content)
    return path


@pytest.mark.parametrize('kind', ['movie', 'fans'])
def test_reference_outside_named_roots_only_attaches_dropped_file(library, tmp_path, kind):
    scope = new_library(library, '私人媒体', kind)
    chosen = clip(tmp_path / 'downloads')
    clip(chosen.parent, 'Another.mp4', b'other video')

    result = library.import_folder(chosen, kind, fast=True, include_work_ids=True, media_library_id=scope)
    assert result['imported'] == 1 and not result['errors']
    work = library.work(result['work_ids'][0], scope)
    assert [file['path'] for file in work['files']] == [str(chosen)]
    assert library.query({'media_library_id': BUILTIN_SCOPE}) == []
    repeated = library.import_folder(chosen, kind, fast=True, include_work_ids=True, media_library_id=scope)
    assert repeated['duplicates'] == 1 and repeated['work_ids'] == [work['id']]
    wrong = library.import_folder(chosen, kind, fast=True, include_work_ids=True, media_library_id=BUILTIN_SCOPE)
    assert wrong['errors'] and not wrong['work_ids'] and library.work(work['id'], scope)['files']


def test_explicit_scopes_allow_same_content_in_each_library_and_limit_deduplication(library, tmp_path):
    named = new_library(library, '私人电影')
    first = clip(tmp_path / 'outside')
    second = clip(tmp_path / 'flat')
    third = clip(tmp_path / 'another')
    for path, scope in ((first, named), (second, BUILTIN_SCOPE)):
        result = library.import_folder(path, 'movie', fast=True, media_library_id=scope)
        assert result['imported'] == 1
    assert library.import_folder(third, 'movie', fast=True, media_library_id=BUILTIN_SCOPE)['duplicates'] == 1
    assert library.query({'media_library_id': BUILTIN_SCOPE})[0]['files'][0]['path'] == str(second)
    assert library.query({'media_library_id': named})[0]['files'][0]['path'] == str(first)
    assert library.import_folder(second, 'movie', fast=True, media_library_id=named)['errors']


def test_explicit_scope_checks_root_even_if_different_type(library, tmp_path):
    taken = tmp_path / 'shows'
    new_library(library, '电视剧库', 'series', taken)
    path = clip(taken)
    movie_scope = new_library(library, '家庭电影')
    failed = library.import_folder(path, 'movie', fast=True, media_library_id=movie_scope)
    assert failed['errors'] and failed['imported'] == 0 and not library.query()
    with pytest.raises(ValueError, match='类型'):
        library.import_folder(path, 'series', fast=True, media_library_id=movie_scope)


def test_builtin_scrape_does_not_enqueue_or_execute_named_rules(library, tmp_path, monkeypatch):
    scope = new_library(library, '家庭电影')
    a = clip(tmp_path / 'a', content=b'first')
    b = clip(tmp_path / 'b', content=b'second')
    library.import_folder(a, 'movie', fast=True, media_library_id=scope)
    library.import_folder(b, 'movie', fast=True, media_library_id=BUILTIN_SCOPE)
    work = library.query()[0]
    ingestion.enqueue(library, library.work(work['id'], scope), '', str(tmp_path / 'old-destination'),
                      media_library_id=scope)
    ingestion.enqueue(library, work, 'provider', '', force=True, media_library_id=BUILTIN_SCOPE)
    queued = library.db.execute("SELECT payload FROM tasks WHERE id=?", (ingestion.task_identifier(work['id']),)).fetchone()
    payload = json.loads(queued[0])
    assert payload['file_ids'] == [library.work(work['id'], BUILTIN_SCOPE)['files'][0]['id']]
    seen = []
    def record(_library, selected_work, *_args):
        seen.extend(file['path'] for file in selected_work['files'])
        raise ingestion.NeedsConfirmation('需确认')
    monkeypatch.setattr('lumen.numbered_sources.resolve', record)
    assert ingestion.process_pending(library, media_library_id=BUILTIN_SCOPE)['pending'] == 1
    assert seen == [str(b)] and a.exists() and not (tmp_path / 'old-destination').exists()
    assert library.db.execute('SELECT status FROM tasks WHERE id=?',
                              (ingestion.task_identifier(work['id'], scope),)).fetchone()[0] == 'queued'
