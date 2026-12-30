import pathlib

import pytest

from topaz import export_video
from topaz.dataset import Dataset, Entry
from topaz.errors import ProfileError, TopazError
from topaz.export_video import VideoExport, load_video_export, render_video
from topaz.media import media_key

VIDEO_TOML = """
[export.video]
width = 320
height = 180

[export.video.elements.Title]
text = "{Title}"
"""


def write_video_profile(write_profile, body=VIDEO_TOML, name="vid.toml"):
    write_profile(body, name=name, kind="exports")


def test_video_profile_loads_with_defaults(write_profile, tmp_path):
    write_video_profile(write_profile)
    export = load_video_export("vid", root=tmp_path)
    assert isinstance(export, VideoExport)
    assert export.width == 320
    assert export.ms_per_track == 10000
    assert export.clip_start_s == 0
    assert export.order == "ascending"
    assert export.background == "#000000"
    assert export.elements[0].text == "{Title}"


def test_ms_before_drop_is_not_implemented_yet(write_profile, tmp_path):
    write_video_profile(write_profile, VIDEO_TOML.replace(
        "height = 180", "height = 180\nms_before_drop = 3000"))
    with pytest.raises(ProfileError, match="ms_before_drop"):
        load_video_export("vid", root=tmp_path)


def test_overflow_is_not_implemented_yet(write_profile, tmp_path):
    write_video_profile(write_profile, VIDEO_TOML.replace(
        'text = "{Title}"', 'text = "{Title}"\noverflow = "shrink"'))
    with pytest.raises(ProfileError, match="overflow"):
        load_video_export("vid", root=tmp_path)


def dataset_with(*titles):
    return Dataset(entries=[
        Entry(fields={"Artists": "A", "Title": title}, placement=index)
        for index, title in enumerate(titles, 1)
    ])


def cached_files(tmp_path, dataset, names):
    """
        fabricate downloaded files and the cache records pointing at them
    """
    cache = {}
    for entry, name in zip(dataset.entries, names):
        (tmp_path / name).write_bytes(b"")
        cache[media_key(entry)] = {"youtube_id": name, "path": name}
    return cache


def test_render_video_without_media_is_a_loud_error(tmp_path):
    export = VideoExport(
        path=None, name="v", width=320, height=180, fps=30, order="ascending",
        ms_per_track=10000, audio_fade_ms=500, video_fade_ms=300,
        background="#000000", font="Sans", elements=(),
    )
    with pytest.raises(TopazError, match="no downloaded media for: A - liar"):
        render_video(dataset_with("liar"), export, tmp_path / "out.mp4",
                     cache={}, directory=tmp_path)


def test_render_video_concatenates_in_ranking_order(monkeypatch, tmp_path):
    export = VideoExport(
        path=None, name="v", width=320, height=180, fps=30, order="ascending",
        ms_per_track=10000, audio_fade_ms=500, video_fade_ms=300,
        background="#000000", font="Sans", elements=(),
    )
    dataset = dataset_with("liar", "six stars")
    cache = cached_files(tmp_path, dataset, ["one.webm", "two.webm"])

    rendered = []
    monkeypatch.setattr(export_video, "_run_ffmpeg",
                        lambda export, output, files, ass_path: rendered.append(files))

    # ascending = countdown: worst first, so placement 2 comes first
    render_video(dataset, export, tmp_path / "out.mp4", cache=cache, directory=tmp_path)
    assert [p.name for p in rendered[0]] == ["two.webm", "one.webm"]

    export = VideoExport(
        path=None, name="v", width=320, height=180, fps=30, order="descending",
        ms_per_track=10000, audio_fade_ms=500, video_fade_ms=300,
        background="#000000", font="Sans", elements=(),
    )
    render_video(dataset, export, tmp_path / "out.mp4", cache=cache, directory=tmp_path)
    assert [p.name for p in rendered[1]] == ["one.webm", "two.webm"]


