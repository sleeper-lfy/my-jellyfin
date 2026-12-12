"""Resumable phone renditions. Never write into a scanned source folder."""
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import time
from .transcode_policy import DEFAULTS, ENCODERS, SPEEDS, encoding_options, profiles
from .core import check_cancelled, tool

SECONDS = 10
MIN_EDGE = 7000
STORE = '.lumen-mobile-4k'
MAX_WIDTH, MAX_HEIGHT = 3840, 2160


def location(directory, file):
    source = Path(file['path'])
    stat = source.stat()
    if not source.is_file() or not source.resolve().is_relative_to(Path(file['root']).resolve()):
        raise ValueError('原片不在媒体目录内')
    identity = (file['id'], file['digest'], stat.st_size, stat.st_mtime_ns, stat.st_dev, stat.st_ino)
    key = hashlib.sha256(repr(identity).encode()).hexdigest()
    folder = Path(directory) / STORE / key
    if folder.is_symlink() or folder.parent.is_symlink():
        raise ValueError('副本目录不可为链接')
    return folder


def available(directory, file):
    try:
        target = location(directory, file) / 'mobile.mp4'
        if not target.is_symlink() and target.is_file():
            return target
    except (OSError, ValueError):
        pass
    return None


def phone_copy(library, file):
    directory = library.setting(f"mobile4k:{file['id']}")
    if directory:
        return available(directory, file)
    return None


def run(args, cancelled, timeout=1800):
    # Poll without blocking inside a cooperative pause while FFmpeg is still running.
    flags = 0
    if os.name == 'nt':
        flags = subprocess.CREATE_NO_WINDOW | subprocess.IDLE_PRIORITY_CLASS
    elif shutil.which('nice'):
        args = ['nice','-n','15',*args]
    while True:
        check_cancelled(cancelled)
        start = time.monotonic()
        with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              stdin=subprocess.DEVNULL, creationflags=flags) as process:
            try:
                while True:
                    check_cancelled(getattr(cancelled, 'process_cancelled', cancelled))
                    if getattr(cancelled, 'yield_requested', lambda: False)():
                        process.kill()
                        process.communicate()
                        break
                    if time.monotonic()-start > timeout:
                        raise TimeoutError('转码超时，已保留完成的片段')
                    try:
                        data, error = process.communicate(timeout=.2)
                    except subprocess.TimeoutExpired:
                        continue
                    if process.returncode:
                        raise ValueError(error.decode(errors='replace')[-500:] or 'FFmpeg 执行失败')
                    return data
            except BaseException:
                process.kill()
                process.communicate()
                raise


def probe(path, cancelled):
    data = json.loads(run([tool('ffprobe'), '-v','error','-select_streams','V:0',
        '-show_entries','stream=width,height,duration:format=duration','-of','json',str(path)], cancelled, 60))
    if not data.get('streams'):
        raise ValueError('没有可用视频轨')
    stream = data['streams'][0]
    duration = float(stream.get('duration') or data.get('format',{}).get('duration',0))
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError('无法读取视频时长')
    return int(stream['width']), int(stream['height']), duration


