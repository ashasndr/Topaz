"""
    media cache and downloading: link dataset entries to downloaded videos.
    the pk for them is normalised artists + title

    for now a track resolves to the #1 yt-dlp search result but this might not be very reliable (like some of ruxel's videos on vnf channel)
"""

import json
import re
import subprocess
import sys
from datetime import datetime, timezone

from topaz import progress
from topaz.errors import TopazError
from topaz.export_text import DEFAULT_RANKING, entry_context, global_context
from topaz.paths import cache_dir
from topaz.template import render

DEFAULT_QUERY = '{Artists:join(", ")} - {Title}'

# cap download size TODO LATER: Make this configurable / adapt to the res of the end render
FORMAT = "bv*[height<=1080]+ba/b[height<=1080]/b"


def downloads_dir():
    return cache_dir() / "downloads"


def cache_path():
    return cache_dir() / "media.json"


def load_cache():
    path = cache_path()
    if not path.exists():
        return {}
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def save_cache(cache):
    path = cache_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(cache, handle, indent=2, sort_keys=True)


def media_key(entry):
    """
        normalised artists + title (-punctuation)
    """
    artists = entry.fields.get("Artists", "")
    if isinstance(artists, list):
        artists = " ".join(artists)
    text = f"{artists} {entry.fields.get('Title', '')}".lower()
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(text.split())


def _run(command, what):
    try:
        return subprocess.run(command, check=True, capture_output=True, text=True)
    except FileNotFoundError:
        raise TopazError(f"{command[0]} not found. install it or add it to shell.nix") from None
    except subprocess.CalledProcessError as exc:
        lines = (exc.stderr or "").strip().splitlines()
        raise TopazError(f"{what} failed: {lines[-1] if lines else exc}") from None


def _search(query):
    """
        the #1 search result for the query, as a dict
    """
    result = _run(
        ["yt-dlp", f"ytsearch1:{query}", "--flat-playlist", "--dump-single-json"],
        f"search for {query!r}",
    )
    entries = json.loads(result.stdout).get("entries") or []
    if not entries:
        raise TopazError(f"no search result for {query!r}")
    return entries[0]


def _fetch(query, directory):
    """
        download the #1 result into the downloads dir, return cache record
    """
    meta = _search(query)
    video_id = meta["id"]
    skipped = (".part", ".ytdl", ".json")

    def existing():
        return [
            p for p in directory.glob(f"{video_id}.*") if p.suffix not in skipped
        ]

    if not existing():
        _run(
            ["yt-dlp", f"https://www.youtube.com/watch?v={video_id}",
            "--no-playlist",
             "-o", str(directory / "%(id)s.%(ext)s"),
             "-f", FORMAT],
            f"download of {video_id}",
        )
    files = existing()
    if not files:
        raise TopazError(f"download of {video_id} gave no file")
    return {
        "youtube_id": video_id,
        "uploader": meta.get("channel") or meta.get("uploader") or "",
        "title": meta.get("title") or "",
        "path": files[0].name,
        "resolved_at": datetime.now(timezone.utc).isoformat(),
    }


def download_missing(dataset, profile, ranking=None):
    """
        download the #1 search result for every entry not yet in the cache. returns the cache.
    """
    cache = load_cache()
    directory = downloads_dir()
    directory.mkdir(parents=True, exist_ok=True)
    ranking = ranking or DEFAULT_RANKING
    query_template = (profile.resolve if profile else {}).get("query", DEFAULT_QUERY)
    globals_ = global_context(dataset, dataset.entries, ranking, (), None, None)

    total = len(dataset.entries)
    bar = progress.Bar("download")
    changed = False
    for index, entry in enumerate(dataset.entries, 1):
        key = media_key(entry)
        record = cache.get(key)
        if record and (directory / record["path"]).exists():
            bar.update(index / total, f"{entry.display()} (cached)")
            continue
        bar.update((index - 1) / total, entry.display())
        context = entry_context(entry, globals_, ranking)
        query = render(query_template, context, "resolve.query")
        cache[key] = _fetch(query, directory)
        changed = True
        if not bar.active:
            print(f"downloaded {entry.display()} -> {cache[key]['youtube_id']}", file=sys.stderr)
        bar.update(index / total, entry.display())
    bar.close()
    if changed:
        save_cache(cache)
    return cache
