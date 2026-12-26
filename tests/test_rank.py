import os
import stat
from decimal import Decimal

import pytest

from topaz.dataset import Entry
from topaz.errors import TopazError
from topaz.profile import load_source
from topaz.rank import (
    build_buffer,
    mark_errors,
    parse_buffer,
    rank,
    resolve_ties,
    sort_and_place,
    strip_markers,
    tie_groups,
)


@pytest.fixture
def ranking(profiles_root):
    return load_source("ncs", root=profiles_root).ranking


def entry(title, artists=None, score=None):
    return Entry(
        fields={"Artists": artists or [title], "Title": title},
        score=None if score is None else Decimal(score),
    )


@pytest.fixture
def entries():
    return [
        entry("liar", ["CXSMPX", "SAY3AM"]),
        entry("GIME ME A SIGN", ["tonytonychopper999"]),
        entry("Another City Pop Vibe", ["harvv."]),
        entry("The Fall", ["ROY KNOX", "Ellen Louise"]),
    ]


@pytest.fixture
def fake_editor(tmp_path):
    """
        build a scripted $EDITOR. each call writes the next canned buffer and
        records that it ran.
    """

    def _make(script_body, name="editor.sh"):
        path = tmp_path / name
        path.write_text("#!/bin/sh\n" + script_body, encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IEXEC)
        return str(path)

    return _make


def test_build_buffer_shape(entries):
    assert build_buffer(entries).splitlines()[0] == "CXSMPX, SAY3AM - liar | "
    assert len(build_buffer(entries).splitlines()) == 4


def test_parse_valid_line(entries, ranking):
    text = "CXSMPX, SAY3AM - liar | 8.5/10 - great switchup\n"
    parsed = parse_buffer(text, entries[:1], ranking)
    assert parsed[0].score == Decimal("8.5")
    assert parsed[0].reasoning == "great switchup"
    assert parsed[0].error is None


def test_reasoning_may_contain_dashes(entries, ranking):
    parsed = parse_buffer(
        "CXSMPX, SAY3AM - liar | 8/10 - great - really - good\n", entries[:1], ranking
    )
    assert parsed[0].reasoning == "great - really - good"


def test_empty_reasoning_is_none(entries, ranking):
    parsed = parse_buffer("CXSMPX, SAY3AM - liar | 8/10\n", entries[:1], ranking)
    assert parsed[0].reasoning is None
    assert parsed[0].score == Decimal("8")


def test_unscored_line_is_skipped_silently(entries, ranking):
    parsed = parse_buffer("CXSMPX, SAY3AM - liar | \n", entries[:1], ranking)
    assert parsed[0].error is None
    assert not parsed[0].is_scored


@pytest.mark.parametrize(
    "tail,expected",
    [
        ("11/10 - fine", 'score "11/10" is above max_score (10)'),
        ("-1/10 - fine", 'score "-1/10" is below min_score (0)'),
        ("8.55/10 - fine", 'score "8.55/10" is not a multiple of step (0.1)'),
        ("8.5/100 - fine", 'scale "8.5/100" does not match max_score (10)'),
        ("great", 'expected "<score>/10 - <reasoning>"'),
    ],
)
def test_parse_errors(entries, ranking, tail, expected):
    parsed = parse_buffer(f"CXSMPX, SAY3AM - liar | {tail}\n", entries[:1], ranking)
    assert parsed[0].error == expected


def test_mark_errors_matches_spec_section_10_2(entries, ranking):
    text = (
        "CXSMPX, SAY3AM - liar | 8.5/10 - great switchup\n"
        "tonytonychopper999 - GIME ME A SIGN | 11/10 - fine\n"
        "harvv. - Another City Pop Vibe | great\n"
        "ROY KNOX, Ellen Louise - The Fall | 7/10 - solid but safe\n"
    )
    marked = mark_errors(parse_buffer(text, entries, ranking))
    assert marked.splitlines()[1:4] == [
        '#!! score "11/10" is above max_score (10)',
        "tonytonychopper999 - GIME ME A SIGN | 11/10 - fine",
        '#!! expected "<score>/10 - <reasoning>"',
    ]


