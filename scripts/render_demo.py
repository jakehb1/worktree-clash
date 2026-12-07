"""Render demo.png from a real `worktree-clash --demo` run. Dev-only; needs Pillow."""
import os
import re
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
p = subprocess.run([sys.executable, "-m", "worktreeclash", "--demo"], cwd=ROOT,
                   capture_output=True, text=True)
text = re.sub(r"/tmp/\S+/app", "/tmp/worktree-clash-demo-XXXX/app", p.stdout)
os.makedirs(os.path.join(ROOT, "examples"), exist_ok=True)
with open(os.path.join(ROOT, "examples", "demo-output.txt"), "w") as f:
    f.write("$ python -m worktreeclash --demo\n" + text + "(exit %d)\n" % p.returncode)


def font(size, bold=False):
    path = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono%s.ttf" % ("-Bold" if bold else "")
    return ImageFont.truetype(path, size) if os.path.exists(path) else ImageFont.load_default()


BG, PANEL, FG, DIM = "#0d1117", "#161b22", "#e6edf3", "#8b949e"
RED, ORANGE, BLUE, GREEN, YELLOW = "#f85149", "#f0883e", "#58a6ff", "#3fb950", "#d29922"
W, PAD, LH = 1600, 56, 27
lines = ["$ python -m worktreeclash --demo"] + text.rstrip().splitlines() + ["(exit %d)" % p.returncode]
H = 200 + LH * len(lines) + 60
img = Image.new("RGB", (W, H), BG)
d = ImageDraw.Draw(img)
d.text((PAD, 34), "worktree-clash", font=font(46, True), fill=FG)
d.text((W - PAD - 330, 50), "Applied Logic · a-l.studio", font=font(22), fill=DIM)
d.text((PAD, 98), "Four agents, four worktrees. Which ones collide before you merge?",
       font=font(22), fill=DIM)
d.text((PAD, 132), "DEMO REPO: throwaway, built offline by --demo. Real git merge-tree results.",
       font=font(18, True), fill=YELLOW)
d.rounded_rectangle((PAD - 16, 172, W - PAD + 16, H - 36), 12, fill=PANEL)
y = 190
for ln in lines:
    col = FG
    if ln.startswith("$"):
        col = GREEN
    elif "[XX]" in ln or ": conflicts" in ln:
        col = RED
    elif "[!!]" in ln or "merges clean" in ln:
        col = ORANGE
    elif "[~~]" in ln or "far apart" in ln:
        col = BLUE
    elif ln.startswith("suggested") or ln.startswith("(exit"):
        col = YELLOW
    elif ln.startswith("demo repo"):
        col = DIM
    d.text((PAD + 6, y), ln, font=font(20, ln.startswith("[")), fill=col)
    y += LH
img.save(os.path.join(ROOT, "demo.png"))
print("wrote demo.png (%dx%d)" % (W, H))
