from __future__ import annotations

import contextlib
import datetime as dt
import json
import os
import pathlib
import tempfile

from weatherbot import forecast as FC

PER_MODEL = {
    "ecmwf_ifs025": [89.0, 88.0],
    "gfs_seamless": [90.0, 91.0],
    "icon_seamless": [92.0, 88.0],
    "ukmo_seamless": [92.0, 90.0],
    "meteofrance_seamless": [87.0, 86.0],
    "jma_seamless": [88.0, 89.0],
    "gem_seamless": [87.0, 90.0],
    "metno_seamless": [89.0, 88.0],
    "ecmwf_aifs025_single": [90.0, 89.0],
}
EXISTING = ["KNYC", "KMDW", "KAUS", "KDCA", "KLAX", "KBOS"]


@contextlib.contextmanager
def pinned_constants():
    old = os.environ.get("WEATHERBOT_ROLLING_BIAS")
    os.environ["WEATHERBOT_ROLLING_BIAS"] = "0"
    FC.reset_rolling_bias()
    try:
        yield
    finally:
        if old is None:
            os.environ.pop("WEATHERBOT_ROLLING_BIAS", None)
        else:
            os.environ["WEATHERBOT_ROLLING_BIAS"] = old
        FC.reset_rolling_bias()


@contextlib.contextmanager
def rolling_artifact(stations, anchor_age_days=2, schema=1, raw=None):
    old = os.environ.pop("WEATHERBOT_ROLLING_BIAS", None)
    d = tempfile.mkdtemp()
    p = pathlib.Path(d) / "bias_rolling.json"
    if raw is None:
        raw = {
            "schema": schema,
            "anchor": (
                dt.date.today() - dt.timedelta(days=anchor_age_days)
            ).isoformat(),
            "window": 45,
            "n_stations": len(stations),
            "stations": stations,
        }
    p.write_text(json.dumps(raw), encoding="utf-8")
    orig = FC._rolling_path
    FC._rolling_path = lambda: p
    FC.reset_rolling_bias()
    try:
        yield p
    finally:
        FC._rolling_path = orig
        FC.reset_rolling_bias()
        if old is not None:
            os.environ["WEATHERBOT_ROLLING_BIAS"] = old


def _pooled_reference(per_model, idx, kind):
    import statistics as st

    bias = FC.BIAS_HIGH if kind == "high" else FC.BIAS_LOW
    vals = []
    for m, arr in per_model.items():
        if idx >= len(arr) or arr[idx] is None:
            continue
        vals.append(arr[idx] - bias.get(m, 0.0))
    med = FC._combine(vals)
    spread = st.pstdev(vals)
    floor = FC.SIGMA_FLOOR_HIGH if kind == "high" else FC.SIGMA_FLOOR_LOW
    return (med, max(spread, floor))


def test_the_fixture_matches_what_is_actually_served():
    assert sorted(PER_MODEL) == sorted(FC.MODELS), sorted(
        set(PER_MODEL) ^ set(FC.MODELS)
    )


def test_aifs_never_creates_a_per_station_map():
    A = "ecmwf_aifs025_single"
    for name, m in (("high", FC.BIAS_HIGH_BY_STATION), ("low", FC.BIAS_LOW_BY_STATION)):
        for icao, d in m.items():
            assert set(d) != {A}, (
                f"{icao} {name} map contains ONLY AIFS -- it was created by the injection and now replaces the pooled bias for every other member"
            )
            assert len(d) > 1, (icao, name, d)
    assert A in FC.BIAS_HIGH and A in FC.BIAS_LOW
    nomap = [c for c in ("KLAX", "KATL", "KDFW") if c not in FC.BIAS_HIGH_BY_STATION]
    if nomap:
        icao = nomap[0]
        with pinned_constants():
            b = FC.blend(
                {
                    A: [90.0],
                    "gfs_seamless": [90.0],
                    "icon_seamless": [90.0],
                    "ukmo_seamless": [90.0],
                    "jma_seamless": [90.0],
                },
                0,
                "high",
                icao,
            )
            assert b["bias_source"] == "pooled", b["bias_source"]
        assert FC.BIAS_HIGH[A] != 0.0


def test_the_combiner_is_a_trimmed_mean():
    import statistics as st

    v = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 20.0, 21.0]
    assert FC._combine(v) == 35.0 / 6.0, FC._combine(v)
    assert st.median(v) == 3.5
    assert sum(v) / len(v) == 7.0
    assert FC._combine(v) != st.median(v), "reverted to the median"
    assert FC._combine(v) != sum(v) / len(v), "degenerated to a plain mean"
    w = [0.0, 1.0, 16.0, 17.0, 18.0, 19.0, 20.0, 40.0]
    assert FC._combine(w) == 91.0 / 6.0, FC._combine(w)
    assert FC._combine(w) != st.median(w)
    assert FC._combine(w) != sum(w) / len(w)
    clean = [10.0, 11.0, 12.0, 13.0, 14.0, 15.0, 16.0, 17.0]
    rogue = [10.0, 11.0, 12.0, 13.0, 14.0, 15.0, 16.0, 117.0]
    assert FC._combine(clean) == FC._combine(rogue), "the rogue member moved the blend"
    assert abs(sum(rogue) / len(rogue) - sum(clean) / len(clean)) == 12.5
    sym = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0]
    assert FC._combine(sym) == st.median(sym) == 4.5
    assert FC._combine([1.0, 2.0, 3.0, 4.0]) == 2.5
    assert FC._combine([1.0, 2.0, 100.0]) == 2.0


