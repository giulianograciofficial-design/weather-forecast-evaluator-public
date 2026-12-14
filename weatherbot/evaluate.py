"""Capture tomorrow's forecast and grade closed local days on subsequent runs."""

import argparse
import datetime as dt
import json
import statistics
from zoneinfo import ZoneInfo

from weatherbot import forecast as fc
from weatherbot import obs
from weatherbot.stations import STATIONS

WINDOW = 45
LAG = 3
MIN_DAYS = 20
KINDS = {"high": max, "low": min}
DAY = dt.timedelta(days=1)


def observations(station, day):
    zone = ZoneInfo(station["tz"])
    start = dt.datetime.combine(day, dt.time(), zone)

    def utc(t):
        return t.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    url = f"https://api.weather.gov/stations/{station['icao']}/observations?start={utc(start)}&end={utc(start + DAY)}&limit=500"
    payload = json.loads(obs._get(url, accept="application/geo+json"))
    # The API includes a cursor to earlier days even for short, bounded results.
    if len(payload["features"]) >= 500:
        raise ValueError("Incomplete observation page")
    samples = {}
    for item in payload["features"]:
        p = item["properties"]
        when = dt.datetime.fromisoformat(p["timestamp"]).astimezone(zone)
        if when.date() != day:
            continue
        group = obs.RE_T.search(obs._remark_text(p.get("rawMessage")))
        temp = p.get("temperature") or {}
        if group:
            value = obs.dec(*group.groups()[:2])
        elif temp.get("value") is not None and temp.get("unitCode", "").endswith(
            ":degC"
        ):
            value = temp["value"]
        else:
            continue
        f = obs.c_to_f(value)
        if obs._plausible(f):
            samples[when.timestamp()] = f
    times = [start.timestamp(), *sorted(samples), (start + DAY).timestamp()]
    if not samples or any(b - a > 7200 for a, b in zip(times, times[1:])):
        return None
    return {k: round(fn(samples.values()), 1) for k, fn in KINDS.items()}


def fit(history, today):
    cutoff = today - LAG * DAY
    eligible = {
        dt.date.fromisoformat(d): r
        for d, r in history.items()
        if "actual" in r and dt.date.fromisoformat(d) <= cutoff
    }
    if not eligible:
        return {}
    anchor = max(eligible)
    rows = [r for d, r in eligible.items() if (anchor - d).days < WINDOW]
    cells = {}
    for k in KINDS:
        bias = {}
        for model in fc.MODELS:
            errors = [
                r[k]["raw"][model] - r["actual"][k]
                for r in rows
                if model in r[k]["raw"]
            ]
            if len(errors) >= MIN_DAYS:
                bias[model] = round(statistics.median(errors), 2)
        if len(bias) >= 5 and max(map(abs, bias.values())) <= 30:
            cells[k] = {"anchor": anchor.isoformat(), "bias": bias}
    return cells


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, allow_nan=False), encoding="utf8")
    tmp.replace(path)


def run(code):
    station = STATIONS[code]
    zone = ZoneInfo(station["tz"])
    today = dt.datetime.now(zone).date()
    path = fc._rolling_path()
    archive = path.with_name(code + ".json")
    history = json.loads(archive.read_text(encoding="utf8")) if archive.exists() else {}
    for key, row in sorted(history.items()):
        day = dt.date.fromisoformat(key)
        if "actual" in row or not today - 6 * DAY <= day < today:
            continue
        actual = observations(station, day)
        if actual is None:
            print(key, "insufficient coverage")
            continue
        row["actual"] = actual
        row["absolute_error"] = {
            k: round(abs(row[k]["point"] - actual[k]), 2) for k in KINDS
        }
        save(archive, history)
        print(key, "absolute error (F)", row["absolute_error"])
    state = (
        json.loads(path.read_text(encoding="utf8"))
        if path.exists()
        else {"schema": 1, "stations": {}}
    )
    state["stations"][code] = fit(history, today)
    state.update(anchor=today.isoformat(), window=WINDOW)
    save(path, state)
    fc.reset_rolling_bias()
    key = (today + DAY).isoformat()
    if key not in history:
        data = fc.city_forecast(station["lat"], station["lon"], station["tz"])
        idx = data["days"].index(key)
        row = {k: fc.blend(data[k], idx, k, code) for k in KINDS}
        if any(r["point"] is None for r in row.values()):
            raise ValueError("Insufficient models")
        now = dt.datetime.now(zone)
        if now.date() != today:
            raise ValueError("Local midnight crossed. Run again.")
        row["issued"] = now.isoformat()
        history[key] = row
        save(archive, history)
    for k in KINDS:
        result = history[key][k]
        print(
            code,
            key,
            k,
            round(result["point"], 2),
            "F",
            result["n"],
            "members",
            result["bias_source"],
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("station", choices=sorted(STATIONS))
    run(parser.parse_args().station)
