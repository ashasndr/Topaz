import re
import tomllib
from dataclasses import dataclass, field
from decimal import Decimal

from topaz.errors import ProfileError
from topaz.paths import resolve_profile
from topaz.score import format_score, to_decimal

SOURCE_KEYS = {
    "extends",
    "name",
    "delimiter",
    "list_separator",
    "columns",
    "date_field",
    "has_header",
    "fields",
    "derived",
    "filters",
    "ranking",
    "resolve",
}
STATS = {
    "mean",
    "median",
    "min",
    "max",
    "count",
    "sum"
}

DISCARD = "_"

# joins list fields in csv output
DEFAULT_LIST_SEPARATOR = " | "


@dataclass(frozen=True)
class Band:
    """
        covers [start; end[. the last band in a ranking is closed instead.
    """

    start: Decimal
    end: Decimal
    label: str


@dataclass(frozen=True)
class Ranking:
    min_score: Decimal
    max_score: Decimal
    step: Decimal
    bands: tuple

    def band_for(self, score):
        """
            label of the band this score falls in, or none if there are no bands.
        """
        for i, band in enumerate(self.bands):
            len_bands = len(self.bands)
            is_last = i == len_bands - 1
            if band.start <= score < band.end or (is_last and score == band.end):
                return band.label
        return None


@dataclass(frozen=True)
class FieldRule:
    split: str | None = None
    strip: bool = True


@dataclass(frozen=True)
class Derived:
    """
        exact-match lookup of source_field in map
    """

    name: str
    source_field: str
    map: dict = field(default_factory=dict)
    default: str = ""

    def value_for(self, source_value):
        if isinstance(source_value, list):
            source_value = source_value[0] if source_value else ""
        return self.map.get(source_value, self.default)


@dataclass(frozen=True)
class Filter:
    """
        drops row on match
    """

    field_name: str
    exclude: frozenset = frozenset()
    exclude_match: tuple = ()

    def matches(self, value):
        if isinstance(value, list):
            value = " | ".join(value)
        if value in self.exclude:
            return True
        return any(pattern.search(value) for pattern in self.exclude_match)


@dataclass(frozen=True)
class SourceProfile:
    path: object
    name: str
    delimiter: str
    list_separator: str
    columns: tuple
    date_field: str | None
    has_header: bool
    fields: dict
    derived: dict
    filters: tuple
    ranking: Ranking | None
    resolve: dict

    @property
    def kept_columns(self):
        """
            declared columns with the '_' discards removed, in order.
        """
        return tuple(name for name in self.columns if name != DISCARD)

    @property
    def output_columns(self):
        """
            csv column order: imported fields, then derived

            a derived name can also be a declared column
            it is written once, in its column slot.
        """
        kept = self.kept_columns
        extra = tuple(name for name in self.derived if name not in kept)
        return kept + extra


@dataclass(frozen=True)
class TextExport:
    format: str
    band_separator: str | None
    prepend_file: str | None
    append_file: str | None
    prepend_band: str | None
    append_band: str | None
    aggregates: tuple


@dataclass(frozen=True)
class Aggregate:
    name: str
    stat: str
    field_name: str
    where: dict


@dataclass(frozen=True)
class ExportProfile:
    path: object
    name: str
    text: TextExport | None


def _read_toml(path):
    try:
        with open(path, "rb") as handle:
            return tomllib.load(handle)
    except FileNotFoundError:
        raise ProfileError(path, "no such profile") from None
    except tomllib.TOMLDecodeError as exc:
        raise ProfileError(path, f"invalid toml - {exc}") from None


def _merge(parent, child):
    merged = dict(parent)
    for key, value in child.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _load_raw_source(path, root, depth=0):
    raw = _read_toml(path)
    unknown = set(raw) - SOURCE_KEYS
    if unknown:
        raise ProfileError(path, f"unknown keys {sorted(unknown)}")
    parent_name = raw.pop("extends", None)
    if parent_name is None:
        return raw
    if depth:
        raise ProfileError(
            path,
            f"{parent_name!r} itself extends another profile; "
            "only 1 level of inheritance is allowed (if you have a genuine use case for 2+, lmk.)",
            key="extends",
        )
    parent_path = resolve_profile(parent_name, "sources", root, allow_private=True)
    parent = _load_raw_source(parent_path, root, depth + 1)
    return _merge(parent, raw)


def _build_ranking(path, raw):
    if not raw:
        return None
    min_score = to_decimal(raw.get("min_score", 0))
    max_score = to_decimal(raw.get("max_score", 10))
    step = to_decimal(raw.get("step", "0.1"))
    if step <= 0:
        raise ProfileError(path, f"must be positive, got {step}", key="ranking.step")
    if max_score <= min_score:
        raise ProfileError(
            path,
            f"max_score ({max_score}) must be above min_score ({min_score})",
            key="ranking",
        )

    bands = []
    for entry in raw.get("bands", []):
        missing = {"from", "to", "label"} - set(entry)
        if missing:
            raise ProfileError(
                path, f"band {entry} is missing {sorted(missing)}", key="ranking.bands"
            )
        bands.append(
            Band(to_decimal(entry["from"]), to_decimal(entry["to"]), entry["label"])
        )
    _validate_bands(path, bands, min_score, max_score)
    return Ranking(min_score, max_score, step, tuple(bands))


def _span(band):
    return f"[{format_score(band.start)}, {format_score(band.end)})"


