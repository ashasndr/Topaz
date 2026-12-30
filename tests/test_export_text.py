from decimal import Decimal

import pytest

from topaz.dataset import Dataset, Entry
from topaz.errors import TopazError
from topaz.export_text import compute_aggregate, render_text
from topaz.profile import Aggregate, load_export, load_source


@pytest.fixture
def ranking(profiles_root):
    return load_source("ncs", root=profiles_root).ranking


def make_dataset(rows):
    """
        rows of (artists, title, score, reasoning, brand, emoji).
    """
    entries = []
    for placement, (artists, title, score, reasoning, brand, emoji) in enumerate(rows, 1):
        entries.append(
            Entry(
                fields={
                    "Artists": artists,
                    "Title": title,
                    "Brand": brand,
                    "Emoji": emoji,
                    "BrandEmoji": ":internetsounds:" if brand == "I" else "",
                },
                score=Decimal(score),
                reasoning=reasoning,
                placement=placement,
            )
        )
    return Dataset(
        entries=entries,
        columns=("Artists", "Title", "Brand", "Emoji", "BrandEmoji"),
        source_name="NCS",
    )


@pytest.fixture
def dataset():
    return make_dataset([
        (["CXSMPX", "SAY3AM"], "liar", "9", "album of the year", "N", ":GreenCircle:"),
        (["Amilo"], "Six Stars", "8.5", "", "N", ":PurpleCircle:"),
        (["harvv."], "Another City Pop Vibe", "8", "great switchup", "I", ":PurpleCircle:"),
        (["Julian"], "UNDERGROUND", "7", "solid but safe", "N", ":WhiteCircle:"),
        (["c8o"], "wasting days", "3", "skip", "N", ":GreenCircle:"),
    ])


def test_golden_emoji_export(dataset, ranking, profiles_root):
    export = load_export("ncs-emoji", root=profiles_root)
    out = render_text(dataset, export, ranking, title="December 2026", subtitle="my picks")
    assert out == "\n".join([
        "# Ranking NCS December 2026",
        "-# my picks",
        "-=-=-= :heart: =-=-=-",
        "1. :GreenCircle: **CXSMPX, SAY3AM - liar** | 9/10 - album of the year",
        "2. :PurpleCircle: **Amilo - Six Stars** | 8.5/10 - no reasoning",
        "3. :PurpleCircle::internetsounds: **harvv. - Another City Pop Vibe** | 8/10 - great switchup",
        "-=-=-= :+1: =-=-=-",
        "4. :WhiteCircle: **Julian - UNDERGROUND** | 7/10 - solid but safe",
        "-=-=-= :-1: =-=-=-",
        "5. :GreenCircle: **c8o - wasting days** | 3/10 - skip",
        "### Average score: 7.1/10",
    ])


def test_golden_plain_export(dataset, ranking, profiles_root):
    export = load_export("ncs-plain", root=profiles_root)
    out = render_text(dataset, export, ranking, title="December 2026")
    assert out.splitlines()[0] == "# Ranking NCS December 2026"
    assert ":GreenCircle:" not in out
    assert "1. **CXSMPX, SAY3AM - liar** | 9/10 - album of the year" in out


def test_subtitle_line_is_dropped_when_absent(dataset, ranking, profiles_root):
    export = load_export("ncs-emoji", root=profiles_root)
    out = render_text(dataset, export, ranking, title="August 2015")
    assert "-#" not in out
    assert out.startswith("# Ranking NCS August 2015\n")


def test_subtitle_line_renders_when_given(dataset, ranking, profiles_root):
    export = load_export("ncs-emoji", root=profiles_root)
    out = render_text(dataset, export, ranking, title="August 2015", subtitle="bis")
    assert "\n-# bis\n" in out


def test_separator_emitted_once_per_band(dataset, ranking, profiles_root):
    """
        consecutive entries in the same band get one header, not one each.
    """
    export = load_export("ncs-emoji", root=profiles_root)
    out = render_text(dataset, export, ranking)
    assert out.count("-=-=-= :heart: =-=-=-") == 1
    assert out.count("=-=-=-") == 3  # three bands represented