def make_export(**overrides):
    params = dict(
        path=None, name="v", width=320, height=180, fps=30, order="descending",
        ms_per_track=15000, audio_fade_ms=500, video_fade_ms=300,
        background="#000000", font="Sans", elements=(),
    )
    params.update(overrides)
    return VideoExport(**params)


def test_ffmpeg_command_clips_at_start_for_slot_length(monkeypatch, tmp_path):
    monkeypatch.setattr(export_video, "_probe", lambda path: (True, 200.0))
    export = make_export(clip_start_s=53)
    command = export_video._ffmpeg_command(
        export, tmp_path / "out.mp4", [tmp_path / "a.webm"], "/tmp/x.ass"
    )
    assert command[command.index("-ss") + 1] == "53"
    assert command[command.index("-t") + 1] == "15.0"
    graph = command[command.index("-filter_complex") + 1]
    assert "trim=duration=15.0" in graph
    assert "ass=/tmp/x.ass" in graph


def test_track_shorter_than_the_clip_window_is_a_loud_error(monkeypatch, tmp_path):
    monkeypatch.setattr(export_video, "_probe", lambda path: (True, 60.0))
    export = make_export(clip_start_s=53)
    with pytest.raises(TopazError, match="needs at least 68s"):
        export_video._ffmpeg_command(
            export, tmp_path / "out.mp4", [tmp_path / "a.webm"], "/tmp/x.ass"
        )


def test_fades_come_from_the_config(monkeypatch, tmp_path):
    monkeypatch.setattr(export_video, "_probe", lambda path: (True, 200.0))
    export = make_export(clip_start_s=53, video_fade_ms=1000, audio_fade_ms=500)
    command = export_video._ffmpeg_command(
        export, tmp_path / "out.mp4", [tmp_path / "a.webm"], "/tmp/x.ass"
    )
    graph = command[command.index("-filter_complex") + 1]
    assert "fade=t=in:st=0:d=1.0" in graph
    assert "fade=t=out:st=14.0:d=1.0" in graph
    assert "afade=t=in:st=0:d=0.5" in graph
    assert "afade=t=out:st=14.5:d=0.5" in graph


def test_zero_fades_add_no_filters(monkeypatch, tmp_path):
    monkeypatch.setattr(export_video, "_probe", lambda path: (True, 200.0))
    export = make_export(video_fade_ms=0, audio_fade_ms=0)
    command = export_video._ffmpeg_command(
        export, tmp_path / "out.mp4", [tmp_path / "a.webm"], "/tmp/x.ass"
    )
    graph = command[command.index("-filter_complex") + 1]
    assert ",fade=" not in graph
    assert ",afade=" not in graph


def test_overlay_events_align_with_the_clips(monkeypatch, tmp_path):
    element = export_video.VideoElement(
        name="Title", text="{Title}", font=None, font_size=48, anchor="tl",
        x=0, y=0, color="#FFFFFF", outline="auto", outline_width=2,
    )
    export = make_export(elements=(element,))
    dataset = dataset_with("liar", "six stars")
    cache = cached_files(tmp_path, dataset, ["one.webm", "two.webm"])

    captured = {}

    def fake_run(export, output, files, ass_path):
        captured["ass"] = pathlib.Path(ass_path).read_text(encoding="utf-8")

    monkeypatch.setattr(export_video, "_run_ffmpeg", fake_run)
    render_video(dataset, export, tmp_path / "out.mp4", cache=cache, directory=tmp_path)

    ass = captured["ass"]
    assert "Dialogue: 0,0:00:00.00,0:00:15.00,Title" in ass
    assert "Dialogue: 0,0:00:15.00,0:00:30.00,Title" in ass
    assert "liar" in ass and "six stars" in ass


