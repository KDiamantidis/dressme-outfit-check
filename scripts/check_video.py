"""Check the final video: format, loudness, frozen picture, silence, and one frame per scene.

    python scripts/check_video.py [video] [frames_dir]

Reports every frozen stretch (freezedetect, -60 dB, 1.5 s) and every silent stretch (silencedetect, -50 dB) over
1.5 s, and the silent gaps over 0.6 s; exits 1 if there is a frozen or silent stretch over 1.5 s. Writes one frame
per scene, taken while its key words are spoken (times from the scene start, from timings.json), to frames_dir.
"""
import json, os, re, subprocess, sys

V = "docs/submission/video/"
video = sys.argv[1] if len(sys.argv) > 1 else V + "dressme-final.mp4"
frames = sys.argv[2] if len(sys.argv) > 2 else V + "frames/"
T = json.load(open(V + "timings.json"))
# scene id -> (seconds into the scene, what must be on screen then)
CUES = {
    "01": (3.0, "the start of the page (hero)"),
    "02": (11.4, "Work-Work picked, city Trondheim"),
    "03": (2.5, "About you: Menswear and 25-34 picked"),
    "04": (5.6, "Bakklandet picked, Walk"),
    "05": (10.3, "tonight's outfit: hoodie, black jeans, white sneakers"),
    "06": (8.0, "the research steps"),
    "07": (0.6, "72, the verdict"),
    "08": (5.0, "11 min walking home at 03:00, feels like -11 C"),
    "09": (8.3, "72 vs 40 side by side, VOG CLUB, the black V-neck change"),
    "10": (5.0, "the start of the page again"),
}


def run(args):
    return subprocess.run(args, capture_output=True, text=True)


fmt = json.loads(run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,width,height,r_frame_rate,sample_rate,channels:format=duration",
                      "-of", "json", video]).stdout)
dur = float(fmt["format"]["duration"])
print("streams:", [{k: v for k, v in s.items()} for s in fmt["streams"]])
print(f"length: {dur:.2f} s ({int(dur // 60)}:{dur % 60:05.2f})")

r = run(["ffmpeg", "-hide_banner", "-nostats", "-i", video, "-vf", "freezedetect=n=-60dB:d=1.5", "-af", "ebur128=peak=true,silencedetect=n=-50dB:d=0.6",
         "-f", "null", "-"]).stderr
freezes = re.findall(r"freeze_start: ([\d.]+).*?freeze_duration: ([\d.]+)", r, re.S)
silences = re.findall(r"silence_start: ([\d.]+).*?silence_duration: ([\d.]+)", r, re.S)
loud = re.findall(r"I:\s+(-?[\d.]+) LUFS", r)
peak = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", r)
print("integrated loudness:", loud[-1] if loud else "?", "LUFS; true peak:", peak[-1] if peak else "?", "dBFS")
bad = 0
for s, d in freezes:
    print(f"FROZEN  {float(s):7.2f} s for {float(d):.2f} s"); bad += 1
if not freezes:
    print("frozen stretches over 1.5 s: none")
for s, d in silences:
    s, d = float(s), float(d)
    if s + d >= dur - 0.05 and d < 1.5:
        continue  # the last breath at the end of the video
    tag = "SILENT " if d > 1.5 else "gap    "
    bad += d > 1.5
    print(f"{tag} {s:7.2f} s for {d:.2f} s")
if not [1 for s, d in silences if float(d) > 0.6]:
    print("silent gaps over 0.6 s: none")

os.makedirs(frames, exist_ok=True)
for sc in T["scenes"]:
    t, what = CUES[sc["id"]]
    at = sc["planned"][0] + t
    out = f"{frames}{sc['id']}-{sc['title']}.png"
    run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{at:.2f}", "-i", video, "-frames:v", "1", "-vf", "scale=960:-1", out])
    print(f"frame {sc['id']} at {at:6.2f} s: {what} -> {out}")
sys.exit(1 if bad else 0)
