"""Shorten pauses longer than 0.6 s inside each voice block to 0.5 s (the TTS leaves up to 0.8 s), and cut the
silence before and after the words (the video adds 0.2 s on each side).

    python scripts/tighten_voice.py     # voice/NN.mp3 -> voice_tight/NN.wav (48 kHz mono), prints the new lengths
Run from the repo root; needs ffmpeg. The video recorder sizes every scene from these files.
"""
import re, subprocess, json
V = "docs/submission/video/"
MAX, KEEP, EDGE = 0.6, 0.5, 0.05
out = {}
for n in [f"{i:02d}" for i in range(1, 11)]:
    src = f"{V}voice/{n}.mp3"
    dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", src]))
    err = subprocess.run(["ffmpeg", "-hide_banner", "-i", src, "-af", "silencedetect=n=-35dB:d=0.1", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    st = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", err)]
    en = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", err)]
    keep, pos, last = [], 0.0, dur
    for a, b in zip(st, en):
        if a <= 0.01:
            pos = max(0.0, b - EDGE)  # lead silence: the scene padding gives the breath
        elif b >= dur - 0.01:
            last = a + EDGE  # tail silence, the same
        elif b - a > MAX:
            keep.append((pos, a + KEEP / 2)); pos = b - KEEP / 2  # leave KEEP s of the pause
    keep.append((pos, last))
    f = f"[0:a]asplit={len(keep)}" + "".join(f"[i{i}]" for i in range(len(keep))) + ";" if len(keep) > 1 else "[0:a]anull[i0];"
    f += "".join(f"[i{i}]atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS[s{i}];" for i, (a, b) in enumerate(keep))
    f += "".join(f"[s{i}]" for i in range(len(keep))) + f"concat=n={len(keep)}:v=0:a=1,aresample=48000,aformat=channel_layouts=mono[o]"
    dst = f"{V}voice_tight/{n}.wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-filter_complex", f, "-map", "[o]", dst], check=True)
    out[n] = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", dst]))
    print(n, f"{dur:.2f} -> {out[n]:.2f} s")
print("total voice", round(sum(out.values()), 2), "s; video", round(sum(out.values()) + 0.4 * len(out), 2), "s")
