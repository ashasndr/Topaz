import pytest

from topaz import cli
from topaz.cli import CLIPBOARD, STDOUT, build_parser, pair_exports
from topaz.errors import TopazError


def order_for(argv):
    args = build_parser().parse_args(argv)
    return getattr(args, "io_order", None)


def test_clipboard_target_before_export(profiles_root):
    """
        the common `-cC -p ncs -x emoji` shape: -C precedes -x.
    """
    pairs = pair_exports(order_for(["rank", "-cC", "-p", "ncs", "-x", "ncs-emoji"]))
    assert pairs == [("ncs-emoji", [CLIPBOARD])]


def test_exports_pair_in_declaration_order():
    pairs = pair_exports(order_for([
        "rank", "-p", "ncs",
        "-x", "ncs-emoji", "-F", "a.md",
        "-x", "ncs-plain", "-F", "b.md",
    ]))
    assert pairs == [("ncs-emoji", ["a.md"]), ("ncs-plain", ["b.md"])]


def test_mixed_file_and_clipboard_targets():
    pairs = pair_exports(order_for([
        "rank", "-p", "ncs", "-x", "a", "-F", "a.md", "-x", "b", "-C",
    ]))
    assert pairs == [("a", ["a.md"]), ("b", [CLIPBOARD])]


def test_one_export_several_targets():
    """
        the reported shape: one profile, clipboard and file at once.
    """
    pairs = pair_exports(order_for([
        "rank", "-p", "ncs", "-x", "ncs-emoji", "-C", "-F", "thing.txt",
    ]))
    assert pairs == [("ncs-emoji", [CLIPBOARD, "thing.txt"])]


def test_one_export_two_files():
    pairs = pair_exports(order_for([
        "export", "-d", "x.csv", "-x", "a", "-F", "1.md", "-F", "2.md",
    ]))
    assert pairs == [("a", ["1.md", "2.md"])]


def test_video_out_pairs_like_a_file_target():
    pairs = pair_exports(order_for([
        "export", "-d", "x.csv", "-x", "a", "-V", "out.mp4",
    ]))
    assert pairs == [("a", ["out.mp4"])]


def test_targets_after_each_export_stay_with_it():
    pairs = pair_exports(order_for([
        "export", "-d", "x.csv",
        "-x", "a", "-F", "1.md", "-F", "2.md",
        "-x", "b", "-F", "3.md",
    ]))
    assert pairs == [("a", ["1.md", "2.md"]), ("b", ["3.md"])]


def test_leading_targets_fill_then_join_the_first_export():
    pairs = pair_exports(order_for([
        "export", "-d", "x.csv", "-C", "-C", "-x", "a", "-F", "1.md",
    ]))
    assert pairs == [("a", [CLIPBOARD, CLIPBOARD, "1.md"])]


def test_leading_targets_spread_over_targetless_exports():
    pairs = pair_exports(order_for([
        "export", "-d", "x.csv", "-C", "-F", "1.md", "-x", "a", "-x", "b",
    ]))
    assert pairs == [("a", [CLIPBOARD]), ("b", ["1.md"])]


def test_single_export_defaults_to_stdout():
    assert pair_exports(order_for(["export", "-d", "x.csv", "-x", "p"])) == [
        ("p", [STDOUT])
    ]


def test_export_without_target_among_several_is_an_error():
    with pytest.raises(TopazError, match="has no output target"):
        pair_exports(order_for([
            "export", "-d", "x.csv", "-x", "a", "-x", "b", "-F", "only.md"
        ]))


def test_targets_without_any_export_is_an_error():
    with pytest.raises(TopazError, match="no export profile"):
        pair_exports(order_for(["export", "-d", "x.csv", "-F", "1.md"]))


def test_no_exports_pairs_nothing():
    assert pair_exports(order_for(["import", "-p", "ncs"])) == []


def test_clipboard_in_is_preferred_over_file(monkeypatch, tmp_path):
    source = tmp_path / "in.tsv"
    source.write_text("from file\n", encoding="utf-8")
    monkeypatch.setattr(cli.clipboard, "paste", lambda: "from clipboard")
    args = build_parser().parse_args(
        ["import", "-p", "ncs", "-c", "-f", str(source)]
    )
    assert cli.read_input(args) == "from clipboard"