def _validate_bands(path, bands, min_score, max_score):
    """
        checks if they are
        - ascending
        - contiguous
        - covering exactly [min_score; max_score]
    """
    if not bands:
        return
    key = "ranking.bands"
    for band in bands:
        if band.end <= band.start:
            raise ProfileError(
                path, f"band {_span(band)} does not ascend", key=key
            )
    if bands[0].start != min_score:
        raise ProfileError(
            path,
            f"first band {_span(bands[0])} must start at min_score "
            f"({format_score(min_score)})",
            key=key,
        )
    if bands[-1].end != max_score:
        raise ProfileError(
            path,
            f"last band {_span(bands[-1])} must end at max_score "
            f"({format_score(max_score)})",
            key=key,
        )
    for earlier, later in zip(bands, bands[1:]):
        if later.start > earlier.end:
            raise ProfileError(
                path, f"gap between {_span(earlier)} and {_span(later)}", key=key
            )
        if later.start < earlier.end:
            raise ProfileError(
                path, f"overlap between {_span(earlier)} and {_span(later)}", key=key
            )


def _build_fields(path, raw):
    rules = {}
    for name, spec in raw.items():
        if not isinstance(spec, dict):
            raise ProfileError(path, "must be a table", key=f"fields.{name}")
        rules[name] = FieldRule(
            split=spec.get("split"), strip=bool(spec.get("strip", True))
        )
    return rules


def _build_derived(path, raw):
    built = {}
    for name, spec in raw.items():
        if "from" not in spec:
            raise ProfileError(path, "missing 'from'", key=f"derived.{name}")
        built[name] = Derived(
            name=name,
            source_field=spec["from"],
            map=dict(spec.get("map", {})),
            default=spec.get("default", ""),
        )
    return built


def _build_filters(path, raw):
    built = []
    for spec in raw:
        if "field" not in spec:
            raise ProfileError(path, "missing 'field'", key="filters")
        patterns = []
        for pattern in spec.get("exclude_match", []):
            try:
                patterns.append(re.compile(pattern))
            except re.error as exc:
                raise ProfileError(
                    path, f"bad regex {pattern!r} - {exc}", key="filters.exclude_match"
                ) from None
        built.append(
            Filter(
                field_name=spec["field"],
                exclude=frozenset(spec.get("exclude", [])),
                exclude_match=tuple(patterns),
            )
        )
    return tuple(built)


def load_source(name, root=None):
    """
        load a source profile by bare name or path, with extends tags from the toml applied
    """
    path = resolve_profile(name, "sources", root)
    raw = _load_raw_source(path, root)

    columns = raw.get("columns")
    if not columns:
        raise ProfileError(path, "is required", key="columns")
    kept = [column for column in columns if column != DISCARD]
    duplicates = {column for column in kept if kept.count(column) > 1}
    if duplicates:
        raise ProfileError(path, f"duplicate names {sorted(duplicates)}", key="columns")

    derived = _build_derived(path, raw.get("derived", {}))
    for name_, rule in derived.items():
        if rule.source_field not in kept:
            raise ProfileError(
                path,
                f"'from' names {rule.source_field!r}, which is not a declared column",
                key=f"derived.{name_}",
            )

    date_field = raw.get("date_field")
    if date_field is not None and date_field not in kept:
        date_field = None

    return SourceProfile(
        path=path,
        name=raw.get("name", path.stem),
        delimiter=raw.get("delimiter", "\t"),
        list_separator=raw.get("list_separator", DEFAULT_LIST_SEPARATOR),
        columns=tuple(columns),
        date_field=date_field,
        has_header=bool(raw.get("has_header", False)),
        fields=_build_fields(path, raw.get("fields", {})),
        derived=derived,
        filters=_build_filters(path, raw.get("filters", [])),
        ranking=_build_ranking(path, raw.get("ranking", {})),
        resolve=dict(raw.get("resolve", {})),
    )


def load_export(name, root=None):
    """
        load an export profile
        ([export.video], [export.text])
    """
    path = resolve_profile(name, "exports", root)
    raw = _read_toml(path)
    export = raw.get("export", {})
    if "video" in export and "text" not in export:
        from topaz.export_video import load_video_export
        return load_video_export(name, root)
    text_raw = export.get("text")
    if text_raw is None:
        raise ProfileError(path, "has no [export.text] or [export.video] section")
    if "format" not in text_raw:
        raise ProfileError(path, "is required", key="export.text.format")

    aggregates = []
    for spec in text_raw.get("aggregates", []):
        missing = {"name", "stat", "field"} - set(spec)
        if missing:
            raise ProfileError(
                path,
                f"aggregate {spec} is missing {sorted(missing)}",
                key="export.text.aggregates",
            )
        if spec["stat"] not in STATS:
            raise ProfileError(
                path,
                f"unknown stat {spec['stat']!r}, expected one of {sorted(STATS)}",
                key="export.text.aggregates",
            )
        aggregates.append(
            Aggregate(
                name=spec["name"],
                stat=spec["stat"],
                field_name=spec["field"],
                where=dict(spec.get("where", {})),
            )
        )

    prepend = text_raw.get("prepend", {})
    append = text_raw.get("append", {})
    return ExportProfile(
        path=path,
        name=raw.get("name", path.stem),
        text=TextExport(
            format=text_raw["format"],
            band_separator=text_raw.get("band_separator"),
            prepend_file=prepend.get("file"),
            append_file=append.get("file"),
            prepend_band=prepend.get("band"),
            append_band=append.get("band"),
            aggregates=tuple(aggregates),
        ),
    )
