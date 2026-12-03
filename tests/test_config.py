# SPDX-License-Identifier: AGPL-3.0-or-later
from datetime import timedelta

import pytest
from pydantic import ValidationError

from swarmer.cli import main
from swarmer.config import Settings, get_settings


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("90", timedelta(seconds=90)),
        ("30s", timedelta(seconds=30)),
        ("5m", timedelta(minutes=5)),
        ("6h", timedelta(hours=6)),
        ("90d", timedelta(days=90)),
        ("2w", timedelta(weeks=2)),
        ("1h30m", timedelta(hours=1, minutes=30)),
        ("0d", timedelta()),
        ("PT6H", timedelta(hours=6)),
        ("01:00:00", timedelta(hours=1)),
    ],
)
def test_durations(monkeypatch: pytest.MonkeyPatch, value: str, expected: timedelta) -> None:
    monkeypatch.setenv("SWARMER_UPDATE_INTERVAL", value)
    assert Settings(_env_file=None).update_interval == expected  # type: ignore[call-arg]


@pytest.mark.parametrize("value", ["soon", "5 minutes", "h5", "5x"])
def test_bad_durations_are_refused(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("SWARMER_DRIFT_INTERVAL", value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # type: ignore[call-arg]


@pytest.mark.parametrize(
    ("name", "value", "hint"),
    [
        ("SWARMER_SECRET_KEY", "too-short", "swarmer generate-key"),
        ("SWARMER_AGE_KEY", "AGE-SECRET-KEY-1NOPE", "swarmer generate-age-key"),
    ],
)
def test_malformed_keys_are_explained(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    name: str,
    value: str,
    hint: str,
) -> None:
    monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    try:
        assert main(["server", "--no-migrate"]) == 2
    finally:
        get_settings.cache_clear()
    err = capsys.readouterr().err
    assert err.startswith(f"{name}: ")
    assert hint in err
    assert value not in err