def test_no_input_flag_reads_the_clipboard(monkeypatch):
    monkeypatch.setattr(cli.clipboard, "paste", lambda: "from clipboard")
    args = build_parser().parse_args(["import", "-p", "ncs"])
    assert cli.read_input(args, default_clipboard=True) == "from clipboard"


def test_file_input_wins_when_given(tmp_path):
    source = tmp_path / "in.tsv"
    source.write_text("from file\n", encoding="utf-8")
    args = build_parser().parse_args(["import", "-p", "ncs", "-f", str(source)])
    assert cli.read_input(args, default_clipboard=True) == "from file\n"


def test_write_text_to_clipboard(monkeypatch):
    written = []
    monkeypatch.setattr(cli.clipboard, "copy", written.append)
    cli.write_text("hello", CLIPBOARD)
    assert written == ["hello"]


def test_write_text_to_file(tmp_path):
    target = tmp_path / "out.md"
    cli.write_text("hello", str(target))
    assert target.read_text(encoding="utf-8") == "hello\n"


def test_write_text_to_stdout(capsys):
    cli.write_text("hello", STDOUT)
    assert capsys.readouterr().out == "hello\n"


def test_import_requires_a_source_profile():
    assert cli.main(["import", "-f", "/dev/null"]) == 1


def test_export_requires_a_dataset(monkeypatch, profiles_root):
    monkeypatch.setenv("TOPAZ_PROFILES_DIR", str(profiles_root))
    assert cli.main(["export", "-x", "ncs-plain"]) == 1


def test_import_writes_a_dataset(monkeypatch, tmp_path, profiles_root, ncs_tsv):
    monkeypatch.setenv("TOPAZ_PROFILES_DIR", str(profiles_root))
    source = tmp_path / "in.tsv"
    source.write_text(ncs_tsv, encoding="utf-8")
    target = tmp_path / "out.csv"
    code = cli.main([
        "import", "-p", "ncs", "-f", str(source), "-D", str(target),
        "--month", "2026-12",
    ])
    assert code == 0
    rows = target.read_text(encoding="utf-8").splitlines()
    assert rows[0].startswith("Date,Brand,Genre")
    assert len(rows) == 11  # header + 10 december entries (3 brand "I" rows are filtered out)


def test_month_supplies_the_default_title(monkeypatch, tmp_path, profiles_root, ncs_tsv):
    monkeypatch.setenv("TOPAZ_PROFILES_DIR", str(profiles_root))
    source = tmp_path / "in.tsv"
    source.write_text(ncs_tsv, encoding="utf-8")
    data = tmp_path / "d.csv"
    cli.main(["import", "-p", "ncs", "-f", str(source), "-D", str(data),
              "--month", "2026-12"])

    scored = data.read_text(encoding="utf-8").splitlines()
    header = scored[0].split(",")
    score_at = header.index("Score")
    place_at = header.index("Placement")
    rows = []
    for index, line in enumerate(scored[1:], 1):
        cells = line.split(",")
        cells[score_at] = "8"
        cells[place_at] = str(index)
        rows.append(",".join(cells))
    data.write_text("\n".join([scored[0], *rows]) + "\n", encoding="utf-8")

    out = tmp_path / "out.md"
    cli.main(["export", "-d", str(data), "-p", "ncs", "-x", "ncs-plain",
              "-F", str(out), "--month", "2026-12"])
    assert out.read_text(encoding="utf-8").startswith("# Ranking NCS December 2026")


def test_one_export_writes_to_several_targets(monkeypatch, tmp_path, profiles_root, ncs_tsv):
    monkeypatch.setenv("TOPAZ_PROFILES_DIR", str(profiles_root))
    source = tmp_path / "in.tsv"
    source.write_text(ncs_tsv, encoding="utf-8")
    data = tmp_path / "d.csv"
    cli.main(["import", "-p", "ncs", "-f", str(source), "-D", str(data)])

    copied = []
    monkeypatch.setattr(cli.clipboard, "copy", copied.append)
    first = tmp_path / "first.md"
    second = tmp_path / "second.md"
    code = cli.main(["export", "-d", str(data), "-p", "ncs", "-x", "ncs-plain",
                     "-C", "-F", str(first), "-F", str(second)])
    assert code == 0
    assert first.read_text(encoding="utf-8") == second.read_text(encoding="utf-8")
    assert first.read_text(encoding="utf-8") == copied[0] + "\n"