def test_markers_are_stripped_on_reparse(entries, ranking):
    text = (
        '#!! score "11/10" is above max_score (10)\n'
        "CXSMPX, SAY3AM - liar | 8/10 - fine\n"
    )
    assert strip_markers(text) == ["CXSMPX, SAY3AM - liar | 8/10 - fine"]
    parsed = parse_buffer(text, entries[:1], ranking)
    assert len(parsed) == 1 and parsed[0].score == Decimal("8")


def test_deleted_line_realigns_by_subsequence(entries, ranking):
    """
        deleting a line shifts every later position, so alignment falls back to
        matching the display text topaz generated.
    """
    text = (
        "CXSMPX, SAY3AM - liar | 8/10 - a\n"
        "ROY KNOX, Ellen Louise - The Fall | 7/10 - b\n"
    )
    parsed = parse_buffer(text, entries, ranking)
    assert [line.entry_index for line in parsed] == [0, 3]


def test_blanked_score_keeps_positional_match(entries, ranking):
    text = (
        "CXSMPX, SAY3AM - liar | \n"
        "tonytonychopper999 - GIME ME A SIGN | 6/10 - fine\n"
        "harvv. - Another City Pop Vibe | \n"
        "ROY KNOX, Ellen Louise - The Fall | 7/10 - b\n"
    )
    parsed = parse_buffer(text, entries, ranking)
    assert [line.entry_index for line in parsed] == [0, 1, 2, 3]
    assert [line.is_scored for line in parsed] == [False, True, False, True]


def test_unmatchable_line_is_an_error(entries, ranking):
    text = "something i typed by hand | 8/10 - a\n"
    parsed = parse_buffer(text, entries, ranking)
    assert "does not match any remaining track" in parsed[0].error


def test_tie_groups_only_for_actual_ties():
    rows = [entry("a", score="9"), entry("b", score="8"), entry("c", score="8")]
    groups = tie_groups(rows)
    assert len(groups) == 1
    assert [e.fields["Title"] for e in groups[0]] == ["b", "c"]


def test_tie_prompt_reorders(ranking):
    rows = [entry("a", score="8"), entry("b", score="8"), entry("c", score="8")]
    asked = []

    def prompt(message):
        asked.append(message)
        return "3 1 2"

    out = resolve_ties(rows, ranking, prompt)
    assert [e.fields["Title"] for e in out] == ["c", "a", "b"]
    assert len(asked) == 1
    assert "3 tracks tied at 8/10" in asked[0]


def test_empty_answer_keeps_buffer_order(ranking):
    rows = [entry("a", score="8"), entry("b", score="8")]
    out = resolve_ties(rows, ranking, lambda message: "")
    assert [e.fields["Title"] for e in out] == ["a", "b"]


def test_bad_tie_answer_reprompts(ranking):
    rows = [entry("a", score="8"), entry("b", score="8")]
    answers = iter(["9 9", "nonsense", "2 1"])
    messages = []

    def prompt(message):
        messages.append(message)
        return next(answers)

    out = resolve_ties(rows, ranking, prompt)
    assert [e.fields["Title"] for e in out] == ["b", "a"]
    assert len(messages) == 3
    assert "expected each of 1-2" in messages[1]


def test_no_ties_skips_the_prompt(ranking):
    rows = [entry("a", score="8"), entry("b", score="8")]

    def prompt(message):
        raise AssertionError("should not prompt")

    out = sort_and_place(rows, ranking, no_ties=True, prompt=prompt)
    assert [e.placement for e in out] == [1, 2]


