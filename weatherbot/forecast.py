from __future__ import annotations

import json
import math
import statistics as st
import urllib.parse
import urllib.request

MODELS = [
    "ecmwf_ifs025",
    "gfs_seamless",
    "icon_seamless",
    "ukmo_seamless",
    "meteofrance_seamless",
    "jma_seamless",
    "gem_seamless",
    "metno_seamless",
    "ecmwf_aifs025_single",
]
BIAS_HIGH = {
    "gem_global": -1.3,
    "ukmo_seamless": -0.54,
    "icon_seamless": -0.43,
    "metno_seamless": 0.12,
    "knmi_seamless": 0.12,
    "dmi_seamless": 0.12,
    "gfs_seamless": -0.14,
    "gem_seamless": 1.4,
    "meteofrance_seamless": -1.79,
    "jma_seamless": -1.84,
    "ecmwf_ifs025": 1.17,
}
BIAS_LOW = {
    "ecmwf_ifs025": 0.44,
    "metno_seamless": 0.21,
    "knmi_seamless": 0.21,
    "dmi_seamless": 0.21,
    "icon_seamless": 0.54,
    "gfs_seamless": -1.6,
    "jma_seamless": 2.19,
    "ukmo_seamless": 2.26,
    "gem_seamless": -1.16,
    "meteofrance_seamless": 0.92,
}
SIGMA_FLOOR_HIGH = 1.84
SIGMA_FLOOR_LOW = 1.63
BIAS_HIGH_BY_STATION: dict[str, dict[str, float]] = {
    "KMIA": {
        "ecmwf_ifs025": -4.1,
        "metno_seamless": -2.6,
        "knmi_seamless": -2.6,
        "dmi_seamless": -2.6,
        "gfs_seamless": -1.9,
        "icon_seamless": -1.7,
        "ukmo_seamless": -1.5,
        "jma_seamless": -1.4,
        "meteofrance_seamless": -1.3,
        "gem_seamless": -0.6,
    }
}
BIAS_LOW_BY_STATION: dict[str, dict[str, float]] = {
    "KMIA": {
        "gem_seamless": -3.5,
        "gfs_seamless": -2.1,
        "ukmo_seamless": 1.9,
        "metno_seamless": -1.5,
        "knmi_seamless": -1.5,
        "dmi_seamless": -1.5,
    }
}
SIGMA_FLOOR_HIGH_BY_STATION = {
    "KAUS": 3.0,
    "KBOS": 2.56,
    "KDCA": 3.24,
    "KLAX": 2.98,
    "KMDW": 2.65,
    "KNYC": 2.53,
    "KPHL": 2.98,
    "KDEN": 3.25,
    "KSFO": 3.21,
}
SIGMA_FLOOR_LOW_BY_STATION: dict[str, float] = {
    "KAUS": 3.95,
    "KBOS": 2.89,
    "KDCA": 2.66,
    "KMDW": 2.65,
    "KMIA": 2.01,
    "KNYC": 3.32,
    "KPHL": 2.95,
    "KSAT": 2.96,
    "KDEN": 3.83,
    "KMSY": 2.1,
    "KOKC": 2.88,
    "KHOU": 1.77,
}
BIAS_AIFS_HIGH = -2.2
BIAS_AIFS_LOW = -0.2
BIAS_AIFS_HIGH_BY_STATION = {
    "KATL": -4.5,
    "KAUS": -2.7,
    "KBOS": -4.3,
    "KDEN": -0.8,
    "KDFW": -3.6,
    "KHOU": -2.1,
    "KLAS": -2.5,
    "KLAX": 4.3,
    "KMDW": -2.2,
    "KMIA": -5.1,
    "KMSP": -1.5,
    "KMSY": -3.2,
    "KNYC": -0.4,
    "KPHL": -1.8,
    "KPHX": -1.6,
    "KSAT": -0.7,
    "KSEA": -4.2,
}
BIAS_AIFS_LOW_BY_STATION = {
    "KATL": -1.6,
    "KAUS": 1.3,
    "KBOS": 0.1,
    "KDCA": 0.2,
    "KDEN": 2.8,
    "KDFW": -0.6,
    "KHOU": -0.7,
    "KLAS": -5.3,
    "KLAX": -0.5,
    "KMIA": 1.7,
    "KMSP": -0.2,
    "KMSY": 1.7,
    "KNYC": 0.8,
    "KOKC": 1.9,
    "KPHX": -3.3,
    "KSAT": -1.3,
    "KSEA": -0.7,
}
try:
    from weatherbot import station_bias as _SB

    for _m, _dst in (
        (_SB.BIAS_HIGH_BY_STATION, BIAS_HIGH_BY_STATION),
        (_SB.BIAS_LOW_BY_STATION, BIAS_LOW_BY_STATION),
        (_SB.SIGMA_FLOOR_HIGH_BY_STATION, SIGMA_FLOOR_HIGH_BY_STATION),
        (_SB.SIGMA_FLOOR_LOW_BY_STATION, SIGMA_FLOOR_LOW_BY_STATION),
    ):
        for _k, _v in _m.items():
            _dst.setdefault(_k, _v)
    for _src, _dst in (
        (BIAS_AIFS_HIGH_BY_STATION, BIAS_HIGH_BY_STATION),
        (BIAS_AIFS_LOW_BY_STATION, BIAS_LOW_BY_STATION),
    ):
        for _stn, _v in _src.items():
            if _stn in _dst:
                _dst[_stn].setdefault("ecmwf_aifs025_single", _v)
    BIAS_HIGH.setdefault("ecmwf_aifs025_single", BIAS_AIFS_HIGH)
    BIAS_LOW.setdefault("ecmwf_aifs025_single", BIAS_AIFS_LOW)
    EXCLUDE_MODELS_BY_STATION: dict[str, tuple] = dict(_SB.EXCLUDE_MODELS_BY_STATION)
