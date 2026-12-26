#!/usr/bin/env python3
"""
    standalone for now, uses libass to render stuff
"""

import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent
BACKGROUND = ROOT / "tests" / "fixtures" / "Au5 & Last Heroes - Lush (feat. Holly Drummond) ｜ Dubstep ｜ NCS - Copyright Free Music [0FWsl37Mcak].webm"

START_TIME = 34
DURATION = 12
FADE_MS = 800
FADE_LENGTH = 1

# name, fontsize, color, border, border width, alignment (8 tc 2 bc), margin, bold
STYLES = [
    ("title", 72, "#FFE600", "#000000", 5, 8, 100, True),
    ("subtitle", 44, "#41FFFC", "#000000", 3, 8, 230, False),
    ("line", 40, "#FFFFFF", "#000000", 3, 2, 80, False),
]

# text, style name, start in seconds
fields = [
    ("Au5 - Lush", "title", 0.4),
    ("Dead Au5 ??? no!!!!! ", "subtitle", 4),
    ("[9.6/10]", "line", 0.4),
]


def ass_color(hex_rgb, alpha=0x00):
    """
        ass colors are &haabbggrr
    """
    red, green, blue = (int(hex_rgb[i:i + 2], 16) for i in (1, 3, 5))
    return f"&H{alpha:02X}{blue:02X}{green:02X}{red:02X}"


def ass_time(seconds):
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{int(hours)}:{int(minutes):02d}:{seconds:05.2f}"


def video_size(path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True,
    )
    width, height = result.stdout.strip().split(",")
    return int(width), int(height)


def build_ass(width, height):
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
    ]
    for name, size, color, border, border_width, align, margin, bold in STYLES:
        lines.append(
            f"Style: {name},Sans,{size},{ass_color(color)},{ass_color(color)},"
            f"{ass_color(border)},&H00000000,{-1 if bold else 0},0,0,0,"
            f"100,100,0,0,1,{border_width},0,{align},0,0,{margin},1"
        )
    lines += [
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, "
        "Effect, Text",
    ]
    for text, style, start in fields:
        lines.append(
            f"Dialogue: 0,{ass_time(start)},{ass_time(DURATION)},{style},,"
            f"0,0,0,,{{\\fad({FADE_MS},0)}}{text}"
        )
    return "\n".join(lines) + "\n"


def main():
    if not BACKGROUND.is_file():
        return 1
    output = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "a.mp4")
    width, height = video_size(BACKGROUND)
    ass_path = output.with_suffix(".ass")
    ass_path.write_text(build_ass(width, height), encoding="utf-8")
    # fade the whole frame, text included, so the clip starts and ends on black
    filters = (
        f"ass={ass_path},"
        f"fade=t=in:st=0:d={FADE_LENGTH},"
        f"fade=t=out:st={DURATION - FADE_LENGTH}:d={FADE_LENGTH}"
    )
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", str(START_TIME),
         "-t", str(DURATION), "-i", str(BACKGROUND),
         "-vf", filters, "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "23", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", str(output)],
        check=True,
    )
    print(f"wrote {output} and {ass_path}")


if __name__ == "__main__":
    main()
