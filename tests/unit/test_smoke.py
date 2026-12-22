# (c) GPL 2007 Karel 'Clock' Kulhavy, Twibright Labs; Python port 2026
"""``packaging/smoke.py``, the check of the built one-file executable."""

import sys
from pathlib import Path

import pytest

from tests.unit.test_tenth_language import _smoke


@pytest.mark.parametrize("encoding", ["ascii", "cp1251"])
def test_the_smoke_check_passes_whatever_the_parent_pipe_is(encoding, monkeypatch, capsys):
    monkeypatch.setenv("PYTHONIOENCODING", encoding)
    _smoke().check_catalogues(str(Path(sys.executable).with_name("optar")))
    out = capsys.readouterr().out
    assert "ok: --help in it differs from English" in out
    assert "ok: --help in Georgian shows Georgian letters" in out
