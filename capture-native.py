"""Capture only the nominated native process window, then encode real timing."""
import argparse
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import subprocess
import time

from PIL import ImageGrab


def largest_window(pid):
    user = ctypes.windll.user32
    items = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    @callback_type
    def collect(hwnd, _):
        owner = wintypes.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user.IsWindowVisible(hwnd):
            rect = wintypes.RECT()
            user.GetWindowRect(hwnd, ctypes.byref(rect))
            width, height = rect.right - rect.left, rect.bottom - rect.top
            if width > 200 and height > 100:
                items.append((width * height, int(hwnd), width, height))
        return True

    user.EnumWindows(collect, 0)
    if not items:
        raise RuntimeError(f'No visible native window belongs to PID {pid}')
    return max(items)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid', type=int, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--ffmpeg', type=Path, required=True, help='Path to ffmpeg.exe with libx264')
    parser.add_argument('--fps', type=float, default=5)
    parser.add_argument('--max-seconds', type=float, default=180)
    parser.add_argument('--stop-file', type=Path)
    args = parser.parse_args()
    ffmpeg = args.ffmpeg.resolve()
    if not ffmpeg.is_file():
        parser.error('--ffmpeg must be an existing executable file')
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    frames_dir = output / 'frames'
    frames_dir.mkdir()
    stop_file = args.stop_file.resolve() if args.stop_file else output / 'stop'
    _, hwnd, width, height = largest_window(args.pid)
    start_epoch = time.time()
    start = time.monotonic()
    frames = []
    result = dict(pid=args.pid, hwnd=hwnd, start_epoch=start_epoch, start_monotonic=start,
                  requested_fps=args.fps, source='Pillow ImageGrab nominated native HWND',
                  video='native-demo.mp4', encoded=False, frame_times=frames)

    def save_metadata():
        (output/'recording.json').write_text(json.dumps(result,indent=2),encoding='utf-8')

    save_metadata()
    print(json.dumps(dict(event='recording',pid=args.pid,hwnd=hwnd,width=width,height=height,output=str(output))),flush=True)
    try:
        while time.monotonic() - start < args.max_seconds and not stop_file.exists():
            due = len(frames) / args.fps
            wait = due - (time.monotonic() - start)
            if wait > 0:
                time.sleep(wait)
            stamp = time.monotonic() - start
            shot = ImageGrab.grab(window=hwnd, all_screens=True)
            name = f'frames/{len(frames):05d}.png'
            shot.save(output / name)
            frames.append(dict(file=name,time=stamp,width=shot.width,height=shot.height))
            save_metadata()
        result['stop_reason'] = 'stop_file' if stop_file.exists() else 'max_seconds'
    except Exception as exc:
        result.update(stop_reason='capture_error', error=str(exc))
        raise
    finally:
        result.update(ended_epoch=time.time(), elapsed_seconds=time.monotonic()-start,
                      frames=len(frames))
        save_metadata()
    elapsed = time.monotonic() - start
    if not frames:
        raise RuntimeError('No native frames captured')
    lines = []
    for i, frame in enumerate(frames):
        duration = (frames[i+1]['time'] if i+1<len(frames) else elapsed) - frame['time']
        lines.extend([f"file '{frame['file']}'", f'duration {max(duration,0.001):.6f}'])
    lines.append(f"file '{frames[-1]['file']}'")
    (output / 'frames.txt').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    try:
        subprocess.run([str(ffmpeg),'-hide_banner','-loglevel','error','-n','-f','concat','-safe','0',
                        '-i',str(output/'frames.txt'),'-fps_mode','vfr',
                        '-vf','pad=ceil(iw/2)*2:ceil(ih/2)*2','-c:v','libx264','-crf','20',
                        '-pix_fmt','yuv420p','-movflags','+faststart',str(output/'native-demo.mp4')],
                       check=True,creationflags=subprocess.CREATE_NO_WINDOW)
        result['encoded'] = True
    except Exception as exc:
        result['encode_error'] = str(exc)
        raise
    finally:
        save_metadata()
    print(json.dumps({k:v for k,v in result.items() if k!='frame_times'}),flush=True)


if __name__ == '__main__':
    main()
