import io
import sys

import pytest

from topaz import progress


class tty(io.StringIO):
    def isatty(self):
        return True


@pytest.fixture(autouse=True)
def reset_override():
    progress.set_enabled(None)
    yield
    progress.set_enabled(None)


def test_bar_renders_and_clamps(monkeypatch):
    stream = tty()
    monkeypatch.setattr(sys, "stderr", stream)
    bar = progress.Bar("export")
    bar.update(0.5, "5/10s")
    bar.update(2.0)
    bar.close()
    out = stream.getvalue()
    assert "50%" in out
    assert "100%" in out
    assert out.endswith("\n")


def test_bar_is_silent_when_stderr_is_not_a_tty(monkeypatch):
    stream = io.StringIO()
    monkeypatch.setattr(sys, "stderr", stream)
    bar = progress.Bar("export")
    bar.update(0.5)
    bar.close()
    assert stream.getvalue() == ""


def test_no_progress_env_disables(monkeypatch):
    monkeypatch.setenv("TOPAZ_NO_PROGRESS", "1")
    monkeypatch.setattr(sys, "stderr", tty())
    assert progress.enabled() is False


def test_set_enabled_overrides_the_auto_detection(monkeypatch):
    monkeypatch.setattr(sys, "stderr", io.StringIO())
    progress.set_enabled(True)
    assert progress.enabled() is True
    progress.set_enabled(False)
    assert progress.enabled() is False