def test_ncs_vid_template_loads(profiles_root):
    export = load_video_export("ncs-vid-tests", root=profiles_root)
    assert export.clip_start_s == 53
    assert export.ms_per_track == 15000
    assert export.video_fade_ms == 1000
    assert export.audio_fade_ms == 1000
    assert len(export.elements) == 5
    assert export.font == "Sans"
    by_name = {element.name: element for element in export.elements}
    assert by_name["Placement"].bold is True
    assert by_name["Score"].bold is True
    assert by_name["Title"].bold is False


def test_run_ffmpeg_reads_progress_and_checks_the_exit_code(monkeypatch, tmp_path):
    import io

    commands = []

    class fake_process:
        def __init__(self, command, **kwargs):
            commands.append(command)
            self.stdout = io.StringIO(
                "out_time_us=7500000\nout_time_us=N/A\nprogress=end\n"
            )

        def wait(self):
            return 0

    fractions = []

    class recorder:
        active = True

        def __init__(self, label):
            pass

        def update(self, fraction, note=""):
            fractions.append(fraction)

        def close(self):
            pass

    monkeypatch.setattr(export_video.subprocess, "Popen", fake_process)
    monkeypatch.setattr(export_video, "_ffmpeg_command", lambda *args: ["ffmpeg", "-i", "x"])
    monkeypatch.setattr(export_video.progress, "Bar", recorder)

    # two files x 15s = 30s total, so 7.5s done is a quarter
    export_video._run_ffmpeg(make_export(), tmp_path / "out.mp4",
                             [tmp_path / "a.webm", tmp_path / "b.webm"], "/tmp/x.ass")
    assert "-progress" in commands[0]
    assert fractions == [0.25, 1.0]


def test_run_ffmpeg_failure_is_a_loud_error(monkeypatch, tmp_path):
    import io

    class fake_process:
        def __init__(self, command, **kwargs):
            self.stdout = io.StringIO("")

        def wait(self):
            return 1

    class recorder:
        active = False

        def __init__(self, label):
            pass

        def update(self, fraction, note=""):
            pass

        def close(self):
            pass

    monkeypatch.setattr(export_video.subprocess, "Popen", fake_process)
    monkeypatch.setattr(export_video, "_ffmpeg_command", lambda *args: ["ffmpeg"])
    monkeypatch.setattr(export_video.progress, "Bar", recorder)

    with pytest.raises(TopazError, match="ffmpeg failed"):
        export_video._run_ffmpeg(make_export(), tmp_path / "out.mp4",
                                 [tmp_path / "a.webm"], "/tmp/x.ass")


def test_bold_key_parses(write_profile, tmp_path):
    write_video_profile(write_profile, VIDEO_TOML.replace(
        'text = "{Title}"', 'text = "{Title}"\nbold = true'))
    export = load_video_export("vid", root=tmp_path)
    assert export.elements[0].bold is True


def test_bold_must_be_a_bool(write_profile, tmp_path):
    write_video_profile(write_profile, VIDEO_TOML.replace(
        'text = "{Title}"', 'text = "{Title}"\nbold = "yes"'))
    with pytest.raises(ProfileError, match="bold"):
        load_video_export("vid", root=tmp_path)


def test_bold_reaches_the_ass_style():
    from topaz.export_text import DEFAULT_RANKING, global_context

    def style_bold_field(bold):
        element = export_video.VideoElement(
            name="Title", text="{Title}", font=None, font_size=48, anchor="tl",
            x=0, y=0, color="#FFFFFF", outline="auto", outline_width=2,
            bold=bold,
        )
        export = make_export(elements=(element,))
        dataset = dataset_with("liar")
        globals_ = global_context(dataset, dataset.entries, DEFAULT_RANKING, (), None, None)
        ass = export_video.build_ass(export, dataset.entries, globals_, DEFAULT_RANKING)
        style = next(line for line in ass.splitlines() if line.startswith("Style:"))
        # fields: name, font, size, primary, secondary, outline, back, bold, ...
        return style.split(",")[7]

    assert style_bold_field(True) == "-1"
    assert style_bold_field(False) == "0"
