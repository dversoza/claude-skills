"""Turn the downloaded parts into one file per story: photos as they are,
videos as best picture plus sound (exact copy, and an H.264 copy that plays anywhere)."""
import json
import os
import re
import shutil
import subprocess
import sys
from collections import defaultdict

RAW, OUT = sys.argv[1], sys.argv[2]
ORIG = os.path.join(OUT, "originais")
COMPAT = os.path.join(OUT, "videos-compativeis")
os.makedirs(ORIG, exist_ok=True)
os.makedirs(COMPAT, exist_ok=True)


def probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "stream=codec_type,codec_name,width,height:format=duration", "-of", "json", path],
        capture_output=True, text=True).stdout
    try:
        data = json.loads(out)
    except ValueError:
        return None
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    try:
        duration = round(float(data.get("format", {}).get("duration", 0)), 1)
    except ValueError:
        duration = 0.0
    return {"path": path, "duration": duration, "size": os.path.getsize(path),
            "height": int(video["height"]) if video else 0,
            "width": int(video["width"]) if video else 0,
            "vcodec": video["codec_name"] if video else None,
            "audio": bool(audio), "video": bool(video)}


parts = defaultdict(list)
wanted = {}
for name in sorted(os.listdir(RAW)):
    if "__" not in name:
        continue
    label = name.rsplit("__", 1)[0]
    # The walker may append the player's own duration: label-d12.3
    match = re.search(r"-d(\d+\.\d)$", label)
    if match:
        label = label[:match.start()]
        wanted[label] = float(match.group(1))
    parts[label].append(os.path.join(RAW, name))

report = []
for label in sorted(parts):
    files = parts[label]
    if files[0].endswith(".jpg"):
        target = os.path.join(ORIG, label + ".jpg")
        shutil.copyfile(files[0], target)
        report.append({"label": label, "kind": "photo", "file": os.path.basename(target),
                       "bytes": os.path.getsize(target)})
        continue
    infos = [i for i in (probe(f) for f in files) if i]
    if not infos:
        report.append({"label": label, "kind": "video", "error": "no readable part"})
        continue
    # Sound and picture of one story can differ by a fraction of a second.
    groups = defaultdict(list)
    anchor = None
    for info in sorted(infos, key=lambda i: i["duration"]):
        if anchor is None or info["duration"] - anchor > 0.6:
            anchor = info["duration"]
        groups[anchor].append(info)
    # The story being played has the most parts; a preloaded neighbour has fewer.
    want = wanted.get(label)
    with_video = {k: v for k, v in groups.items() if any(i["video"] for i in v)}
    all_audio = [i for i in infos if i["audio"] and not i["video"]]
    groups_all, groups = groups, (with_video or groups)
    if want is None:
        duration, group = max(groups.items(), key=lambda kv: (len(kv[1]), sum(i["size"] for i in kv[1])))
    else:
        # Prefer the group whose length equals what the player showed.
        duration, group = min(groups.items(), key=lambda kv: min(abs(i["duration"] - want) for i in kv[1]))
    near = None if want is None else min(abs(i["duration"] - want) for i in group) <= 1.0
    videos = [i for i in group if i["video"]]
    audios = [i for i in group if i["audio"] and not i["video"]]
    if not videos:
        report.append({"label": label, "kind": "video", "error": "no video part"})
        continue
    best = max(videos, key=lambda i: (i["height"], i["size"]))
    if not audios:
        # The sound part can run up to a second longer than the picture.
        audios = sorted((i for i in all_audio if abs(i["duration"] - best["duration"]) <= 1.5),
                        key=lambda i: abs(i["duration"] - best["duration"]))
    sound = audios[0] if audios else (best if best["audio"] else None)
    exact = os.path.join(ORIG, label + ".mp4")
    command = ["ffmpeg", "-v", "error", "-y", "-i", best["path"]]
    if sound and sound is not best:
        command += ["-i", sound["path"], "-map", "0:v:0", "-map", "1:a:0"]
    command += ["-c", "copy", "-movflags", "+faststart", exact]
    first = subprocess.run(command, capture_output=True, text=True)
    compat = os.path.join(COMPAT, label + ".mp4")
    second = subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", exact, "-c:v", "libx264", "-crf", "16", "-preset", "medium",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", compat],
        capture_output=True, text=True)
    check = probe(exact) if os.path.exists(exact) else None
    report.append({"label": label, "kind": "video", "file": os.path.basename(exact),
                   "seconds": duration, "size": f'{best["width"]}x{best["height"]}',
                   "codec": best["vcodec"], "sound": bool(sound),
                   "parts": len(files), "groups": len(groups), "want": want, "verified": near,
                   "exact_ok": first.returncode == 0 and bool(check and check["video"]),
                   "compat_ok": second.returncode == 0 and os.path.exists(compat),
                   "error": (first.stderr or second.stderr)[:120] or None})

with open(os.path.join(OUT, "originais", "relatorio.json"), "w") as handle:
    json.dump(report, handle, indent=1, ensure_ascii=False)
for row in report:
    print(json.dumps(row, ensure_ascii=False))