def test_no_separators_without_a_ranking(dataset, profiles_root):
    export = load_export("ncs-emoji", root=profiles_root)
    out = render_text(dataset, export, None, warn=False)
    assert "=-=-=-" not in out


def test_empty_reasoning_becomes_no_reasoning(dataset, ranking, profiles_root):
    export = load_export("ncs-emoji", root=profiles_root)
    assert "8.5/10 - no reasoning" in render_text(dataset, export, ranking)


def test_entries_render_in_placement_order(ranking, profiles_root):
    dataset = make_dataset([
        (["b"], "second", "5", "x", "N", ""),
        (["a"], "first", "9", "x", "N", ""),
    ])
    dataset.entries[0].placement = 2
    dataset.entries[1].placement = 1
    export = load_export("ncs-plain", root=profiles_root)
    out = render_text(dataset, export, ranking)
    assert out.index("first") < out.index("second")


def test_empty_dataset_is_an_error(ranking, profiles_root):
    export = load_export("ncs-plain", root=profiles_root)
    with pytest.raises(TopazError, match="nothing to export"):
        render_text(Dataset(), export, ranking)


def test_unknown_name_fails_before_output(dataset, ranking, write_profile, tmp_path):
    write_profile('[export.text]\nformat = "{Nope}"\n', name="bad.toml", kind="exports")
    export = load_export("bad", root=tmp_path)
    with pytest.raises(TopazError, match=r"export.text.format references unknown name"):
        render_text(dataset, export, ranking)


def test_aggregates_in_append(dataset, ranking, profiles_root):
    export = load_export("ncs-split", root=profiles_root)
    out = render_text(dataset, export, ranking, title="December 2026")
    # main: 9, 8.5, 7, 3 -> 6.875 -> 6.9   IS: 8 -> 8.0
    assert out.splitlines()[-1] == (
        "### Averages: 6.9 (main), 8.0 (IS, 1 tracks), 7.1 (combined)"
    )


def test_aggregate_stats(dataset):
    def stat(kind, where=None):
        return compute_aggregate(
            dataset.entries, Aggregate("a", kind, "Score", where or {})
        )

    assert stat("count") == 5
    assert stat("min") == Decimal("3")
    assert stat("max") == Decimal("9")
    assert stat("sum") == Decimal("35.5")
    assert stat("median") == Decimal("8")
    assert stat("mean") == Decimal("35.5") / 5


def test_aggregate_where_is_anded(dataset):
    assert compute_aggregate(
        dataset.entries, Aggregate("a", "count", "Score", {"Brand": "N"})
    ) == 4
    assert compute_aggregate(
        dataset.entries,
        Aggregate("a", "count", "Score", {"Brand": "N", "Emoji": ":GreenCircle:"}),
    ) == 2


def test_aggregate_matching_nothing_is_an_error(dataset):
    with pytest.raises(TopazError, match="matched no entries"):
        compute_aggregate(
            dataset.entries, Aggregate("a", "mean", "Score", {"Brand": "ZZZ"})
        )


def test_aggregate_over_non_numeric_field_is_an_error(dataset):
    with pytest.raises(TopazError, match="needs numbers"):
        compute_aggregate(dataset.entries, Aggregate("a", "mean", "Title", {}))


def test_band_prepend_and_append(dataset, ranking, write_profile, tmp_path):
    write_profile(
        '[export.text]\nformat = "{Placement}"\n'
        'band_separator = "== {band} =="\n'
        '[export.text.prepend]\nband = "<start {band}>"\n'
        '[export.text.append]\nband = "<end {band}>"\n',
        name="bands.toml",
        kind="exports",
    )
    export = load_export("bands", root=tmp_path)
    out = render_text(dataset, export, ranking).splitlines()
    assert out[:3] == ["== :heart: ==", "<start :heart:>", "1"]
    assert out[-1] == "<end :-1:>"
    assert out.count("<start :heart:>") == 1
