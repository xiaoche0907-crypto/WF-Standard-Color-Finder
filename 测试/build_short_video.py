# -*- coding: utf-8 -*-
"""合成 V3.8.25 的 30 秒重点版视频。"""
import os
import subprocess
import wave
import imageio_ffmpeg

ROOT = r'C:\Users\admin\DoubaoWork\chats\2026-12-06\new-chat\标准色助手'
BASE = os.path.join(ROOT, '视频讲解_V3.8.25_30s')
SLIDES = os.path.join(BASE, 'slides')
VOICE = os.path.join(BASE, 'voice')
CLIPS = os.path.join(BASE, 'clips')
os.makedirs(CLIPS, exist_ok=True)
FF = imageio_ffmpeg.get_ffmpeg_exe()


def dur(path):
    with wave.open(path, 'rb') as w:
        return w.getnframes() / w.getframerate()


ids = ['01', '02', '03', '04']
clip_paths = []
for i in ids:
    slide = os.path.join(SLIDES, {
        '01': '01_cover.png', '02': '02_startup.png',
        '03': '03_category.png', '04': '04_copy.png'}[i])
    audio = os.path.join(VOICE, f'{i}.wav')
    total = dur(audio) + 1.05
    clip = os.path.join(CLIPS, f'{i}.mp4')
    vf = (f"scale=1920:1080,format=yuv420p,"
          f"fade=t=in:st=0:d=0.25,fade=t=out:st={max(0, total-0.25):.2f}:d=0.25")
    cmd = [
        FF, '-y', '-loop', '1', '-i', slide, '-i', audio,
        '-t', f'{total:.2f}', '-vf', vf,
        '-af', 'apad=pad_dur=1.05',
        '-c:v', 'libx264', '-preset', 'medium', '-crf', '20',
        '-c:a', 'aac', '-b:a', '160k', '-r', '30',
        '-movflags', '+faststart', clip,
    ]
    subprocess.run(cmd, check=True)
    clip_paths.append(clip)
    print(i, f'{total:.2f}s')

concat = os.path.join(BASE, 'concat.txt')
with open(concat, 'w', encoding='utf-8') as fh:
    for p in clip_paths:
        fh.write("file '" + p.replace('\\', '/') + "'\n")
out = os.path.join(BASE, 'WF标准色查询助手_V3.8.25_30秒版.mp4')
subprocess.run([FF, '-y', '-f', 'concat', '-safe', '0', '-i', concat,
                '-c', 'copy', '-movflags', '+faststart', out], check=True)
print(out)
