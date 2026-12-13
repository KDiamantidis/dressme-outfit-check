"""Mix the voice blocks (docs/submission/video/voice/01.mp3 ... 10.mp3) onto full-silent.mp4 -> dressme-final.mp4.

Each block starts at its scene start from timings.json (the files use the old block numbers: 03 = When + trip,
04 = About you), with 0.3 s of silence and a 0.3 s fade on both ends; block 09 is split in its pause so
"Seventy-two against forty" plays when 72 vs 40 is on screen. Voice normalised to -16 LUFS (two-pass loudnorm),
no music. Run from the repo root: python scripts/mix_voice.py (needs ffmpeg).
"""
import json, subprocess, sys, re
V = "docs/submission/video/"  # run from the repo root
T = json.load(open(V + "timings.json"))
start = {s["id"]: s["start"] for s in T["scenes"]}
end = {s["id"]: s["end"] for s in T["scenes"]}
# voice file -> scene it is spoken over (files use the old block numbers: 03 = When+trip, 04 = About you)
SCENE_OF = {"01": "01", "02": "02", "03": "04", "04": "03", "05": "05", "06": "06", "07": "07", "08": "08", "09": "09", "10": "10"}
PAD, FADE = 0.3, 0.3
dur = lambda f: float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f]).decode())
total = T["scenes"][-1]["end"]
inputs, chains, plan = [], [], []
# Block 09 is split in its pause after "one more check." (silence 6.96-7.47 s): the second half starts when the
# side-by-side 72 vs 40 is on screen (from ~151.0 s), so "Seventy-two against forty" matches the picture.
SPLIT, SECOND_AT = 7.22, 150.85
segs = []
for f, sc in sorted(SCENE_OF.items()):
    path = f"{V}voice/{f}.mp3"; d = dur(path)
    if f == "09":
        segs += [(f + "a", sc, path, 0, SPLIT, start[sc]), (f + "b", sc, path, SPLIT, d, SECOND_AT)]
    else:
        segs.append((f, sc, path, 0, d, start[sc]))
for i, (f, sc, path, a, b, at) in enumerate(segs):
    d = b - a; L = d + 2 * PAD
    assert at + L <= end[sc] + 1e-6, (f, sc, at + L, end[sc])
    plan.append((f, sc, at, at + PAD, at + PAD + d, end[sc]))
    inputs += ["-i", path]
    chains.append(f"[{i}:a]atrim={a}:{b},asetpts=PTS-STARTPTS,aresample=48000,aformat=channel_layouts=mono,adelay={int(PAD*1000)},apad=pad_dur={PAD},"
                  f"afade=t=in:st=0:d={FADE},afade=t=out:st={L-FADE:.3f}:d={FADE},adelay={int(round(at*1000))}[a{i}]")
mix = ";".join(chains) + ";" + "".join(f"[a{i}]" for i in range(len(chains))) + \
      f"amix=inputs={len(chains)}:normalize=0:duration=longest,apad=whole_dur={total}"
def run(extra, out):
    return subprocess.run(["ffmpeg", "-y", "-hide_banner", *inputs, "-filter_complex", mix + extra, *out],
                          capture_output=True, text=True)
# pass 1: measure
r = run(",loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json[out]", ["-map", "[out]", "-f", "null", "-"])
m = json.loads(re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr).group(0))
ln = (f",loudnorm=I=-16:TP=-1.5:LRA=11:linear=true:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
      f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']},aresample=48000[out]")
out = V + "dressme-final.mp4"
r = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-i", V + "full-silent.mp4", *inputs, "-filter_complex",
                    ";".join(c.replace(f"[{i}:a]", f"[{i+1}:a]") for i, c in enumerate(chains)) + ";" +
                    "".join(f"[a{i}]" for i in range(len(chains))) +
                    f"amix=inputs={len(chains)}:normalize=0:duration=longest,apad=whole_dur={total}" + ln,
                    "-map", "0:v", "-map", "[out]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", str(total),
                    "-movflags", "+faststart", out], capture_output=True, text=True)
if r.returncode: print(r.stderr[-3000:]); sys.exit(1)
print("measured before:", m["input_i"], "LUFS")
for p in plan: print("file %s -> scene %s: block %.2f, speech %.2f-%.2f, scene ends %.2f" % p)