def test_the_measured_floors_are_not_silently_reverted():
    measured_low = {"KSAT": 2.82, "KDEN": 3.83, "KMSY": 2.1, "KOKC": 2.88, "KHOU": 1.77}
    measured_high = {"KDEN": 2.17, "KSFO": 2.15}
    for icao, need in measured_low.items():
        got = FC.SIGMA_FLOOR_LOW_BY_STATION.get(icao, FC.SIGMA_FLOOR_LOW)
        assert got >= need - 1e-09, (
            f"{icao} low floor {got} is below the measured {need}; at the old floor this cell covered as little as 49.2% against 68.3% claimed"
        )
    for icao, need in measured_high.items():
        got = FC.SIGMA_FLOOR_HIGH_BY_STATION.get(icao, FC.SIGMA_FLOOR_HIGH)
        assert got >= need - 1e-09, (icao, got, need)


def test_existing_stations_keep_the_pooled_LOCATION():
    with pinned_constants():
        for kind in ("high", "low"):
            for idx in (0, 1):
                ref_point, _ = _pooled_reference(PER_MODEL, idx, kind)
                for icao in EXISTING:
                    b = FC.blend(PER_MODEL, idx, kind, icao)
                    assert b["point"] == ref_point, (
                        icao,
                        kind,
                        idx,
                        b["point"],
                        ref_point,
                    )
                    assert b["bias_source"] == "pooled", (icao, b["bias_source"])


def test_widened_floors_only_ever_widen():
    with pinned_constants():
        for kind in ("high", "low"):
            pooled = FC.SIGMA_FLOOR_HIGH if kind == "high" else FC.SIGMA_FLOOR_LOW
            per = (
                FC.SIGMA_FLOOR_HIGH_BY_STATION
                if kind == "high"
                else FC.SIGMA_FLOOR_LOW_BY_STATION
            )
            for icao, v in per.items():
                assert v >= pooled, (icao, kind, v, pooled)
            for idx in (0, 1):
                _, ref_sigma = _pooled_reference(PER_MODEL, idx, kind)
                for icao in EXISTING:
                    b = FC.blend(PER_MODEL, idx, kind, icao)
                    assert b["sigma"] >= ref_sigma - 1e-09, (
                        icao,
                        kind,
                        b["sigma"],
                        ref_sigma,
                    )


def test_omitting_icao_is_also_identical():
    with pinned_constants():
        for kind in ("high", "low"):
            ref_point, ref_sigma = _pooled_reference(PER_MODEL, 0, kind)
            b = FC.blend(PER_MODEL, 0, kind)
            assert b["point"] == ref_point and b["sigma"] == ref_sigma


def test_miami_actually_uses_its_own_bias():
    with pinned_constants():
        ref_point, _ = _pooled_reference(PER_MODEL, 0, "high")
        b = FC.blend(PER_MODEL, 0, "high", "KMIA")
        assert b["bias_source"] == "station"
        assert b["point"] != ref_point, "Miami override had no effect — not wired"
        assert b["point"] > ref_point, (b["point"], ref_point)


def test_philadelphia_keeps_pooled_bias_but_a_wider_floor():
    with pinned_constants():
        b = FC.blend(PER_MODEL, 0, "high", "KPHL")
        assert b["bias_source"] == "pooled", "Philly must NOT carry a fitted bias"
        ref_point, _ = _pooled_reference(PER_MODEL, 0, "high")
        assert b["point"] == ref_point
        assert b["sigma"] >= 2.01, b["sigma"]
        assert b["sigma"] > FC.SIGMA_FLOOR_HIGH, "the wider floor is not being applied"


def test_sigma_floor_is_never_narrowed_below_the_pooled_value():
    for icao, v in FC.SIGMA_FLOOR_HIGH_BY_STATION.items():
        assert v >= FC.SIGMA_FLOOR_HIGH, (icao, v)
    for icao, v in FC.SIGMA_FLOOR_LOW_BY_STATION.items():
        assert v >= FC.SIGMA_FLOOR_LOW, (icao, v)


def test_exclusion_still_applies_on_the_fallback_path():
    with pinned_constants():
        b = FC.blend(PER_MODEL, 0, "high", "KPHX")
        assert b["excluded"] == sorted(FC.EXCLUDE_MODELS_BY_STATION["KPHX"]), b[
            "excluded"
        ]
        assert b["n"] == len(PER_MODEL) - 3, b["n"]


