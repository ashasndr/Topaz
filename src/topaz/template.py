"""
    template language for variable substitutions
"""

import difflib
import re
from decimal import Decimal

from topaz.errors import TemplateError
from topaz.score import format_score

# "{{" "}}" are literal braces (like apostrophes in pgsql)
TOKEN = re.compile(r"\{\{|\}\}|\{([A-Za-z_][A-Za-z0-9_]*)(?::([^{}]*))?\}")
JOIN = re.compile(r"\s*join\((.*)\)\s*$", re.DOTALL)

# "{?name}...{/}" renders the body only when name is non-empty. no nesting.
OPTIONAL = re.compile(r"\{\?([A-Za-z_][A-Za-z0-9_]*)\}(.*?)\{/\}", re.DOTALL)

# a list field used without join is joined with this
DEFAULT_JOIN = ", "


def _where(where):
    return f" in {where}" if where else ""


def _unknown(name, context, where):
    known = sorted(context)
    hint = difflib.get_close_matches(name, known, n=1)
    message = f"unknown name {name!r}{_where(where)}"
    if hint:
        message += f" - did you mean {hint[0]!r}?"
    return TemplateError(message)


def _join_separator(spec, where):
    """
        grab the separator from a join("...")
    """
    inner = JOIN.match(spec).group(1).strip()
    if len(inner) >= 2 and inner[0] == inner[-1] and inner[0] in "\"'":
        return inner[1:-1]
    raise TemplateError(
        f'join separator must be quoted, got join({inner}){_where(where)}'
    )


def _as_text(value, separator=DEFAULT_JOIN):
    if isinstance(value, list):
        return separator.join(str(item) for item in value)
    if isinstance(value, Decimal):
        return format_score(value)
    return "" if value is None else str(value)


def _render_one(name, spec, context, where):
    if name not in context:
        raise _unknown(name, context, where)
    value = context[name]

    if spec and JOIN.match(spec):
        return _as_text(value, _join_separator(spec, where))

    if spec:
        try:
            return format(value, spec)
        except (ValueError, TypeError) as exc:
            raise TemplateError(
                f"bad format spec {spec!r} for {name!r}{_where(where)} - {exc}"
            ) from None

    return _as_text(value)


def _is_empty(value):
    """
        None, "" and [] count as absent, nothing else
    """
    return value is None or value == "" or value == []


def _optional_blocks(template, context, where):
    def replace(match):
        name, body = match.group(1), match.group(2)
        if name not in context:
            raise _unknown(name, context, where)
        return "" if _is_empty(context[name]) else body

    return OPTIONAL.sub(replace, template)


def render(template, context, where=None):
    """
        substitute {Name} and {Name:spec} from context.
        {?name}...{/} renders its body only when name is non-empty.
        unknown name = error
    """
    template = _optional_blocks(template, context, where)
    out = []
    position = 0
    for match in TOKEN.finditer(template):
        literal = template[position : match.start()]
        _reject_stray_braces(literal, template, where)
        out.append(literal)

        token = match.group(0)
        if token == "{{":
            out.append("{")
        elif token == "}}":
            out.append("}")
        else:
            out.append(_render_one(match.group(1), match.group(2), context, where))
        position = match.end()

    tail = template[position:]
    _reject_stray_braces(tail, template, where)
    out.append(tail)
    return "".join(out)


def _reject_stray_braces(literal, template, where):
    for brace in "{}":
        if brace in literal:
            raise TemplateError(
                f"stray {brace!r}{_where(where)} - use {brace * 2!r} for a literal "
                f"brace: {template!r}"
            )


def names(template):
    """
        every name a template references, for validating a profile up front
    """
    found = {
        match.group(1)
        for match in TOKEN.finditer(template)
        if match.group(1) is not None
    }
    found.update(match.group(1) for match in OPTIONAL.finditer(template))
    return found
