"""Bounded local frame extraction shared by PC and authenticated LAN previews."""
import hashlib
import os
from pathlib import Path
import threading
import uuid

from .core import check_cancelled, media_process, tool

_slot=threading.BoundedSemaphore(1)


def frame(directory,file,second,cancelled=None):
    source=Path(file['path'])
    if not source.resolve().is_relative_to(Path(file['root']).resolve()) or not source.is_file():
        raise ValueError('视频不可用')
    stat=source.stat()
    second=max(0,int(second))
    if file['duration']>0:second=min(second,max(0,int(file['duration']-.1)))
    stamp=(file['id'],file['digest'],stat.st_size,stat.st_mtime_ns,second)
    key=hashlib.sha256(repr(stamp).encode()).hexdigest()
    cache=Path(directory)/'cache'/'timeline'
    cache.mkdir(parents=True,exist_ok=True)
    target=cache/(key+'.jpg')
    if target.is_file() and not target.is_symlink():return target
    if not _slot.acquire(timeout=.4):raise TimeoutError('预览繁忙')
    temporary=cache/(uuid.uuid4().hex+'.tmp.jpg')
    try:
        check_cancelled(cancelled)
        if target.is_file() and not target.is_symlink():return target
        ffmpeg=tool('ffmpeg')
        if not ffmpeg:raise ValueError('未配置 FFmpeg')
        media_process([ffmpeg,'-nostdin','-v','error','-ss',str(second),'-threads','2','-i',str(source),
                       '-an','-sn','-frames:v','1','-vf','scale=320:180:force_original_aspect_ratio=decrease',
                       '-q:v','5',str(temporary)],6,cancelled)
        if not temporary.is_file() or not temporary.stat().st_size:raise ValueError('未能读取预览')
        os.replace(temporary,target)
        entries=list(cache.glob('*.jpg'))
        if len(entries)>256:
            try:
                for old in sorted(entries,key=lambda p:p.stat().st_mtime_ns)[:-224]:
                    if old!=target and not old.name.endswith('.tmp.jpg'):old.unlink(missing_ok=True)
            except OSError:pass
        return target
    finally:
        _slot.release()
        temporary.unlink(missing_ok=True)
