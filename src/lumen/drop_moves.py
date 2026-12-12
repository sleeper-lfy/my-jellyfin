"""Publish drag-and-drop moves without replacing files, and undo an uncommitted batch."""
from contextlib import contextmanager
import ctypes
from dataclasses import dataclass
import errno
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile

from .core import check_cancelled, fingerprint


def _rename(source, target):
    if os.name == 'nt':
        # Unlike POSIX rename(), Windows rename refuses an existing destination.
        os.rename(source, target)
        return
    libc = ctypes.CDLL(None, use_errno=True)
    if hasattr(libc, 'renameat2'):
        result = libc.renameat2(-100, os.fsencode(source), -100, os.fsencode(target), 1)
    elif hasattr(libc, 'renamex_np'):
        result = libc.renamex_np(os.fsencode(source), os.fsencode(target), 4)
    else:
        raise OSError(errno.ENOTSUP, '此文件系统未提供防覆盖移动', str(target))
    if result:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(target))


def _ordinary(path):
    info = path.lstat()
    if (not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode))
            or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError('请先移出链接或特殊文件：' + str(path))
    return info


def entry_identity(info):
    # Enumerating the full tree verifies membership. Directory metadata alone
    # can change on Windows during a rename or a thumbnail cache refresh.
    directory = stat.S_ISDIR(info.st_mode)
    return (directory, info.st_dev, info.st_ino, 0 if directory else info.st_size,
            0 if directory else info.st_mtime_ns)


def _tree(root, cancelled=None):
    """Include hidden files and empty directories. Never follow links or junctions."""
    entries = {}
    pending = [root]
    while pending:
        check_cancelled(cancelled)
        path = pending.pop()
        info = _ordinary(path)
        directory = stat.S_ISDIR(info.st_mode)
        entries[path.relative_to(root)] = entry_identity(info)
        if directory:
            pending.extend(path.iterdir())
    return entries


def _copy_verified(source, target, entries, cancelled):
    directories = []
    for name, (directory, *_) in entries.items():
        check_cancelled(cancelled)
        original, copy = source / name, target / name
        if directory:
            copy.mkdir()
            directories.append(name)
        else:
            # copy2 also uses CopyFile2 on supported Windows/Python versions.
            shutil.copy2(original, copy, follow_symlinks=False)
            if fingerprint(original, cancelled=cancelled) != fingerprint(copy, cancelled=cancelled):
                raise IOError('跨盘复制校验失败：' + str(original))
    for name in reversed(directories):
        shutil.copystat(source / name, target / name, follow_symlinks=False)


def _remove(path):
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()


@dataclass
class _Move:
    source: Path
    target: Path
    identity: tuple
    backup: Path | None = None
    original_entries: dict | None = None
    copied_entries: dict | None = None

    def rollback(self):
        info = self.target.lstat()
        if (info.st_dev, info.st_ino) != self.identity:
            raise OSError('目标在导入期间已改变，请核对：' + str(self.target))
        if self.backup is None:
            _rename(self.target, self.source)
            return
        _rename(self.backup, self.source)
        self.backup.parent.rmdir()
        if _tree(self.target) != self.copied_entries:
            raise OSError('原文件已还原，目标内容发生变化，已保留：' + str(self.target))
        _remove(self.target)

    def finish(self):
        if self.backup is not None:
            if _tree(self.backup) != self.original_entries or _tree(self.target) != self.copied_entries:
                raise OSError('文件在导入期间已改变，原件已保留：' + str(self.backup))
            _remove(self.backup)
            self.backup.parent.rmdir()


def _stage(source, target, cancelled, expected_entries):
    if source.resolve(strict=True) != source or target.resolve() != target:
        raise ValueError('目录路径已改变，请重新选择移动位置')
    if source == target or target.is_relative_to(source) or source.is_relative_to(target):
        raise ValueError('原位置与目标位置重叠：' + str(target))
    if os.path.lexists(target):
        raise FileExistsError('目标已存在：' + str(target))
    entries = _tree(source, cancelled)
    if expected_entries is not None and entries != expected_entries:
        raise ValueError('文件夹内容已改变，请重新确认移动范围：' + str(source))
    target.parent.mkdir(parents=True, exist_ok=True)
    source_info = entries[Path('.')]
    try:
        _rename(source, target)
    except OSError as error:
        if error.errno != errno.EXDEV and getattr(error, 'winerror', None) != 17:
            raise
    else:
        try:
            if _tree(target, cancelled) != entries:
                raise OSError('源目录在移动期间已改变：' + str(source))
        except BaseException:
            _rename(target, source)
            raise
        return _Move(source, target, source_info[1:3])

    # Stage on the target volume, outside its final path. A failed copy leaves the source in place.
    with tempfile.TemporaryDirectory(prefix='.lumen-copy-', dir=target.parent) as temp:
        copy = Path(temp) / source.name
        _copy_verified(source, copy, entries, cancelled)
        copied = _tree(copy, cancelled)
        if _tree(source, cancelled) != entries:
            raise OSError('源文件在复制期间已改变：' + str(source))
        hold = Path(tempfile.mkdtemp(prefix='.lumen-original-', dir=source.parent))
        backup = hold / source.name
        try:
            _rename(source, backup)
        except BaseException:
            hold.rmdir()
            raise
        try:
            if _tree(backup, cancelled) != entries:
                raise OSError('源文件在移动前已改变：' + str(source))
            _rename(copy, target)
        except BaseException:
            _rename(backup, source)
            hold.rmdir()
            raise
        return _Move(source, target, copied[Path('.')][1:3], backup, entries, copied)


@contextmanager
def staged_moves(pairs, cancelled=None, *, expected=None):
    """Commit catalog changes inside the context. Cleanup warnings are available after exit."""
    completed = []
    warnings = []
    try:
        for source, target in pairs:
            check_cancelled(cancelled)
            source = Path(source)
            entries = expected[source] if expected is not None else None
            completed.append(_stage(source, Path(target), cancelled, entries))
        check_cancelled(cancelled)
        yield warnings
    except BaseException as error:
        errors = []
        for move in reversed(completed):
            try:
                move.rollback()
            except OSError as rollback_error:
                errors.append(f'{move.source} → {move.target}：{rollback_error}')
        if errors:
            raise OSError('未能完全恢复原位置，请核对：' + '\n'.join(errors)) from error
        raise
    # The catalog commit has succeeded. A cleanup error must never roll back other committed moves.
    for move in completed:
        try:
            move.finish()
        except OSError as error:
            warnings.append({'path': str(move.backup or move.source), 'reason': f'移动已完成，请核对原位置的临时备份：{error}'})