def test_rolling_bias_supersedes_the_pooled_constant():
    bias = {m: 5.0 for m in PER_MODEL}
    with rolling_artifact({i: {"high": {"bias": bias}} for i in EXISTING}):
        for icao in EXISTING:
            b = FC.blend(PER_MODEL, 0, "high", icao)
            assert b["bias_source"] == "rolling", (icao, b["bias_source"])
            expect = FC._combine([v[0] - 5.0 for v in PER_MODEL.values()])
            assert abs(b["point"] - expect) < 1e-09, (icao, b["point"], expect)
            assert (
                abs(expect - (FC._combine([v[0] for v in PER_MODEL.values()]) - 5.0))
                < 1e-09
            )


def test_rolling_bias_supersedes_a_station_map_too():
    with rolling_artifact({"KMIA": {"high": {"bias": {m: 1.0 for m in PER_MODEL}}}}):
        b = FC.blend(PER_MODEL, 0, "high", "KMIA")
        assert b["bias_source"] == "rolling"
        with pinned_constants():
            assert b["point"] != FC.blend(PER_MODEL, 0, "high", "KMIA")["point"]


def test_a_station_missing_from_the_artifact_falls_back():
    with rolling_artifact({"KNYC": {"high": {"bias": {m: 5.0 for m in PER_MODEL}}}}):
        assert FC.blend(PER_MODEL, 0, "high", "KBOS")["bias_source"] == "pooled"
        assert FC.blend(PER_MODEL, 0, "low", "KNYC")["bias_source"] == "pooled"


def test_a_stale_artifact_is_ignored():
    bias = {i: {"high": {"bias": {m: 5.0 for m in PER_MODEL}}} for i in EXISTING}
    with rolling_artifact(bias, anchor_age_days=FC.MAX_AGE_DAYS + 1):
        assert FC.blend(PER_MODEL, 0, "high", "KNYC")["bias_source"] == "pooled"
        assert FC.rolling_status()["in_use"] is False
    with rolling_artifact(bias, anchor_age_days=FC.MAX_AGE_DAYS - 1):
        assert FC.blend(PER_MODEL, 0, "high", "KNYC")["bias_source"] == "rolling"


def test_a_malformed_artifact_falls_back_instead_of_serving_garbage():
    for raw in (
        {"schema": 99, "anchor": dt.date.today().isoformat(), "stations": {}},
        {"nonsense": True},
        {"schema": 1, "anchor": "not-a-date", "stations": {"KNYC": {}}},
    ):
        with rolling_artifact(None, raw=raw):
            b = FC.blend(PER_MODEL, 0, "high", "KNYC")
            assert b["bias_source"] == "pooled", (raw, b["bias_source"])


def test_exclusion_is_retired_on_the_rolling_path():
    with rolling_artifact({"KPHX": {"high": {"bias": {m: 1.0 for m in PER_MODEL}}}}):
        b = FC.blend(PER_MODEL, 0, "high", "KPHX")
        assert b["bias_source"] == "rolling"
        assert b["excluded"] is None, b["excluded"]
        assert b["n"] == len(PER_MODEL), b["n"]


def test_the_artifact_is_reread_when_it_changes_on_disk():
    with rolling_artifact(
        {"KNYC": {"high": {"bias": {m: 5.0 for m in PER_MODEL}}}}
    ) as p:
        first = FC.blend(PER_MODEL, 0, "high", "KNYC")["point"]
        p.write_text(
            json.dumps(
                {
                    "schema": 1,
                    "anchor": dt.date.today().isoformat(),
                    "window": 45,
                    "n_stations": 1,
                    "stations": {
                        "KNYC": {"high": {"bias": {m: 1.0 for m in PER_MODEL}}}
                    },
                }
            ),
            encoding="utf-8",
        )
        os.utime(p, (0, 0))
        FC._ROLL["loaded_at"] = 0.0
        second = FC.blend(PER_MODEL, 0, "high", "KNYC")["point"]
        assert abs(second - first - 4.0) < 1e-09, (first, second)


def test_a_cell_carried_forward_too_long_ages_out_on_its_OWN_anchor():
    old = (dt.date.today() - dt.timedelta(days=FC.MAX_AGE_DAYS + 5)).isoformat()
    fresh = (dt.date.today() - dt.timedelta(days=2)).isoformat()
    stations = {
        "KNYC": {
            "high": {
                "bias": {m: 5.0 for m in PER_MODEL},
                "anchor": old,
                "carried_forward": True,
            }
        },
        "KBOS": {"high": {"bias": {m: 5.0 for m in PER_MODEL}, "anchor": fresh}},
    }
    with rolling_artifact(stations):
        assert FC.blend(PER_MODEL, 0, "high", "KNYC")["bias_source"] == "pooled"
        assert FC.blend(PER_MODEL, 0, "high", "KBOS")["bias_source"] == "rolling"


def test_rolling_status_reports_what_is_actually_in_use():
    with rolling_artifact({"KNYC": {"high": {"bias": {m: 5.0 for m in PER_MODEL}}}}):
        s = FC.rolling_status()
        assert s["in_use"] is True and s["window"] == 45 and (s["age_days"] == 2), s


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
    print(f"\n{len(fns) - bad}/{len(fns)} passed")
    raise SystemExit(1 if bad else 0)
