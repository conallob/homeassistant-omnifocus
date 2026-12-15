"""The reported OmniFocus version is generated from Homebrew's cask data."""

from __future__ import annotations

import json
import plistlib
import runpy
from datetime import UTC, datetime
from pathlib import Path

import pytest

from custom_components.omnifocus.api import client_version
from custom_components.omnifocus.api.writer import ClientInfo, build_client_plist

SCRIPT = Path(__file__).parent.parent.parent / "scripts" / "update_client_version.py"
mod = runpy.run_path(str(SCRIPT))
candidates, pick, render, main = mod["candidates"], mod["pick"], mod["render"], mod["main"]

# Shaped like https://formulae.brew.sh/api/cask/omnifocus.json (abridged).
CASK = {
    "version": "4.10.2",
    "variations": {
        "sonoma": {"version": "4.8.13"},
        "arm64_sonoma": {"version": "4.8.13"},
        "ventura": {"version": "4.3.3"},
        "monterey": {"version": "3.15.8"},  # OmniFocus 3 is a different app
        "big_sur": {"version": "3.15.8"},
        "weird": {"version": "latest"},
    },
}


def test_candidates_are_distinct_newest_first_and_exclude_other_majors() -> None:
    assert candidates(CASK) == ["4.10.2", "4.8.13", "4.3.3"]


def test_sorts_numerically_not_lexically() -> None:
    cask = {
        "version": "4.10.2",
        "variations": {"a": {"version": "4.9.1"}, "b": {"version": "4.2.0"}},
    }
    assert candidates(cask) == ["4.10.2", "4.9.1", "4.2.0"]  # 4.10 > 4.9


def test_picks_the_newest_release_two_minors_behind() -> None:
    # latest 4.10.2 -> target the 4.8 line -> its newest known release
    assert pick(CASK) == ("4.8.13", ["4.10.2", "4.8.13", "4.3.3"])


def test_a_newer_in_between_minor_is_not_chosen() -> None:
    """4.9.1 sits between latest and the target, so it is too new."""
    cask = {
        "version": "4.10.2",
        "variations": {
            "a": {"version": "4.9.1"},
            "b": {"version": "4.8.13"},
            "c": {"version": "4.3.3"},
        },
    }
    assert pick(cask)[0] == "4.8.13"


def test_uses_the_nearest_older_release_when_the_target_minor_is_missing() -> None:
    # latest 4.12.1 -> target 4.10, which Homebrew does not list -> nearest older known
    cask = {
        "version": "4.12.1",
        "variations": {"s": {"version": "4.8.13"}, "v": {"version": "4.3.3"}},
    }
    assert pick(cask)[0] == "4.8.13"


def test_falls_back_to_the_oldest_when_nothing_is_old_enough() -> None:
    assert pick({"version": "4.10.2"})[0] == "4.10.2"
    cask = {"version": "4.10.2", "variations": {"s": {"version": "4.9.0"}}}
    assert pick(cask)[0] == "4.9.0"  # both newer than the 4.8 target: oldest known


def test_minor_lag_is_configurable() -> None:
    assert pick(CASK, minor_lag=0)[0] == "4.10.2"
    assert pick(CASK, minor_lag=1)[0] == "4.8.13"  # target 4.9 -> nearest older is 4.8.13
    assert pick(CASK, minor_lag=7)[0] == "4.3.3"  # target 4.3


def test_check_mode_detects_stale_file(tmp_path: Path) -> None:
    cask_file, out = tmp_path / "cask.json", tmp_path / "client_version.py"
    cask_file.write_text(json.dumps(CASK))
    args = ["--input", str(cask_file), "--output", str(out)]
    assert main([*args, "--check"]) == 1  # missing
    assert main(args) == 0
    assert 'MARKETING_VERSION = "4.8.13"' in out.read_text()
    assert main([*args, "--check"]) == 0
    cask_file.write_text(json.dumps({**CASK, "version": "4.11.0"}))
    assert main([*args, "--check"]) == 1  # Homebrew moved on


def test_generated_output_is_already_ruff_formatted(tmp_path: Path) -> None:
    """The weekly PR must pass CI's `ruff format --check` with no manual step."""
    import shutil
    import subprocess

    ruff = shutil.which("ruff")
    if ruff is None:
        pytest.skip("ruff not installed")
    out = tmp_path / "client_version.py"
    out.write_text(render(CASK))
    for single in ({"version": "4.10.2"}, CASK):
        out.write_text(render(single))
        result = subprocess.run(
            [ruff, "format", "--check", "--isolated", str(out)], capture_output=True, text=True
        )
        assert result.returncode == 0, result.stdout + result.stderr


def test_generated_module_is_valid_and_consistent() -> None:
    assert client_version.MARKETING_VERSION in client_version.CANDIDATES
    assert client_version.MINOR_LAG == 2
    assert render({"version": "4.10.2", "variations": {}}).count("MARKETING_VERSION") == 1


def test_client_registration_reports_the_generated_version() -> None:
    info = ClientInfo("c", "h", "HA", datetime(2026, 1, 1, tzinfo=UTC), datetime.now(UTC), ["t"])
    plist = plistlib.loads(build_client_plist(info))
    assert plist["ApplicationMarketingVersion"] == client_version.MARKETING_VERSION
    assert plist["ApplicationMarketingVersion"] != "4.8.8"  # no longer hardcoded
