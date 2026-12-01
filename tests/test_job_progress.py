from types import SimpleNamespace

from lumen import ui


def test_single_file_completions_in_a_batch_are_coalesced_before_signalling(qapp, library, monkeypatch):
    clock = [10.0]
    monkeypatch.setattr(ui, 'time', SimpleNamespace(monotonic=lambda: clock[0]))

    def batch(_library, report):
        for i in range(1000):
            if i == 500:
                clock[0] += 0.11
            report(0, 1, f'读取 NFO · {i}')
            report(1, 1, f'已处理 · {i}')
            report(1, 1, f'处理完成 · {i}')

    job = ui.Job(library.directory, batch)
    signals = []
    job.progress.connect(lambda *item: signals.append(item))
    job.done.connect(lambda value: signals.append('finished'))
    job.run()

    assert signals == [(0, 1, '读取 NFO · 0'), (0, 1, '读取 NFO · 500'),
                       (1, 1, '处理完成 · 999'), 'finished']


def test_import_checkpoints_report_a_large_batch_without_rewriting_results_per_file(library, tmp_path, monkeypatch):
    from lumen import core

    files = tmp_path / 'Movies'
    files.mkdir()
    for number in range(40):
        (files / f'Movie {number:02d}.mp4').write_bytes(bytes([number]))
    clock = [10.0]
    monkeypatch.setattr(core, 'time', SimpleNamespace(monotonic=lambda: clock[0]))
    saved = []
    original = library.task

    def record(task_id, kind, status, payload, result=None, error=None):
        if kind == 'import':
            saved.append((status, payload.get('progress', {}).get('completed')))
        return original(task_id, kind, status, payload, result, error)

    def progress(done, total, message):
        if done == 20:
            clock[0] = 11.1

    monkeypatch.setattr(library, 'task', record)
    result = library.import_folder(files, 'movie', fast=True, include_work_ids=True, progress=progress)
    assert result['imported'] == len(result['work_ids']) == 40
    assert ('running', 20) in saved
    assert saved[-1] == ('done', 40)
    assert len(saved) <= 6