def convert(directory, file, cancelled=None, report=None, settings=None):
    if not tool('ffprobe') or not tool('ffmpeg'):
        raise ValueError('请安装 FFmpeg 和 FFprobe')
    source = Path(file['path'])
    folder = location(directory, file)
    output = folder / 'mobile.mp4'
    if available(directory, file):
        return 'existing'
    width, height, duration = probe(source, cancelled)
    if max(width, height) < MIN_EDGE:
        return 'skipped'
    folder.mkdir(parents=True, exist_ok=True)
    count = max(1, math.ceil((duration-.015)/SECONDS))
    base = [tool('ffmpeg'),'-nostdin','-v','error','-xerror','-y']
    # Keep the same encoder across resumed segments (including pre-GPU jobs).
    profile = folder / 'profile.json'
    choices = profiles(settings or DEFAULTS)
    if (folder / '0000000.mp4').is_file():
        choices = [json.loads(profile.read_text()) if profile.exists() else ('libx264', 'quiet')]
    parts = []
    try_hw_decode = True
    def validate():
        check_cancelled(cancelled)
        if location(directory, file) != folder:
            raise ValueError('原片已改变，请重新生成')
        if shutil.disk_usage(folder).free < 512*1024**2:
            raise OSError('磁盘可用空间不足 512 MiB')
    for i in range(count):
        check_cancelled(cancelled)
        part = folder / f'{i:07}.mp4'
        parts.append(part)
        if part.is_file() and not part.is_symlink():
            continue
        temp = folder / 'encoding.tmp.mp4'
        scale = f'scale={MAX_WIDTH}:{MAX_HEIGHT}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=fast_bilinear'
        length = min(SECONDS, duration-i*SECONDS)
        for codec, speed in choices:
            validate()
            if report:
                report(i,count+1,f'第 {i+1}/{count} 段 · {ENCODERS[codec]} · {SPEEDS[speed]}')
            temp.unlink(missing_ok=True)
            decode, encode = encoding_options(codec, speed)
            # A GPU may encode 4K even when its decoder cannot accept the 8K source.
            modes = [True, False] if try_hw_decode and codec != 'libx264' else [False]
            for hardware in modes:
                accel = ['-hwaccel','auto'] if hardware else []
                try:
                    run([*base,*decode,*accel,'-ss',str(i*SECONDS),'-i',str(source),
                         '-t',str(length),'-map','0:V:0','-an','-sn',
                         '-vf','fps=30:start_time=0,'+scale,*encode,str(temp)],cancelled)
                    if abs(probe(temp,cancelled)[2]-length) > .1:
                        raise ValueError('片段时长异常')
                except ValueError:
                    if not hardware and codec == choices[-1][0]:
                        raise
                    continue
                break
            else:
                continue
            try_hw_decode = hardware
            choices = [(codec, speed)]
            break
        validate()
        if i == 0:
            profile.unlink(missing_ok=True)
            profile.write_text(json.dumps(choices[0]))
        os.replace(temp,part)
    if report:
        report(count,count+1,'合并视频与音频')
    validate()
    if shutil.disk_usage(folder).free < sum(p.stat().st_size for p in parts)+duration*24000+512*1024**2:
        raise OSError('合并空间不足，清理磁盘后可继续')
    manifest = folder/'parts.txt'
    manifest.unlink(missing_ok=True)
    manifest.write_text(''.join(f"file '{part.name}'\n" for part in parts),encoding='ascii')
    temp = folder/'joining.tmp.mp4'
    temp.unlink(missing_ok=True)
    run([*base,'-f','concat','-safe','1','-i',str(manifest),'-i',str(source),
         '-map','0:v:0','-map','1:a:0?','-c:v','copy','-c:a','aac','-threads','1',
         '-ac','2','-b:a','160k','-t',str(duration),'-movflags','+faststart',str(temp)],cancelled,7200)
    w,h,length = probe(temp,cancelled)
    if w>MAX_WIDTH or h>MAX_HEIGHT or abs(length-duration)>.15:
        raise ValueError('合并校验失败，已保留分段')
    validate()
    os.replace(temp,output)
    for part in parts:
        part.unlink(missing_ok=True)
    manifest.unlink(missing_ok=True)
    profile.unlink(missing_ok=True)
    return 'created'


def batch(library, ids, progress, directory=None, settings=None):
    directory = Path(directory or library.directory)
    stats = dict(created=0, existing=0, skipped=0, errors=[])
    for index, identifier in enumerate(ids):
        check_cancelled(progress.cancelled)
        row = library.db.execute('SELECT * FROM files WHERE id=?',(identifier,)).fetchone()
        if not row:
            stats['skipped'] += 1
            continue
        name = Path(row['path']).name
        def report(n,total,stage):
            progress(round(index+n/total,3),len(ids),f'{index+1}/{len(ids)} · {name} · {stage}')
        report(0,1,'检测分辨率')
        try:
            if phone_copy(library, row):
                stats['existing'] += 1
                continue
            outcome = convert(directory,row,progress.cancelled,report,settings)
            if outcome != 'skipped':
                library.set_setting(f'mobile4k:{identifier}', str(directory))
            stats[outcome] += 1
        except (ValueError,OSError) as error:
            stats['errors'].append(dict(file_id=identifier,name=name,error=str(error)))
            if isinstance(error,OSError) and '空间不足' in str(error):
                raise
    progress(len(ids),len(ids),'检查完成')
    stats['message'] = (f"新增 {stats['created']} · 已有 {stats['existing']} · "
                        f"跳过 {stats['skipped']} · 失败 {len(stats['errors'])}")
    return stats
