import os
from pathlib import Path

from topaz.errors import TopazError


def _xdg(var, fallback):
    base = os.environ.get(var)
    return Path(base) if base else Path.home() / fallback


def config_dir():
    return _xdg("XDG_CONFIG_HOME", ".config") / "topaz"


def cache_dir():
    return _xdg("XDG_CACHE_HOME", ".cache") / "topaz"


def profiles_dir():
    """
        TOPAZ_PROFILES_DIR overrides the config location, which keeps the repo's
        own profiles/ usable without installing them.
    """
    override = os.environ.get("TOPAZ_PROFILES_DIR")
    return Path(override) if override else config_dir() / "profiles"


def last_dir():
    return cache_dir() / "last"


def buffer_path():
    return last_dir() / "buffer.txt"


def last_dataset_path():
    """
        for --recover
    """
    return last_dir() / "dataset.csv"


def resolve_profile(name, kind, root=None, allow_private=False):
    """
        bare name -> <root>/<kind>/<name>.toml. a name containing a slash or ending in .toml is used as an actual path
        kind = 'sources' or 'exports'
        allow_private lets extends reach an _profile.
    """
    if "/" in name or name.endswith(".toml"):
        return Path(name).expanduser()
    if name.startswith("_") and not allow_private:
        raise TopazError(
            f"profile {name!r} starts with '_' and is meant to be extended, not selected"
        )
    base = profiles_dir() if root is None else Path(root)
    return base / kind / f"{name}.toml"
