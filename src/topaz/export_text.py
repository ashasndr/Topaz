import sys
from decimal import Decimal, DecimalException

from topaz.errors import TopazError
from topaz.profile import Ranking
from topaz.template import names, render

NO_REASONING = "no reasoning"

# used when no source profile is available
DEFAULT_RANKING = Ranking(Decimal(0), Decimal(10), Decimal("0.1"), ())

_UNSET = object()


def _ordered(entries):
    if entries and all(entry.placement is not None for entry in entries):
        return sorted(entries, key=lambda entry: entry.placement)
    return list(entries)


def _numbers(values, aggregate):
    numbers = []
    for value in values:
        if isinstance(value, Decimal):
            numbers.append(value)
            continue
        try:
            numbers.append(Decimal(str(value).strip()))
        except (DecimalException, ValueError):
            raise TopazError(
                f"aggregate {aggregate.name!r} needs numbers, but "
                f"{aggregate.field_name!r} holds {value!r}"
            ) from None
    return numbers


def _mean(numbers):
    return sum(numbers) / len(numbers)


def _median(numbers):
    ordered = sorted(numbers)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def _entry_value(entry, field_name):
    if field_name == "Score":
        return entry.score
    if field_name == "Placement":
        return entry.placement
    if field_name == "Reasoning":
        return entry.reasoning
    return entry.fields.get(field_name)


def _matches_where(entry, where):
    for field_name, wanted in where.items():
        if _entry_value(entry, field_name) != wanted:
            return False
    return True


def compute_aggregate(entries, aggregate):
    selected = [entry for entry in entries if _matches_where(entry, aggregate.where)]
    if aggregate.stat == "count":
        return len(selected)

    values = [
        _entry_value(entry, aggregate.field_name)
        for entry in selected
        if _entry_value(entry, aggregate.field_name) is not None
    ]
    if not values:
        raise TopazError(
            f"aggregate {aggregate.name!r} matched no entries with a "
            f"{aggregate.field_name!r} value"
        )

    numbers = _numbers(values, aggregate)
    if aggregate.stat == "mean":
        return _mean(numbers)
    if aggregate.stat == "median":
        return _median(numbers)
    if aggregate.stat == "sum":
        return sum(numbers)
    if aggregate.stat == "min":
        return min(numbers)
    return max(numbers)


def global_context(dataset, entries, ranking, aggregates, title, subtitle):
    """
        names available to every template
    """
    scores = [entry.score for entry in entries if entry.score is not None]
    context = {
        "title": title or "",
        "subtitle": subtitle or "",
        "source": dataset.source_name,
        "count": len(entries),
        "avg_score": _mean(scores) if scores else Decimal(0),
    }
    context["min_score"] = ranking.min_score
    context["max_score"] = ranking.max_score
    context["step"] = ranking.step
    for aggregate in aggregates:
        context[aggregate.name] = compute_aggregate(entries, aggregate)
    return context


def entry_context(entry, globals_, ranking):
    context = dict(globals_)
    context.update(entry.fields)
    context["Score"] = entry.score
    context["Reasoning"] = entry.reasoning or NO_REASONING
    context["Placement"] = entry.placement
    context["band"] = (
        ranking.band_for(entry.score) if entry.score is not None else None
    )
    return context


def _validate(text, sample_context):
    """
        check the template's names first, to ensure that a profile fails before any output is written
    """
    templates = {
        "export.text.format": text.format,
        "export.text.band_separator": text.band_separator,
        "export.text.prepend.file": text.prepend_file,
        "export.text.append.file": text.append_file,
        "export.text.prepend.band": text.prepend_band,
        "export.text.append.band": text.append_band,
    }
    for key, template in templates.items():
        if template is None:
            continue
        unknown = names(template) - set(sample_context)
        if unknown:
            raise TopazError(f"{key} references unknown name(s) {sorted(unknown)}. available: {sorted(sample_context)}")


def render_text(dataset, export, ranking=None, title=None, subtitle=None, warn=True):
    """
        render a whole ranking to text
    """
    text = export.text
    if ranking is None:
        ranking = DEFAULT_RANKING
    entries = _ordered(dataset.entries)
    if not entries:
        raise TopazError("nothing to export, empty data")

    globals_ = global_context(
        dataset, entries, ranking, text.aggregates, title, subtitle
    )
    _validate(text, entry_context(entries[0], globals_, ranking))

    if warn and text.band_separator:
        print(
            f"topaz: {export.path.name} sets band_separator but no source profile was given, so the band separators are unknown. pass -p <NAME> to get separators",
            file=sys.stderr,
        )

    out = []
    if text.prepend_file:
        out.append(render(text.prepend_file, globals_, "export.text.prepend.file"))

    previous_band = _UNSET
    for entry in entries:
        context = entry_context(entry, globals_, ranking)
        band = context["band"]
        if band is not None and band != previous_band:
            if previous_band is not _UNSET and text.append_band:
                out.append(render(text.append_band, context, "export.text.append.band"))
            if text.band_separator:
                out.append(
                    render(text.band_separator, context, "export.text.band_separator")
                )
            if text.prepend_band:
                out.append(
                    render(text.prepend_band, context, "export.text.prepend.band")
                )
            previous_band = band
        out.append(render(text.format, context, "export.text.format"))

    if previous_band is not _UNSET and text.append_band:
        last = entry_context(entries[-1], globals_, ranking)
        out.append(render(text.append_band, last, "export.text.append.band"))
    if text.append_file:
        out.append(render(text.append_file, globals_, "export.text.append.file"))

    return "\n".join(out)
