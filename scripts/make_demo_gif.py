"""Build docs/demo.gif from real command output.

Each scene runs a real command in this project, captures its stdout, and draws
the result as terminal frames. Nothing in the GIF is typed by hand: the numbers
and file paths come from the command that just ran.

Needs pillow and ffmpeg on PATH. Run:
    ./.venv/Scripts/python.exe scripts/make_demo_gif.py
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "demo.gif"
PY = sys.executable

FONT_PATH = "C:/Windows/Fonts/consola.ttf"
FONT_SIZE = 15
LINE_HEIGHT = 21
PADDING_X = 26
PADDING_TOP = 48
COLS = 118
ROWS = 20
FPS = 12
HOLD_FRAMES = 16

BG = (24, 26, 27)
BAR = (42, 45, 48)
TEXT = (222, 226, 230)
DIM = (140, 148, 156)
CMD = (126, 214, 160)
ACCENT = (243, 200, 105)

# Each scene: (command shown, argv, max output lines, lines to accent by keyword)
SCENES = [
    (
        "python -m codebase_mcp index examples/sample_repo --repo-id demo",
        ["-m", "codebase_mcp", "index", "examples/sample_repo", "--repo-id", "demo"],
        12,
    ),
    (
        "python eval/run_eval.py",
        ["eval/run_eval.py"],
        15,
    ),
    (
        "python eval/stdio_check.py",
        ["eval/stdio_check.py"],
        14,
    ),
]


def _run(argv: list[str], home: str) -> list[str]:
    env = dict(os.environ)
    env.update(
        {
            "PYTHONPATH": str(ROOT / "src"),
            "CODEBASE_MCP_HOME": home,
            "CODEBASE_MCP_ROOTS": str(ROOT),
        }
    )
    result = subprocess.run(
        [PY, *argv], cwd=ROOT, env=env, capture_output=True, text=True, timeout=300
    )
    output = result.stdout + result.stderr
    return [line.rstrip("\r") for line in output.splitlines()]


def _clip(line: str) -> str:
    line = line.replace("\t", "    ")
    return line if len(line) <= COLS else line[: COLS - 1] + "…"


def _fit(lines: list[str], limit: int) -> list[str]:
    lines = [_clip(line) for line in lines if line.strip()]
    if len(lines) <= limit:
        return lines
    return lines[: limit - 1] + ["… (output trimmed for the GIF)"]


def _color(line: str) -> tuple[int, int, int]:
    if "::" in line or "Recall@" in line or "MRR" in line:
        return ACCENT
    if line.startswith("…"):
        return DIM
    return TEXT


def _draw(rows: list[tuple[str, tuple[int, int, int]]], size: tuple[int, int]) -> Image.Image:
    image = Image.new("RGB", size, BG)
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(FONT_PATH, FONT_SIZE)
    small = ImageFont.truetype(FONT_PATH, 11)

    draw.rounded_rectangle([(0, 0), (size[0], 30)], radius=0, fill=BAR)
    for index, color in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        x = 16 + index * 18
        draw.ellipse([(x, 10), (x + 11, 21)], fill=color)
    draw.text((size[0] - 210, 9), "codebase-mcp — real output", font=small, fill=DIM)

    y = PADDING_TOP
    for text, color in rows[:ROWS]:
        draw.text((PADDING_X, y), text, font=font, fill=color)
        y += LINE_HEIGHT
    return image


def main() -> int:
    if shutil.which("ffmpeg") is None:
        print("ffmpeg is not on PATH")
        return 1

    frames_dir = Path(tempfile.mkdtemp(prefix="demo-gif-"))
    size = (
        PADDING_X * 2 + int(8.4 * COLS),
        PADDING_TOP + ROWS * LINE_HEIGHT + 18,
    )
    frames: list[Image.Image] = []

    with tempfile.TemporaryDirectory() as home:
        for display, argv, limit in SCENES:
            output = _fit(_run(argv, home), limit)
            prompt = f"$ {display}"
            rows: list[tuple[str, tuple[int, int, int]]] = []
            for end in range(2, len(prompt) + 1, 2):
                frames.append(_draw([(prompt[:end], CMD)], size))
            rows.append((prompt, CMD))
            for line in output:
                rows.append((line, _color(line)))
                frames.append(_draw(rows, size))
            frames.extend([_draw(rows, size)] * HOLD_FRAMES)

    for index, frame in enumerate(frames):
        frame.save(frames_dir / f"frame_{index:04d}.png")

    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-framerate", str(FPS),
            "-i", str(frames_dir / "frame_%04d.png"),
            "-vf", "split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer",
            "-loop", "0",
            str(OUT),
        ],
        check=True,
    )
    shutil.rmtree(frames_dir, ignore_errors=True)
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size // 1024} KB, {len(frames)} frames)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
