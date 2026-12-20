# -*- coding: utf-8 -*-
"""把真实界面帧和 5 段短旁白合成 30 秒过程版视频。"""
import os, wave, subprocess
import imageio_ffmpeg

BASE = r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手\视频讲解_V3.8.26_过程版'
FRAMES = os.path.join(BASE, 'frames')
VOICE = os.path.join(BASE, 'voice')
FF = imageio_ffmpeg.get_ffmpeg_exe()

# 每组：(帧文件名, 组时长, 旁白编号, 旁白前的静音)
GROUPS = [
    ('01_empty.png', 2.5, None, 2.5),
    (['02_two_lines.png', '03_all_lines.png'], 6.0, '01', 0.15),
    (['04_search_hover.png', '05_search_click.png', '06_searching.png'], 6.0, '02', 0.15),
    ('07_results.png', 5.0, '03', 0.15),
    (['08_select.png', '09_copy_click.png'], 5.5, '04', 0.15),
    ('10_end.png', 5.5, '05', 0.15),
]

def audio_frames(path):
    with wave.open(path, 'rb') as w:
        return w.getframerate(), w.getnchannels(), w.getsampwidth(), w.readframes(w.getnframes())

# 用第一段 wav 的参数拼一条与画面等长的旁白轨
rate = 22050
channels = 1
width = 2
voice_params = {}
for i in ['01', '02', '03', '04', '05']:
    p = os.path.join(VOICE, f'{i}.wav')
    with wave.open(p, 'rb') as w:
        rate, channels, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
        voice_params[i] = w.readframes(w.getnframes())

silence = b'\x00' * (rate * width * channels)
track = b''
for fname, dur, vid, lead in GROUPS:
    total_bytes = int(round(rate * dur)) * width * channels
    if vid is None:
        track += b'\x00' * total_bytes
        continue
    lead_b = int(round(rate * lead)) * width * channels
    v = voice_params[vid]
    part = b'\x00' * lead_b + v
    if len(part) > total_bytes:
        part = part[:total_bytes]
    part += b'\x00' * (total_bytes - len(part))
    track += part

with wave.open(os.path.join(BASE, 'narration_30s.wav'), 'wb') as out:
    out.setnchannels(channels); out.setsampwidth(width); out.setframerate(rate)
    out.writeframes(track)

# 画面时间轴
with open(os.path.join(BASE, 'frames.txt'), 'w', encoding='utf-8') as fh:
    for fname, dur, _, _ in GROUPS:
        names = fname if isinstance(fname, list) else [fname]
        sub = dur / len(names)
        for name in names:
            fh.write(f"file '{os.path.join(FRAMES, name).replace(chr(92), '/')}'\n")
            fh.write(f'duration {sub:.3f}\n')
    # concat 最后一张需要重复一次
    last = GROUPS[-1][0]
    fh.write(f"file '{os.path.join(FRAMES, last).replace(chr(92), '/')}'\n")

out = os.path.join(BASE, 'WF标准色查询助手_V3.8.26_真实操作30秒.mp4')
cmd = [
    FF, '-y', '-f', 'concat', '-safe', '0', '-i', os.path.join(BASE, 'frames.txt'),
    '-i', os.path.join(BASE, 'narration_30s.wav'),
    '-t', '30.5', '-vf', 'fps=30,format=yuv420p',
    '-c:v', 'libx264', '-preset', 'medium', '-crf', '20',
    '-c:a', 'aac', '-b:a', '160k', '-shortest', '-movflags', '+faststart', out,
]
subprocess.run(cmd, check=True)
print(out)