except ImportError:
    EXCLUDE_MODELS_BY_STATION = {}
USE_ROLLING_BIAS = True
MAX_AGE_DAYS = 60
_ROLL = {
    "loaded_at": 0.0,
    "mtime": None,
    "data": None,
    "meta": None,
    "read_errors": 0,
    "last_read_error": None,
}


def _rolling_path():
    import pathlib

    return pathlib.Path(__file__).resolve().parent.parent / "data" / "bias_rolling.json"


def _clean_stations(raw):
    out = {}
    if not isinstance(raw, dict):
        return out
    for icao, cell in raw.items():
        if not isinstance(icao, str) or not isinstance(cell, dict):
            continue
        keep = {}
        for kind, c in cell.items():
            if kind not in ("high", "low") or not isinstance(c, dict):
                continue
            bias = c.get("bias")
            if not isinstance(bias, dict) or not bias:
                continue
            clean = {
                m: float(v)
                for m, v in bias.items()
                if isinstance(m, str)
                and isinstance(v, (int, float))
                and (not isinstance(v, bool))
                and math.isfinite(v)
            }
            if len(clean) != len(bias):
                continue
            anchor = c.get("anchor")
            if anchor is not None and (not isinstance(anchor, str)):
                continue
            entry = {"bias": clean}
            if anchor is not None:
                entry["anchor"] = anchor
            if isinstance(c.get("carried_forward"), bool):
                entry["carried_forward"] = c["carried_forward"]
            keep[kind] = entry
        if keep:
            out[icao] = keep
    return out


def rolling_bias(icao: str | None, kind: str):
    import datetime as _dt
    import json as _json
    import os
    import time as _time

    if not USE_ROLLING_BIAS or os.environ.get("WEATHERBOT_ROLLING_BIAS") == "0":
        return None
    now = _time.time()
    if now - _ROLL["loaded_at"] > 30.0:
        _ROLL["loaded_at"] = now
        p = _rolling_path()
        try:
            mt = p.stat().st_mtime
        except FileNotFoundError:
            _ROLL.update(mtime=None, data=None, meta=None)
            return None
        except OSError as e:
            _note_rolling_read_error(e)
            mt = _ROLL["mtime"]
        else:
            if mt == _ROLL["mtime"] and (_ROLL["meta"] or {}).get("last_read_failed"):
                _ROLL["meta"] = dict(_ROLL["meta"], last_read_failed=False)
        if mt != _ROLL["mtime"]:
            try:
                d = _json.loads(p.read_text(encoding="utf-8"))
                anchor = _dt.date.fromisoformat(d["anchor"])
                age = (_dt.date.today() - anchor).days
                cleaned = _clean_stations(d.get("stations"))
                ok = d.get("schema") == 1 and age <= MAX_AGE_DAYS and bool(cleaned)
                _ROLL.update(
                    mtime=mt,
                    data=cleaned if ok else None,
                    meta={
                        "anchor": d.get("anchor"),
                        "age_days": age,
                        "window": d.get("window"),
                        "fitted_at": d.get("fitted_at"),
                        "n_stations": d.get("n_stations"),
                        "n_usable": len(cleaned),
                        "in_use": bool(ok),
                        "read_errors": _ROLL.get("read_errors", 0),
                        "last_read_error": _ROLL.get("last_read_error"),
                    },
                )
            except Exception as e:
                _note_rolling_read_error(e)
    if not _ROLL["data"] or not icao:
        return None
    cell = (_ROLL["data"].get(icao) or {}).get(kind)
    if not cell or not cell.get("bias"):
        return None
    cell_anchor = cell.get("anchor")
    if cell_anchor:
        try:
            if (
                _dt.date.today() - _dt.date.fromisoformat(cell_anchor)
            ).days > MAX_AGE_DAYS:
                return None
        except ValueError:
            return None
    return cell["bias"]


