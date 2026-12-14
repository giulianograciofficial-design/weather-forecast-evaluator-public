import datetime as dt
import json
from zoneinfo import ZoneInfo

from weatherbot import evaluate as ev


def test_fit_window_lag_and_minimum():
    today = dt.date(2025, 6, 1)
    history = {}
    for age in [*range(3, 22), 48, 2]:
        raw = {m: 72 if 3 <= age <= 47 else 99 for m in ev.fc.MODELS}
        history[(today - age * ev.DAY).isoformat()] = {
            "actual": {"high": 70},
            "high": {"raw": raw},
            "low": {"raw": {}},
        }
    assert ev.fit(history, today) == {}
    history[(today - 47 * ev.DAY).isoformat()] = history[
        (today - 3 * ev.DAY).isoformat()
    ]
    assert ev.fit(history, today)["high"]["bias"] == dict.fromkeys(ev.fc.MODELS, 2)


def test_observations(monkeypatch):
    day = dt.date(2025, 1, 1)
    start = dt.datetime(2025, 1, 1, tzinfo=ZoneInfo("America/New_York"))

    def feature(h):
        return {
            "properties": {
                "timestamp": (start + dt.timedelta(hours=h)).isoformat(),
                "temperature": {
                    "value": 10 if h < 24 else 40,
                    "unitCode": "wmoUnit:degC",
                },
                "rawMessage": "METAR KNYC RMK T10050000" if h == 1 else "",
            }
        }

    items = [feature(i) for i in range(25)]
    monkeypatch.setattr(
        ev.obs,
        "_get",
        lambda *a, **kw: json.dumps(
            {"features": items, "pagination": {"next": "older"}}
        ),
    )
    assert ev.observations(ev.STATIONS["KNYC"], day) == {"high": 50, "low": 31.1}
    del items[4:6]
    assert ev.observations(ev.STATIONS["KNYC"], day) is None


def test_dont_duplicate_unnamed_series(monkeypatch):
    monkeypatch.setattr(
        ev.fc,
        "_get",
        lambda url: {"daily": {"time": ["today"], "temperature_2m_max": [55]}},
    )
    assert ev.fc.city_forecast(0, 0, "UTC")["models_used"] == []


def test_grade_and_preserve_first_issue(monkeypatch, tmp_path):
    today = dt.datetime.now(ZoneInfo("America/New_York")).date()
    archive = tmp_path / "KNYC.json"
    yesterday = (today - ev.DAY).isoformat()
    tomorrow = (today + ev.DAY).isoformat()
    ev.save(archive, {yesterday: {"high": {"point": 62}, "low": {"point": 39}}})
    monkeypatch.setattr(ev.fc, "_rolling_path", lambda: tmp_path / "bias_rolling.json")
    monkeypatch.setattr(ev, "observations", lambda *a: {"high": 60, "low": 40})
    models = {m: [65] for m in ev.fc.MODELS}
    monkeypatch.setattr(
        ev.fc,
        "city_forecast",
        lambda *a: {"days": [tomorrow], "high": models, "low": models},
    )
    ev.run("KNYC")
    before = archive.read_bytes()
    assert json.loads(before)[yesterday]["absolute_error"] == {"high": 2, "low": 1}
    models.clear()
    ev.run("KNYC")
    assert before == archive.read_bytes()
    ev.fc.reset_rolling_bias()
