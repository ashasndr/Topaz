"""
    right now this uses clip_start_s, manually set to 53. a drop detection tool will be added later on
"""

import json
import pathlib
import subprocess
import tempfile
from dataclasses import dataclass

from topaz import progress
from topaz.errors import ProfileError, TopazError
from topaz.export_text import (
    DEFAULT_RANKING,
    _ordered,
    entry_context,
    global_context,
)
from topaz.media import downloads_dir, load_cache, media_key
from topaz.paths import resolve_profile
from topaz.profile import _read_toml
from topaz.template import names, render

VIDEO_KEYS = {
    "width",
    "height",
    "fps",
    "order",
    "ms_per_track",
    "ms_before_drop",
    "audio_fade_ms",
    "video_fade_ms",
    "background",
    "font",
    "elements",
    "clip_start_s",
}
ELEMENT_KEYS = {
    "text",
    "font",
    "font_size",
    "bold",
    "anchor",
    "x",
    "y",
    "color",
    "outline",
    "outline_width",
    "overflow",
    "max_width",
}

# ass numpad alignments: 7 8 9 top row, 4 5 6 middle, 1 2 3 bottom
ANCHORS = {
    "tl": 7, "tc": 8, "tr": 9,
    "ml": 4, "mc": 5, "mr": 6,
    "bl": 1, "bc": 2, "br": 3,
}


@dataclass(frozen=True)
class VideoElement:
    """
        one text field of the overla
    """
    name: str
    text: str
    font: str | None
    font_size: int
    anchor: str
    x: int
    y: int
    color: str
    outline: str
    outline_width: int
    bold: bool = False


@dataclass(frozen=True)
class VideoExport:
    path: object
    name: str
    width: int
    height: int
    fps: int
    order: str
    ms_per_track: int
    audio_fade_ms: int
    video_fade_ms: int
    background: str
    font: str
    elements: tuple
    clip_start_s: float = 0


def _hex_rgb(value):
    """
        "#rrggbb" -> (r, g, b)
    """
    if not isinstance(value, str) or len(value) != 7 or not value.startswith("#"):
        raise TopazError(f"expected a #rrggbb color, got {value!r}")
    try:
        return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))
    except ValueError:
        raise TopazError(f"expected a #rrggbb color, got {value!r}") from None


def ass_color(hex_rgb, alpha=0x00):
    """
        ass colors are &haabbggrr, so red and blue are swapped vs hex rgb
    """
    red, green, blue = _hex_rgb(hex_rgb)
    return f"&H{alpha:02X}{blue:02X}{green:02X}{red:02X}"


def relative_luminance(hex_rgb):
    """
        wcag relative luminance, used to pick the auto outline color
    """
    channels = []
    for value in _hex_rgb(hex_rgb):
        c = value / 255
        channels.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def auto_outline(hex_rgb):
    """
        light fill gets a black outline, dark fill a white one
    """
    return "#FFFFFF" if relative_luminance(hex_rgb) < 0.4 else "#000000"


def ass_time(seconds):
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{int(hours)}:{int(minutes):02d}:{seconds:05.2f}"


def _pos(anchor, x, y, width, height):
    """
        pixel position of an element: x/y are offsets from the anchored edge selected, and they are positive inward.
        (center anchors offset from the middle)
    """
    vertical, horizontal = anchor[0], anchor[1]
    if horizontal == "l":
        px = x
    elif horizontal == "r":
        px = width - x
    else:
        px = width // 2 + x
    if vertical == "t":
        py = y
    elif vertical == "b":
        py = height - y
    else:
        py = height // 2 + y
    return px, py


def _check_hex(path, value, key):
    try:
        _hex_rgb(value)
    except TopazError as exc:
        raise ProfileError(path, str(exc), key=key) from None


def _build_element(path, name, spec):
    key = f"export.video.elements.{name}"
    if not isinstance(spec, dict):
        raise ProfileError(path, "must be a table", key=key)
    unknown = set(spec) - ELEMENT_KEYS
    if unknown:
        raise ProfileError(path, f"unknown keys {sorted(unknown)}", key=key)
    for deferred in ("overflow", "max_width"):
        if deferred in spec:
            raise ProfileError(
                path, "not implemented yet (needs font metrics)",
                key=f"{key}.{deferred}",
            )
    if "text" not in spec:
        raise ProfileError(path, "is required", key=f"{key}.text")
    anchor = spec.get("anchor", "tl")
    if anchor not in ANCHORS:
        raise ProfileError(
            path, f"unknown anchor {anchor!r}, expected one of {sorted(ANCHORS)}",
            key=f"{key}.anchor",
        )
    color = spec.get("color", "#FFFFFF")
    outline = spec.get("outline", "auto")
    for label, value in (("color", color), ("outline", outline)):
        if value != "auto" and "{" not in value:
            _check_hex(path, value, f"{key}.{label}")
    bold = spec.get("bold", False)
    if not isinstance(bold, bool):
        raise ProfileError(path, "must be a bool", key=f"{key}.bold")
    return VideoElement(
        name=name,
        text=spec["text"],
        font=spec.get("font"),
        font_size=spec.get("font_size", 48),
        anchor=anchor,
        x=spec.get("x", 0),
        y=spec.get("y", 0),
        color=color,
        outline=outline,
        outline_width=spec.get("outline_width", 2),
        bold=bold,
    )