def _note_rolling_read_error(e: Exception) -> None:
    import datetime as _dt

    _ROLL["read_errors"] = _ROLL.get("read_errors", 0) + 1
    _ROLL["last_read_error"] = "{} at {}".format(
        type(e).__name__, _dt.datetime.now(_dt.UTC).isoformat(timespec="seconds")
    )
    meta = (
        dict(_ROLL["meta"] or {})
        if _ROLL["data"]
        else {"in_use": False, "error": "unreadable"}
    )
    meta.update(
        read_errors=_ROLL["read_errors"],
        last_read_failed=True,
        last_read_error=_ROLL["last_read_error"],
    )
    _ROLL["meta"] = meta


def rolling_status() -> dict:
    rolling_bias(None, "high")
    return dict(_ROLL["meta"] or {"in_use": False, "error": "never loaded"})


def reset_rolling_bias():
    _ROLL.update(
        loaded_at=0.0,
        mtime=None,
        data=None,
        meta=None,
        read_errors=0,
        last_read_error=None,
    )


def _get(url: str, timeout: int = 45):
    r = urllib.request.Request(url, headers={"User-Agent": "forecast-evaluator"})
    return json.loads(urllib.request.urlopen(r, timeout=timeout).read().decode())


def city_forecast(lat: float, lon: float, tz: str) -> dict:
    u = "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(
        {
            "latitude": lat,
            "longitude": lon,
            "daily": "temperature_2m_max,temperature_2m_min",
            "hourly": "temperature_2m",
            "models": ",".join(MODELS),
            "forecast_days": 2,
            "temperature_unit": "fahrenheit",
            "timezone": tz,
        }
    )
    d = _get(u)
    daily, hourly = (d.get("daily") or {}, d.get("hourly") or {})
    days = daily.get("time") or []

    def series(kind, model):
        return daily.get(f"temperature_2m_{kind}_{model}")

    out = {"days": days[:2], "high": {}, "low": {}, "hourly": {}, "models_used": []}
    for m in MODELS:
        hi, lo = (series("max", m), series("min", m))
        if not hi:
            continue
        out["models_used"].append(m)
        out["high"][m] = [
            hi[i] if i < len(hi) else None for i in range(min(2, len(days)))
        ]
        out["low"][m] = (
            [lo[i] if i < len(lo) else None for i in range(min(2, len(days)))]
            if lo
            else [None, None]
        )
    ht = hourly.get("time") or []
    for m in MODELS:
        k = f"temperature_2m_{m}"
        if k in hourly:
            out["hourly"][m] = list(zip(ht[:36], hourly[k][:36]))
    return out


def blend(per_model: dict, idx: int, kind: str, icao: str | None = None) -> dict:
    pooled = BIAS_HIGH if kind == "high" else BIAS_LOW
    per_stn = BIAS_HIGH_BY_STATION if kind == "high" else BIAS_LOW_BY_STATION
    roll = rolling_bias(icao, kind)
    if roll is not None:
        bias, source = (roll, "rolling")
    elif icao in per_stn:
        bias, source = (per_stn[icao], "station")
    else:
        bias, source = (pooled, "pooled")
    dropped = (
        set() if source == "rolling" else set(EXCLUDE_MODELS_BY_STATION.get(icao, ()))
    )
    vals, raw = ([], {})
    for m, arr in per_model.items():
        if idx >= len(arr) or arr[idx] is None:
            continue
        raw[m] = arr[idx]
        if m in dropped:
            continue
        vals.append(arr[idx] - bias.get(m, 0.0))
    if len(vals) < 3:
        return {
            "point": None,
            "sigma": None,
            "n": len(vals),
            "spread": None,
            "raw": raw,
        }
    med = _combine(vals)
    spread = st.pstdev(vals) if len(vals) > 1 else 0.0
    if kind == "high":
        floor = SIGMA_FLOOR_HIGH_BY_STATION.get(icao, SIGMA_FLOOR_HIGH)
    else:
        floor = SIGMA_FLOOR_LOW_BY_STATION.get(icao, SIGMA_FLOOR_LOW)
    return {
        "point": med,
        "sigma": max(spread, floor),
        "n": len(vals),
        "spread": spread,
        "raw": raw,
        "bias_source": source,
        "excluded": sorted(dropped) or None,
    }


def _combine(vals):
    if len(vals) < 5:
        return st.median(vals)
    s = sorted(vals)[1:-1]
    return sum(s) / len(s)
