"""Optional Everything ES enumeration. File metadata still comes from disk."""
from pathlib import Path
import subprocess
import csv
import tempfile


def enumerate_files(library, root, cancelled=None, progress=None, fallback=None):
    from .core import VIDEO_EXTENSIONS, check_cancelled, in_move_staging, media_process
    executable = library.setting('everything_es', '')
    if executable:
        if progress:progress(0, 0, 'Everything 查询 · ' + str(root))
        try:
            cli = Path(executable)
            if not cli.is_absolute() or cli.name.lower() != 'es.exe' or not cli.is_file():
                raise OSError('找不到 es.exe')
            extensions = ';'.join(sorted(ext.lstrip('.') for ext in VIDEO_EXTENSIONS))
            paths = {}
            with tempfile.TemporaryDirectory(prefix='lumen-es-') as temp:
                output = Path(temp) / 'videos.efu'
                media_process([str(cli), '-path', str(root), '-export-efu', str(output),
                               'file: ext:' + extensions], 30, cancelled)
                with output.open(encoding='utf-8-sig', newline='') as stream:
                    for row in csv.DictReader(stream, strict=True):
                        check_cancelled(cancelled)
                        name = row.get('Filename')
                        if not name or '\x00' in name:
                            raise OSError('索引格式异常')
                        path = Path(name)
                        if (not path.is_absolute() or not path.is_relative_to(root) or '..' in path.parts
                                or path.suffix.lower() not in VIDEO_EXTENSIONS or in_move_staging(path)):
                            continue
                        if path.is_symlink() or not path.is_file() or path.resolve() != path:
                            continue
                        paths[path] = None
            if paths:
                if progress:progress(0, len(paths), f'Everything 找到 {len(paths)} 个视频')
                return paths.keys()
            reason = '没有有效索引结果'
        except (OSError, csv.Error, subprocess.SubprocessError, UnicodeError) as error:
            reason = str(error)
        if progress:progress(0, 0, f'Everything 回退到内置扫描 · {reason}')
    return fallback(root, cancelled) if fallback else root.rglob('*')
