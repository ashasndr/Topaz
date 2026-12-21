from decimal import Decimal, InvalidOperation


def to_decimal(value):
    """
        toml hands us int or float, turns to str
    """
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError(f"{value!r} is not a number") from exc


def format_score(score):
    """
        make 7.0 render as '7' and 8.50 as '8.5'
    """
    trimmed = score.normalize()
    if trimmed.as_tuple().exponent > 0:
        trimmed = trimmed.quantize(Decimal(1))
    return str(trimmed)


def on_step(score, min_score, step):
    """
        is score a whole number of steps above min_score?
    """
    if step <= 0:
        return True
    return (score - min_score) % step == 0
