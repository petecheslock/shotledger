"""Footer identity: env > generated _buildinfo > live git > unknown."""
import json
from pathlib import Path

import pytest

from shotledger import build_info
from shotledger.build_info import version_info

REAL = "b" * 40


def test_env_wins_over_everything(monkeypatch, tmp_path):
    monkeypatch.setenv("SHOTLEDGER_BUILD_SHA", "a" * 40)
    assert version_info().short_sha == "aaaaaaa"


def test_buildinfo_file_is_read(monkeypatch, tmp_path):
    monkeypatch.delenv("SHOTLEDGER_BUILD_SHA", raising=False)
    (tmp_path / "shotledger").mkdir()
    (tmp_path / "shotledger" / "_buildinfo.py").write_text(
        '"""generated"""\nSHA = "' + REAL + '"\nBUILD_TIME = "2026-12-15T12:00:00Z"\n')
    monkeypatch.setattr(build_info, "files",
                        lambda name: tmp_path / "shotledger")
    v = version_info()
    assert v.sha == REAL and v.short_sha == REAL[:7]
    assert v.build_time == "2026-12-15T12:00:00Z"


def test_falls_back_to_git_then_unknown(monkeypatch, tmp_path):
    monkeypatch.delenv("SHOTLEDGER_BUILD_SHA", raising=False)
    # no _buildinfo.py under the patched package path
    monkeypatch.setattr(build_info, "files", lambda name: tmp_path / "shotledger")
    monkeypatch.setattr(build_info, "_from_git", lambda path=None: REAL)
    assert version_info().sha == REAL
    monkeypatch.setattr(build_info, "_from_git", lambda path=None: "")
    v = version_info()
    assert v.sha == "unknown" and v.short_sha == "unknown"


def test_git_fallback_is_quiet_outside_a_repo(tmp_path):
    assert build_info._from_git(tmp_path) == ""
