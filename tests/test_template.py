from decimal import Decimal

import pytest

from topaz.errors import TemplateError
from topaz.template import names, render


@pytest.fixture
def context():
    return {
        "Placement": 1,
        "Emoji": ":GreenCircle:",
        "BrandEmoji": "",
        "Artists": ["CXSMPX", "SAY3AM"],
        "Title": "liar",
        "Score": Decimal("8.5"),
        "Reasoning": "great switchup",
        "band": ":heart:",
        "max_score": Decimal("10"),
        "avg_score": Decimal("7.3333"),
        "count": 13,
        "source": "NCS",
    }


def test_plain_substitution(context):
    assert render("{Placement}. {Title}", context) == "1. liar"


def test_spec_section_6_1_line(context):
    template = (
        "{Placement}. {Emoji}{BrandEmoji} **{Artists:join(\", \")} - {Title}** "
        "| {Score}/{max_score} - {Reasoning}"
    )
    assert render(template, context) == (
        "1. :GreenCircle: **CXSMPX, SAY3AM - liar** | 8.5/10 - great switchup"
    )


def test_join_uses_given_separator(context):
    assert render('{Artists:join(" & ")}', context) == "CXSMPX & SAY3AM"
    assert render("{Artists:join(' / ')}", context) == "CXSMPX / SAY3AM"


def test_join_with_empty_separator(context):
    assert render('{Artists:join("")}', context) == "CXSMPXSAY3AM"


def test_list_without_join_uses_comma_space(context):
    assert render("{Artists}", context) == "CXSMPX, SAY3AM"


def test_join_tolerates_a_bare_string(context):
    """
        a one-element list comes back from csv as a string (spec section 9).
    """
    context["Artists"] = "harvv."
    assert render('{Artists:join(", ")}', context) == "harvv."


def test_format_spec_passthrough(context):
    assert render("{avg_score:.1f}", context) == "7.3"
    assert render("{count:03d}", context) == "013"


def test_decimal_drops_trailing_zeros(context):
    context["Score"] = Decimal("7")
    assert render("{Score}/{max_score}", context) == "7/10"


def test_literal_braces(context):
    assert render("{{Title}} is {Title}", context) == "{Title} is liar"
    assert render("{{}}", context) == "{}"


def test_empty_value_renders_empty(context):
    assert render("{Emoji}{BrandEmoji}", context) == ":GreenCircle:"


def test_unknown_name_is_a_hard_error(context):
    with pytest.raises(TemplateError, match="unknown name 'Nope'"):
        render("{Nope}", context)


def test_unknown_name_reports_the_template_location(context):
    with pytest.raises(TemplateError, match="in export.text.format"):
        render("{Nope}", context, where="export.text.format")


def test_typo_suggests_the_near_miss(context):
    with pytest.raises(TemplateError, match="did you mean 'Title'"):
        render("{Titel}", context)


def test_stray_brace_is_an_error(context):
    with pytest.raises(TemplateError, match="stray"):
        render("{Title", context)
    with pytest.raises(TemplateError, match="stray"):
        render("Title}", context)


def test_unquoted_join_separator_rejected(context):
    with pytest.raises(TemplateError, match="must be quoted"):
        render("{Artists:join(x)}", context)


def test_bad_format_spec_names_the_field(context):
    with pytest.raises(TemplateError, match="bad format spec '.1f' for 'Title'"):
        render("{Title:.1f}", context)


def test_names_extracts_referenced_variables():
    assert names('{a} {b:.1f} {c:join(", ")} {{d}}') == {"a", "b", "c"}


def test_multiline_template(context):
    assert render("# {source} {Title}\n-# {band}", context) == "# NCS liar\n-# :heart:"
