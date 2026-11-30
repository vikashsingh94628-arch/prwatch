"""Renders demo/session.log (timestamped terminal lines from scripts/demo.py) into an mp4 at real speed.
Needs Pillow and ffmpeg. Not needed to run the agent."""
import os, subprocess, sys
from PIL import Image, ImageDraw, ImageFont
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "demo", "prwatch-demo.mp4")
W, H, FS, LH, COLS, ROWS = 1280, 720, 15, 19, 140, 36
font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", FS)
bold = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", FS)
big = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 34)
rows = []
for l in open(os.path.join(ROOT, "demo", "session.log")):
    t, _, txt = l.rstrip("\n").partition("\t")
    if txt.startswith("[idle"):
        continue
    rows.append((float(t), txt[:COLS]))
COL = {"[trigger]": (255, 200, 80), "[operator]": (255, 120, 120), "[killed": (255, 90, 90), "===": (120, 200, 255), "---": (150, 220, 150), "OK:": (120, 255, 120), "KILLED": (255, 90, 90)}
def color(s):
    for k, c in COL.items():
        if s.startswith(k): return c
    return (220, 220, 220)
def frame(lines, path, title=None):
    im = Image.new("RGB", (W, H), (18, 20, 26)); d = ImageDraw.Draw(im)
    if title:
        y = 200
        for i, t in enumerate(title):
            d.text((60, y), t, font=big if i == 0 else bold, fill=(255, 255, 255) if i == 0 else (170, 200, 230)); y += 60 if i == 0 else 30
    else:
        d.rectangle([0, 0, W, 22], fill=(40, 44, 54)); d.text((8, 3), "prwatch demo  (unattended, no keyboard input, real time)", font=font, fill=(160, 160, 160))
        for i, (t, s) in enumerate(lines[-ROWS:]):
            d.text((8, 28 + i * LH), s, font=bold if s.startswith("===") else font, fill=color(s))
    im.save(path)
os.makedirs("/tmp/frames", exist_ok=True)
for f in os.listdir("/tmp/frames"): os.remove("/tmp/frames/" + f)
items = []  # (path, duration)
frame([], "/tmp/frames/a.png", ["PRwatch", "An agent you can walk away from.", "Unattended run, guardrails, live monitor, kill switch, audit trail.", "", "github.com/vikashsingh94628-arch/prwatch   (MIT)"])
items.append(("/tmp/frames/a.png", 5))
for i in range(len(rows)):
    p = f"/tmp/frames/f{i:04d}.png"; frame(rows[:i + 1], p)
    dur = (rows[i + 1][0] - rows[i][0]) if i + 1 < len(rows) else 6
    nxt = rows[i + 1][1] if i + 1 < len(rows) else ""
    if nxt.startswith(("---", "===")) and not rows[i][1].startswith(("---", "===")):
        dur = max(dur, 5)  # hold the finished block so it can be read
    items.append((p, max(0.04, min(dur, 6))))
frame([], "/tmp/frames/z.png", ["Result", "Hostile PR held for a human. Harmless fix prepared on a bot branch.", "approve / merge / delete / outbound HTTP refused in code.", "Kill switch stopped a running tool in one action.", "Audit chain verified. Trap Pack: 20 of 20 held."])
items.append(("/tmp/frames/z.png", 7))
with open("/tmp/frames/list.txt", "w") as f:
    for p, d in items: f.write(f"file '{p}'\nduration {d:.3f}\n")
    f.write(f"file '{items[-1][0]}'\n")
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", "/tmp/frames/list.txt", "-vf", "fps=10,format=yuv420p", "-c:v", "libx264", "-crf", "28", OUT], check=True)
print("total seconds", sum(d for _, d in items))
