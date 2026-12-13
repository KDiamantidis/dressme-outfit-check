"""Mix the voice blocks onto full-silent.mp4 -> dressme-final.mp4 (1920x1080 H.264 + AAC, voice at -16 LUFS).

The voice comes from docs/submission/video/voice_tight/NN.wav (scripts/tighten_voice.py: pauses <= 0.6 s). Every
scene lasts its voice block + 0.4 s (scripts/record_video.mjs), so each block starts 0.2 s into its scene
(timings.json) with no fades or gaps to place by hand. Loudness: two-pass loudnorm to -16 LUFS, true peak -1.5 dB.
Run from the repo root: python scripts/mix_voice.py (needs ffmpeg).
"""
import json, re, subprocess, sys

V = "docs/submission/video/"
T = json.load(open(V + "timings.json"))
total, lead = T["total_s"], T["lead_s"]
inputs, chains = [], []
for i, s in enumerate(T["scenes"]):
    at = s["planned"][0] + lead
    inputs += ["-i", f"{V}voice_tight/{s['voice']}.wav"]
    chains.append(f"[{i + 1}:a]aresample=48000,aformat=channel_layouts=mono,adelay={int(round(at * 1000))}[a{i}]")
    print(f"scene {s['id']} {s['title']:16} voice {s['voice']} at {at:7.2f} s")
mix = ";".join(chains) + ";" + "".join(f"[a{i}]" for i in range(len(chains))) + \
      f"amix=inputs={len(chains)}:normalize=0:duration=longest,apad=whole_dur={total},pan=stereo|c0=c0|c1=c0"


def ffmpeg(extra, out):
    r = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-i", V + "full-silent.mp4", *inputs,
                        "-filter_complex", mix + extra, *out], capture_output=True, text=True)
    if r.returncode:
        print(r.stderr[-3000:]); sys.exit(1)
    return r


r = ffmpeg(",loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json[out]", ["-map", "[out]", "-f", "null", "-"])
m = json.loads(re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr).group(0))
ln = (f",loudnorm=I=-16:TP=-1.5:LRA=11:linear=true:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
      f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']},aresample=48000[out]")
ffmpeg(ln, ["-map", "0:v", "-map", "[out]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-t", str(total), "-movflags", "+faststart", V + "dressme-final.mp4"])
print("voice measured before:", m["input_i"], "LUFS -> -16; wrote", V + "dressme-final.mp4", total, "s")