def test_placement_is_assigned_after_tie_resolution(ranking):
    rows = [entry("a", score="8"), entry("b", score="8"), entry("c", score="9")]
    out = sort_and_place(rows, ranking, prompt=lambda message: "2 1")
    assert [(e.fields["Title"], e.placement) for e in out] == [
        ("c", 1), ("b", 2), ("a", 3)
    ]


def test_rank_runs_the_editor_and_places(entries, ranking, tmp_path, fake_editor):
    editor = fake_editor(
        'awk -F"[|]" \'{ printf "%s| %d/10 - auto\\n", $1, 10 - NR }\' "$1" > "$1.x"\n'
        'mv "$1.x" "$1"\n'
    )
    out = rank(
        entries, ranking, editor=editor, no_ties=True,
        path=tmp_path / "buffer.txt",
    )
    assert [e.placement for e in out] == [1, 2, 3, 4]
    assert [str(e.score) for e in out] == ["9", "8", "7", "6"]
    assert out[0].reasoning == "auto"


def test_editor_reopens_until_the_buffer_parses(entries, ranking, tmp_path, fake_editor):
    """
        a bad score marks the line and reopens; the second pass fixes it.
    """
    counter = tmp_path / "runs"
    editor = fake_editor(
        f'n=$(cat {counter} 2>/dev/null || echo 0); n=$((n+1)); echo $n > {counter}\n'
        'if [ "$n" = "1" ]; then score=11; else score=8; fi\n'
        'awk -F"[|]" -v s="$score" \'{ printf "%s| %s/10 - auto\\n", $1, s }\' "$1" > "$1.x"\n'
        'mv "$1.x" "$1"\n'
    )
    out = rank(
        entries, ranking, editor=editor, no_ties=True,
        path=tmp_path / "buffer.txt",
    )
    assert counter.read_text().strip() == "2"
    assert all(str(e.score) == "8" for e in out)


def test_unchanged_buffer_with_errors_aborts(entries, ranking, tmp_path, fake_editor):
    editor = fake_editor('exit 0\n')  # saves nothing
    path = tmp_path / "buffer.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("CXSMPX, SAY3AM - liar | 11/10 - nope\n", encoding="utf-8")
    with pytest.raises(TopazError, match="was not changed"):
        rank(entries[:1], ranking, editor=editor, recover=True, path=path)


def test_editor_failure_is_reported(entries, ranking, tmp_path, fake_editor):
    with pytest.raises(TopazError, match="exited with status 3"):
        rank(entries, ranking, editor=fake_editor("exit 3\n"),
             path=tmp_path / "buffer.txt")


def test_missing_editor_is_reported(entries, ranking, tmp_path):
    with pytest.raises(TopazError, match="not found"):
        rank(entries, ranking, editor="/nonexistent/editor",
             path=tmp_path / "buffer.txt")


def test_recover_requires_an_existing_buffer(entries, ranking, tmp_path):
    with pytest.raises(TopazError, match="nothing to recover"):
        rank(entries, ranking, editor="true", recover=True,
             path=tmp_path / "missing.txt")


def test_recover_resumes_the_saved_buffer(entries, ranking, tmp_path, fake_editor):
    path = tmp_path / "buffer.txt"
    path.write_text(
        "CXSMPX, SAY3AM - liar | 9/10 - kept\n"
        "tonytonychopper999 - GIME ME A SIGN | 6/10 - also kept\n",
        encoding="utf-8",
    )
    out = rank(entries, ranking, editor=fake_editor("exit 0\n"), recover=True,
               no_ties=True, path=path)
    assert [(e.fields["Title"], str(e.score)) for e in out] == [
        ("liar", "9"), ("GIME ME A SIGN", "6")
    ]


def test_no_scored_lines_is_an_error(entries, ranking, tmp_path, fake_editor):
    with pytest.raises(TopazError, match="no scored lines"):
        rank(entries, ranking, editor=fake_editor("exit 0\n"),
             path=tmp_path / "buffer.txt")
