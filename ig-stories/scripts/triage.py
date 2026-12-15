"""Sort a built batch against the archive.

  triage.py new  BUILT ARCHIVE            list stories not in the archive, write a numbered sheet
  triage.py keep BUILT ARCHIVE NEWDIR N.. copy the chosen numbers into the archive and NEWDIR

BUILT and ARCHIVE each hold originais/ and videos-compativeis/ (the layout build.py writes).
Numbers are positions in BUILT/new.txt, as shown on BUILT/sheet.jpg. Ranges work: 3-9.
"""
import filecmp
import os
import re
import shutil
import subprocess
import sys

COLS = 11
# ponytail: grey 16x16 compare; two frames that differ only in hue count as one story.
# Use a colour or perceptual hash if a real batch ever loses a story this way.
SAME = 8  # mean grey-level difference below which two thumbnails are one story


def thumb(path, video, size="16:16", raw=True):
    cmd = ["ffmpeg", "-nostdin", "-v", "error"] + (["-ss", "1"] if video else []) + ["-i", path, "-frames:v", "1"]
    if raw:
        cmd += ["-vf", f"scale={size},format=gray", "-f", "rawvideo", "-"]
    return subprocess.run(cmd, capture_output=True).stdout


def dist(a, b):
    return sum(abs(x - y) for x, y in zip(a, b)) / 256 if len(a) == len(b) == 256 else 999


def handle(name):
    m = re.match(r"^[a-z]\d+-(.+?)-\d+(-video)?\.(jpg|mp4)$", name)
    return m.group(1) if m else name


def viewable(root, name):
    """The file a person can open: the H.264 copy for a video, the original for a photo."""
    sub = "videos-compativeis" if name.endswith(".mp4") else "originais"
    return os.path.join(root, sub, name)


def media(root):
    return sorted(n for n in os.listdir(os.path.join(root, "originais")) if n.endswith((".jpg", ".mp4")))


def cmd_new(built, archive):
    seen = {}
    for name in media(archive):
        seen.setdefault(handle(name), []).append(thumb(viewable(archive, name), name.endswith(".mp4")))
    fresh, dup = [], 0
    for name in media(built):
        t = thumb(viewable(built, name), name.endswith(".mp4"))
        if min([dist(t, o) for o in seen.get(handle(name), [])] or [999]) < SAME:
            dup += 1
        else:
            fresh.append(name)
    with open(os.path.join(built, "new.txt"), "w") as out:
        out.write("\n".join(fresh))
    print(f"already saved: {dup}  new: {len(fresh)}")
    if not fresh:
        return
    tmp = os.path.join(built, "thumbs")
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    fit = "scale=150:268:force_original_aspect_ratio=decrease,pad=150:268:(ow-iw)/2:(oh-ih)/2"
    for i, name in enumerate(fresh, 1):
        video = name.endswith(".mp4")
        target = os.path.join(tmp, f"{i:03d}.jpg")
        for seek in ([["-ss", "1"], []] if video else [[]]):
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y"] + seek + ["-i", viewable(built, name),
                            "-frames:v", "1", "-vf", fit, target], capture_output=True)
            if os.path.exists(target) and os.path.getsize(target):
                break
    rows = -(-len(fresh) // COLS)
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-framerate", "1", "-i", os.path.join(tmp, "%03d.jpg"),
                    "-vf", f"tile={COLS}x{rows}:padding=3:margin=3", "-frames:v", "1", "-q:v", "4",
                    os.path.join(built, "sheet.jpg")])
    print(" ".join(f"{i}:{re.sub(r'^[a-z][0-9]+-', '', n).rsplit('.', 1)[0]}" for i, n in enumerate(fresh, 1)))
    print("sheet:", os.path.join(built, "sheet.jpg"), f"({COLS} per row)")


def cmd_keep(built, archive, newdir, picks):
    fresh = [n for n in open(os.path.join(built, "new.txt")).read().split("\n") if n]
    wanted = set()
    for p in picks:
        a, _, b = p.partition("-")
        span = range(int(a), int(b or a) + 1)
        if not span or span[0] < 1 or span[-1] > len(fresh):
            sys.exit(f"pick {p} is outside 1..{len(fresh)}; nothing copied")
        wanted.update(span)
    # Check everything first, so a refusal leaves the archive untouched.
    copies = []
    for i in sorted(wanted):
        name = fresh[i - 1]
        if not os.path.exists(viewable(built, name)):
            sys.exit(f"{name} has no viewable copy in the batch; nothing copied")
        for sub in ("originais", "videos-compativeis"):
            src, dst = os.path.join(built, sub, name), os.path.join(archive, sub, name)
            if not os.path.exists(src):
                continue
            if os.path.exists(dst) and not filecmp.cmp(src, dst, shallow=False):
                sys.exit(f"{dst} already holds a different story; rename the label and build again. Nothing copied")
            copies.append((src, dst))
        copies.append((viewable(built, name), os.path.join(newdir, name)))
    for src, dst in copies:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
    print(f"kept {len(wanted)}  archive now holds {len(media(archive))}")


if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[1] == "new":
        cmd_new(sys.argv[2], sys.argv[3])
    elif len(sys.argv) >= 6 and sys.argv[1] == "keep":
        cmd_keep(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5:])
    else:
        sys.exit(__doc__)
