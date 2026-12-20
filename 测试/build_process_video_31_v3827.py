# -*- coding: utf-8 -*-
"""31 秒真实过程版：贴色单 -> 点查找 -> 核对确认 -> 查测试表 -> 绿色结果 -> 复制。"""
import os, wave, subprocess
import imageio_ffmpeg

BASE = r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手\视频讲解_V3.8.27_过程版'
FRAMES = os.path.join(BASE, 'frames')
VOICE = os.path.join(BASE, 'voice2')
FF = imageio_ffmpeg.get_ffmpeg_exe()

GROUPS = [
    ('01_empty.png', 2.2, None, 2.2),
    (['02_two_lines.png', '03_all_lines.png'], 3.5, '01', 0.20),
    (['04_search_hover.png', '05_search_click.png'], 2.0, '02', 0.20),
    ('05b_confirm.png', 4.0, '03', 0.20),
    ('06_searching.png', 4.0, '04', 0.20),
    ('07_results.png', 4.6, '05', 0.20),
    (['08_select.png', '09_copy_click.png'], 5.0, '06', 0.20),
    ('10_end.png', 3.8, '07', 0.20),
]
TOTAL = sum(g[1] for g in GROUPS)

rate = 22050
channels = 1
width = 2
voice_params = {}
for i in ['01', '02', '03', '04', '05', '06', '07']:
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

with wave.open(os.path.join(BASE, 'narration_31s.wav'), 'wb') as out:
    out.setnchannels(channels); out.setsampwidth(width); out.setframerate(rate)
    out.writeframes(track)

with open(os.path.join(BASE, 'frames.txt'), 'w', encoding='utf-8') as fh:
    for fname, dur, _, _ in GROUPS:
        names = fname if isinstance(fname, list) else [fname]
        sub = dur / len(names)
        for name in names:
            fh.write(f"file '{os.path.join(FRAMES, name).replace(chr(92), '/')}'\n")
            fh.write(f'duration {sub:.3f}\n')
    last = GROUPS[-1][0]
    fh.write(f"file '{os.path.join(FRAMES, last).replace(chr(92), '/')}'\n")

out = os.path.join(BASE, 'WF标准色查询助手_V3.8.27_真实操作30秒.mp4')
cmd = [
    FF, '-y', '-f', 'concat', '-safe', '0', '-i', os.path.join(BASE, 'frames.txt'),
    '-i', os.path.join(BASE, 'narration_31s.wav'),
    '-t', f'{TOTAL:.1f}', '-vf', 'fps=30,format=yuv420p',
    '-c:v', 'libx264', '-preset', 'medium', '-crf', '20',
    '-c:a', 'aac', '-b:a', '160k', '-shortest', '-movflags', '+faststart', out,
    '-loglevel', 'error',
]
subprocess.run(cmd, check=True)
print(out, TOTAL)