def load_video_export(name, root=None):
    """
        load the [export.video] section of an export profile, with its [export.video.elements.*] tables
    """
    path = resolve_profile(name, "exports", root)
    raw = _read_toml(path)
    video = raw.get("export", {}).get("video")
    if video is None:
        raise ProfileError(path, "has no [export.video] section")
    unknown = set(video) - VIDEO_KEYS
    if unknown:
        raise ProfileError(path, f"unknown keys {sorted(unknown)}", key="export.video")
    if "ms_before_drop" in video:
        raise ProfileError(
            path, "needs per-track media (spec section 8), not implemented yet",
            key="export.video.ms_before_drop",
        )
    order = video.get("order", "ascending")
    if order not in ("ascending", "descending"):
        raise ProfileError(
            path, f"unknown order {order!r}, expected 'ascending' or 'descending'",
            key="export.video.order",
        )
    background = video.get("background", "#000000")
    _check_hex(path, background, "export.video.background")
    elements_raw = video.get("elements")
    if not elements_raw:
        raise ProfileError(path, "is required", key="export.video.elements")
    return VideoExport(
        path=path,
        name=raw.get("name", path.stem),
        width=video.get("width", 1920),
        height=video.get("height", 1080),
        fps=video.get("fps", 30),
        order=order,
        ms_per_track=video.get("ms_per_track", 10000),
        clip_start_s=video.get("clip_start_s", 0),
        audio_fade_ms=video.get("audio_fade_ms", 500),
        video_fade_ms=video.get("video_fade_ms", 300),
        background=background,
        font=video.get("font", "Sans"),
        elements=tuple(
            _build_element(path, element_name, spec)
            for element_name, spec in elements_raw.items()
        ),
    )


def _resolve_color(value, context, key):
    """
        a color is a plain hex or a template resolving to one
    """
    if "{" in value:
        value = render(value, context, key).strip()
    _hex_rgb(value)
    return value


def _validate(export, sample_context):
    """
        check the element templates' names before any output is written
    """
    for element in export.elements:
        for label, template in (
            ("text", element.text),
            ("color", element.color),
            ("outline", element.outline),
        ):
            if "{" not in template:
                continue
            unknown = names(template) - set(sample_context)
            if unknown:
                raise TopazError(
                    f"export.video.elements.{element.name}.{label} references "
                    f"unknown name(s) {sorted(unknown)}. "
                    f"available: {sorted(sample_context)}"
                )


def build_ass(export, entries, globals_, ranking):
    """
        one styled event per element per track, timed to the track's slot
    """
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {export.width}",
        f"PlayResY: {export.height}",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
    ]
    for element in export.elements:
        lines.append(
            f"Style: {element.name},{element.font or export.font},{element.font_size},"
            f"&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,"
            f"{-1 if element.bold else 0},0,0,0,"
            f"100,100,0,0,1,{element.outline_width},0,"
            f"{ANCHORS[element.anchor]},0,0,0,1"
        )
    lines += [
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, "
        "Effect, Text",
    ]
    slot = export.ms_per_track / 1000
    for index, entry in enumerate(entries):
        context = entry_context(entry, globals_, ranking)
        start = ass_time(index * slot)
        end = ass_time((index + 1) * slot)
        for element in export.elements:
            key = f"export.video.elements.{element.name}"
            text = render(element.text, context, f"{key}.text")
            if not text.strip():
                continue
            color = _resolve_color(element.color, context, f"{key}.color")
            outline = element.outline
            if outline == "auto":
                outline = auto_outline(color)
            else:
                outline = _resolve_color(outline, context, f"{key}.outline")
            px, py = _pos(
                element.anchor, element.x, element.y, export.width, export.height
            )
            tags = f"{{\\pos({px},{py})\\1c{ass_color(color)}\\3c{ass_color(outline)}}}"
            lines.append(
                f"Dialogue: 0,{start},{end},{element.name},,0,0,0,,"
                f"{tags}{text.replace(chr(10), r'\N')}"
            )
    return "\n".join(lines) + "\n"


def _probe(path):
    """
        (has_audio, duration_s) of a downloaded song
    """
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "stream=codec_type:format=duration", "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    )
    data = json.loads(result.stdout)
    kinds = {stream.get("codec_type") for stream in data.get("streams", [])}
    if "video" not in kinds:
        raise TopazError(f"{path} has no video stream")
    return "audio" in kinds, float(data["format"]["duration"])


