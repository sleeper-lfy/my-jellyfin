"""Windows game detection and FFmpeg profiles for phone copies."""
import csv
import ctypes
import os
import subprocess
import time

ENCODERS = {'auto': 'GPU 优先，失败自动用 CPU', 'h264_nvenc': 'NVIDIA NVENC',
            'h264_qsv': 'Intel Quick Sync', 'h264_amf': 'AMD AMF', 'libx264': '仅 CPU'}
SPEEDS = {'quiet': '低占用', 'balanced': '均衡', 'fast': '快速'}
DEFAULTS = dict(encoder='auto', speed='fast', fullscreen=True, games='')


def game_active(fullscreen, names):
    if os.name != 'nt':
        return False
    if fullscreen:
        state = ctypes.c_int()
        # QUNS_RUNNING_D3D_FULL_SCREEN or QUNS_PRESENTATION_MODE
        if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state)) == 0 and state.value in (3, 4):
            return True
    if names:
        try:
            data = subprocess.check_output([os.path.join(os.environ['SystemRoot'], 'System32', 'tasklist.exe'), '/FO', 'CSV', '/NH'],
                creationflags=subprocess.CREATE_NO_WINDOW, timeout=3, stderr=subprocess.DEVNULL)
            return any(row and row[0].casefold() in names for row in csv.reader(
                data.decode('mbcs', errors='replace').splitlines()))
        except (OSError, subprocess.SubprocessError, csv.Error):
            pass
    return False


class GameMonitor:
    def __init__(self, settings):
        self.fullscreen = settings['fullscreen']
        self.names = {s.strip().casefold() for s in settings['games'].replace('，', ',').split(',') if s.strip()}
        self.active = False
        self.next_check = 0
        self.resume_at = 0

    def __call__(self):
        now = time.monotonic()
        if now >= self.next_check:
            self.next_check = now + 2
            if game_active(self.fullscreen, self.names):
                self.resume_at = now + 10
            self.active = now < self.resume_at
        return self.active


def profiles(settings):
    encoder = settings['encoder']
    choices = list(ENCODERS)[1:] if encoder == 'auto' else [encoder]
    return [(codec, settings['speed']) for codec in choices]


def encoding_options(codec, speed):
    level = list(SPEEDS).index(speed)
    threads = str(min(os.cpu_count() or 2, (2, 4, 8)[level]))
    decode = ['-filter_threads', ('1','2','4')[level], '-threads', threads]
    if speed == 'quiet':
        decode += ['-re']
    options = {
        'libx264': ['-threads', threads, '-preset', ('veryfast','veryfast','superfast')[level], '-crf','22'],
        'h264_nvenc': ['-preset', ('p5','p4','p2')[level], '-rc','vbr','-cq','22'],
        'h264_qsv': ['-preset', ('medium','fast','veryfast')[level]],
        'h264_amf': ['-quality', ('quality','balanced','speed')[level]],
    }[codec]
    if codec != 'libx264':
        options += ['-b:v','14M']
    return decode, ['-c:v', codec, *options, '-pix_fmt', 'yuv420p' if codec == 'libx264' else 'nv12',
                    '-maxrate','18M','-bufsize','36M']
