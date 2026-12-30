import pytest

from topaz import media
from topaz.dataset import Dataset, Entry
from topaz.errors import TopazError


def entry(artists, title, placement=None):
    return Entry(
        fields={"Artists": artists, "Title": title},
        placement=placement,
    )


def test_media_key_normalises():
    assert media.media_key(entry("CXSMPX, SAY3AM", "Liar!")) == "cxsmpx say3am liar"
    assert media.media_key(entry(["A", "B"], "X")) == "a b x"
    assert media.media_key(entry("  Some   Artist ", "A  Title")) == "some artist a title"


def test_cache_roundtrip(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    assert media.load_cache() == {}
    media.save_cache({"k": {"youtube_id": "abc", "path": "abc.webm"}})
    assert media.load_cache() == {"k": {"youtube_id": "abc", "path": "abc.webm"}}
    assert media.cache_path() == tmp_path / "topaz" / "media.json"
    assert media.downloads_dir() == tmp_path / "topaz" / "downloads"


def test_download_missing_skips_cached_and_fetches_the_rest(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    directory = media.downloads_dir()
    directory.mkdir(parents=True)
    (directory / "abc.webm").write_bytes(b"")
    media.save_cache({"cxsmpx liar": {"youtube_id": "abc", "path": "abc.webm"}})

    fetched = []

    def fake_fetch(query, directory):
        fetched.append(query)
        return {"youtube_id": "def", "path": "def.webm"}

    monkeypatch.setattr(media, "_fetch", fake_fetch)
    dataset = Dataset(entries=[
        entry("CXSMPX", "liar"),
        entry("ROY KNOX", "The Fall"),
    ])
    cache = media.download_missing(dataset, None)

    assert fetched == ["ROY KNOX - The Fall"]
    assert cache["cxsmpx liar"]["youtube_id"] == "abc"
    assert cache["roy knox the fall"]["youtube_id"] == "def"
    # saved back to disk
    assert media.load_cache()["roy knox the fall"]["youtube_id"] == "def"


def test_download_missing_refetches_when_the_file_is_gone(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    media.downloads_dir().mkdir(parents=True)
    media.save_cache({"cxsmpx liar": {"youtube_id": "abc", "path": "gone.webm"}})

    monkeypatch.setattr(
        media, "_fetch", lambda query, directory: {"youtube_id": "abc", "path": "abc.webm"}
    )
    dataset = Dataset(entries=[entry("CXSMPX", "liar")])
    cache = media.download_missing(dataset, None)
    assert cache["cxsmpx liar"]["path"] == "abc.webm"


def test_search_without_results_is_an_error(monkeypatch):
    class result:
        stdout = '{"entries": []}'

    monkeypatch.setattr(media, "_run", lambda command, what: result())
    with pytest.raises(TopazError, match="no search result"):
        media._search("nothing")


def test_download_reports_progress(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    directory = media.downloads_dir()
    directory.mkdir(parents=True)
    (directory / "abc.webm").write_bytes(b"")
    media.save_cache({"cxsmpx liar": {"youtube_id": "abc", "path": "abc.webm"}})
    monkeypatch.setattr(media, "_fetch", lambda query, d: {"youtube_id": "def", "path": "def.webm"})

    updates = []

    class recorder:
        active = False

        def __init__(self, label):
            pass

        def update(self, fraction, note=""):
            updates.append(fraction)

        def close(self):
            pass

    monkeypatch.setattr(media.progress, "Bar", recorder)
    dataset = Dataset(entries=[entry("CXSMPX", "liar"), entry("ROY KNOX", "The Fall")])
    media.download_missing(dataset, None)
    # cached track, then fetch start + end for the missing one
    assert updates == [0.5, 0.5, 1.0]
