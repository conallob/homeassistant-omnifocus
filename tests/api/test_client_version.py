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


def test_picks_latest_minus_two() -> None:
    version, versions = pick(CASK)
    assert (version, versions) == ("4.3.3", ["4.10.2", "4.8.13", "4.3.3"])


@pytest.mark.parametrize(
    ("cask", "expected"),
    [
        ({"version": "4.10.2"}, "4.10.2"),  # only one candidate: clamp
        (
            {"version": "4.10.2", "variations": {"s": {"version": "4.8.13"}}},
            "4.8.13",
        ),  # two: oldest
    ],
)
def test_clamps_when_fewer_than_three_versions(cask: dict, expected: str) -> None:
    assert pick(cask)[0] == expected


def test_lag_is_configurable() -> None:
    assert pick(CASK, lag=0)[0] == "4.10.2"
    assert pick(CASK, lag=1)[0] == "4.8.13"


def test_check_mode_detects_stale_file(tmp_path: Path) -> None:
    cask_file, out = tmp_path / "cask.json", tmp_path / "client_version.py"
    cask_file.write_text(json.dumps(CASK))
    args = ["--input", str(cask_file), "--output", str(out)]
    assert main([*args, "--check"]) == 1  # missing
    assert main(args) == 0
    assert 'MARKETING_VERSION = "4.3.3"' in out.read_text()
    assert main([*args, "--check"]) == 0
    cask_file.write_text(json.dumps({**CASK, "version": "4.11.0"}))
    assert main([*args, "--check"]) == 1  # Homebrew moved on


def test_generated_module_is_valid_and_consistent() -> None:
    assert client_version.CANDIDATES[client_version.VERSION_LAG] == client_version.MARKETING_VERSION
    assert render({"version": "4.10.2", "variations": {}}).count("MARKETING_VERSION") == 1


def test_client_registration_reports_the_generated_version() -> None:
    info = ClientInfo("c", "h", "HA", datetime(2026, 1, 1, tzinfo=UTC), datetime.now(UTC), ["t"])
    plist = plistlib.loads(build_client_plist(info))
    assert plist["ApplicationMarketingVersion"] == client_version.MARKETING_VERSION
    assert plist["ApplicationMarketingVersion"] != "4.8.8"  # no longer hardcoded