def _ffmpeg_command(export, output, files, ass_path):
    """
        build the whole ffmpeg argv: one clipped input per track,
        normalised, concatenated, with the ass overlay on top
    """
    slot = export.ms_per_track / 1000
    video_fade = min(export.video_fade_ms, export.ms_per_track / 2) / 1000
    audio_fade = min(export.audio_fade_ms, export.ms_per_track / 2) / 1000
    command = ["ffmpeg", "-y", "-v", "error"]
    parts = []
    labels = []
    for index, path in enumerate(files):
        has_audio, duration = _probe(path)
        if not has_audio:
            raise TopazError(f"{path.name} has no audio track")
        needed = export.clip_start_s + slot
        if duration < needed:
            raise TopazError(
                f"{path.name} is {duration:.0f}s long, needs at least "
                f"{needed:.0f}s for a {slot:.0f}s clip at {export.clip_start_s:.0f}s"
            )
        command += ["-ss", str(export.clip_start_s), "-t", str(slot), "-i", str(path)]
        video = (
            f"[{index}:v]scale={export.width}:{export.height},fps={export.fps},"
            f"setsar=1,format=yuv420p,trim=duration={slot},setpts=PTS-STARTPTS"
        )
        if video_fade:
            video += (
                f",fade=t=in:st=0:d={video_fade}"
                f",fade=t=out:st={slot - video_fade}:d={video_fade}"
            )
        parts.append(f"{video}[v{index}]")
        audio = (
            f"[{index}:a]aresample=48000,"
            f"aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"atrim=duration={slot},asetpts=PTS-STARTPTS"
        )
        if audio_fade:
            audio += (
                f",afade=t=in:st=0:d={audio_fade}"
                f",afade=t=out:st={slot - audio_fade}:d={audio_fade}"
            )
        parts.append(f"{audio}[a{index}]")
        labels.append(f"[v{index}][a{index}]")
    parts.append(f"{''.join(labels)}concat=n={len(files)}:v=1:a=1[vcat][acat]")
    parts.append(f"[vcat]ass={ass_path}[v]")
    command += [
        "-filter_complex", "; ".join(parts),
        "-map", "[v]", "-map", "[acat]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k",
        str(output),
    ]
    return command


def _run_ffmpeg(export, output, files, ass_path):
    """
        run ffmpeg, driving a progress bar from its -progress output.
        the pipe is always drained, even when the bar is off, so ffmpeg
        never blocks on a full buffer.
    """
    command = _ffmpeg_command(export, output, files, ass_path)
    total = len(files) * export.ms_per_track / 1000
    command = (
        command[:1]
        + ["-nostats", "-progress", "pipe:1", "-stats_period", "0.5"]
        + command[1:]
    )
    bar = progress.Bar("export")
    process = subprocess.Popen(command, stdout=subprocess.PIPE, text=True)
    for line in process.stdout:
        if line.startswith("out_time_us="):
            try:
                done = int(line.strip().split("=")[1]) / 1_000_000
            except ValueError:
                continue  # ffmpeg prints N/A before the first frame
            bar.update(done / total, f"{done:.0f}/{total:.0f}s")
        elif line.startswith("progress=end"):
            bar.update(1.0, f"{total:.0f}s")
    process.stdout.close()
    code = process.wait()
    bar.close()
    if code != 0:
        raise TopazError(f"ffmpeg failed with exit code {code}")


def render_video(dataset, export, output, ranking=None, title=None, subtitle=None,
                 cache=None, directory=None):
    """
        render one video: a clip of every track's downloaded song,
        concatenated in ranking order, with the ass overlay on top.

        each clip starts clip_start_s into its song and lasts
        ms_per_track; the overlay events are timed to those same slots.
        entries without downloaded media are a loud error.

        cache and directory are injectable for tests; they default to the
        real media cache and downloads dir.
    """
    if ranking is None:
        ranking = DEFAULT_RANKING
    entries = _ordered(dataset.entries)
    if not entries:
        raise TopazError("nothing to export, empty data")
    if export.order == "ascending":
        entries = entries[::-1]  # countdown: worst first
    globals_ = global_context(dataset, entries, ranking, (), title, subtitle)
    _validate(export, entry_context(entries[0], globals_, ranking))

    cache = load_cache() if cache is None else cache
    directory = downloads_dir() if directory is None else directory
    files = []
    missing = []
    for entry in entries:
        record = cache.get(media_key(entry))
        if record and (directory / record["path"]).exists():
            files.append(directory / record["path"])
        else:
            missing.append(entry.display())
    if missing:
        raise TopazError(
            "no downloaded media for: " + "; ".join(missing)
            + ". run topaz download first"
        )

    ass = build_ass(export, entries, globals_, ranking)
    with tempfile.NamedTemporaryFile(
        "w", suffix=".ass", delete=False, encoding="utf-8"
    ) as handle:
        handle.write(ass)
        ass_path = handle.name
    try:
        _run_ffmpeg(export, output, files, ass_path)
    finally:
        pathlib.Path(ass_path).unlink(missing_ok=True)
