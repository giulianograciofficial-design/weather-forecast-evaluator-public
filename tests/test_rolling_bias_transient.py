from __future__ import annotations

import contextlib
import datetime as dt
import json
import os
import pathlib
import tempfile
from unittest import mock

from weatherbot import forecast as FC

MODELS = ["ecmwf_ifs025", "gfs_seamless", "icon_seamless", "ukmo_seamless"]
PER_MODEL = {m: [88.0 + i, 87.0] for i, m in enumerate(MODELS)}


def _artifact(bias_value):
    return {
        "schema": 1,
        "anchor": (dt.date.today() - dt.timedelta(days=2)).isoformat(),
        "window": 45,
        "n_stations": 1,
        "stations": {"KNYC": {"high": {"bias": {m: bias_value for m in MODELS}}}},
    }


def _write(p, obj_or_text, mtime):
    p.write_text(
        obj_or_text if isinstance(obj_or_text, str) else json.dumps(obj_or_text),
        encoding="utf-8",
    )
    os.utime(p, (mtime, mtime))


def _tick():
    FC._ROLL["loaded_at"] = 0.0


def _bias():
    _tick()
    b = FC.rolling_bias("KNYC", "high")
    return None if b is None else b[MODELS[0]]


@contextlib.contextmanager
def _artifact_file():
    old_env = os.environ.pop("WEATHERBOT_ROLLING_BIAS", None)
    p = pathlib.Path(tempfile.mkdtemp()) / "bias_rolling.json"
    orig = FC._rolling_path
    FC._rolling_path = lambda: p
    FC.reset_rolling_bias()
    try:
        yield p
    finally:
        FC._rolling_path = orig
        FC.reset_rolling_bias()
        if old_env is not None:
            os.environ["WEATHERBOT_ROLLING_BIAS"] = old_env


@contextlib.contextmanager
def _fail(method, target, times=1, exc=PermissionError(13, "Permission denied")):
    real = getattr(pathlib.Path, method)
    left = [times]

    def fake(self, *a, **k):
        if self == target and left[0] > 0:
            left[0] -= 1
            raise exc
        return real(self, *a, **k)

    with mock.patch.object(pathlib.Path, method, fake):
        yield


def test_a_transient_read_error_keeps_the_previous_map_and_the_next_tick_rereads():
    with _artifact_file() as p:
        _write(p, _artifact(5.0), 1000000)
        assert _bias() == 5.0
        mt_a = FC._ROLL["mtime"]
        _write(p, _artifact(1.0), 2000000)
        with _fail("read_text", p):
            assert _bias() == 5.0, "a read error dropped the previous good map"
            assert FC.blend(PER_MODEL, 0, "high", "KNYC")["bias_source"] == "rolling"
        assert FC._ROLL["mtime"] == mt_a, "mtime advanced on a failed read"
        s = FC.rolling_status()
        assert s.get("in_use") is True and s.get("read_errors") == 1, s
        assert s.get("last_read_failed") is True, s
        assert str(s.get("last_read_error", "")).startswith("PermissionError"), s
        assert _bias() == 1.0, "the failed read latched: the new map was never loaded"
        s = FC.rolling_status()
        assert s.get("read_errors") == 1 and (not s.get("last_read_failed")), s


def test_a_first_read_that_fails_falls_back_for_one_tick_only():
    with _artifact_file() as p:
        _write(p, _artifact(5.0), 1000000)
        with _fail("read_text", p):
            assert _bias() is None
            assert FC.blend(PER_MODEL, 0, "high", "KNYC")["bias_source"] == "pooled"
        s = FC.rolling_status()
        assert s.get("in_use") is False and s.get("error") == "unreadable", s
        assert s.get("read_errors") == 1, s
        assert _bias() == 5.0, "a failed first read latched the constants"


def test_a_stat_error_does_not_blank_the_map():
    with _artifact_file() as p:
        _write(p, _artifact(5.0), 1000000)
        assert _bias() == 5.0
        with _fail("stat", p):
            assert _bias() == 5.0, "a stat() error blanked the map for 30 s"
        s = FC.rolling_status()
        assert s.get("read_errors") == 1 and s.get("last_read_failed") is True, s
        assert _bias() == 5.0
        s = FC.rolling_status()
        assert s.get("read_errors") == 1 and (not s.get("last_read_failed")), s
        assert _bias() == 5.0
        assert not FC.rolling_status().get("last_read_failed")


def test_a_persistently_malformed_new_file_keeps_the_old_map_and_keeps_counting():
    with _artifact_file() as p:
        _write(p, _artifact(5.0), 1000000)
        assert _bias() == 5.0
        _write(p, '{"schema": 1, "anchor": "2026-09-2', 2000000)
        assert _bias() == 5.0
        assert _bias() == 5.0
        s = FC.rolling_status()
        assert s.get("read_errors") == 2 and s.get("last_read_failed") is True, s
        assert "JSONDecodeError" in s.get("last_read_error", ""), s
        _write(p, _artifact(2.0), 3000000)
        assert _bias() == 2.0


def test_a_deleted_artifact_still_falls_back_to_the_constants():
    with _artifact_file() as p:
        _write(p, _artifact(5.0), 1000000)
        assert _bias() == 5.0
        p.unlink()
        assert _bias() is None
        assert FC.blend(PER_MODEL, 0, "high", "KNYC")["bias_source"] == "pooled"


def test_a_valid_but_unusable_file_is_still_a_real_state_not_an_error():
    with _artifact_file() as p:
        _write(p, _artifact(5.0), 1000000)
        assert _bias() == 5.0
        bad = _artifact(1.0)
        bad["schema"] = 99
        _write(p, bad, 2000000)
        assert _bias() is None
        assert FC.rolling_status().get("in_use") is False


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    bad = 0
    for fn in fns:
        try:
            fn()
            print(f"  PASS  {fn.__name__}")
        except AssertionError as e:
            bad += 1
            print(f"  FAIL  {fn.__name__}: {e}")
        except Exception as e:
            bad += 1
            print(f"  ERROR {fn.__name__}: {type(e).__name__}: {e}")
    print(f"\n{len(fns) - bad}/{len(fns)} passed")
    raise SystemExit(1 if bad else 0)
