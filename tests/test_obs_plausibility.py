from __future__ import annotations

from weatherbot import obs as O

STRIP = [
    "RMK AO2 PK WND 11028/0034 SLP123",
    "RMK AO2 PKWND 11028/2334 SLP123",
    "RMK AO2 PKK WND 20015/0044 SLP100",
    "RMK AO2 PK  WND 10999/1200 SLP100",
    "RMK AO2 PK WND 40128/0034 SLP100",
    "RMK AO2 PNK WND 20030/2359 OCNL LTGICCG VC SE-SW-W TSB27 TS VC",
    "RMK AO2 QX WND 20030/2359 SLP100",
]
KEEP = [
    "RMK AO2 SLP251 T00611061",
    "RMK AO2 10256 20211 SLP100",
    "RMK AO2 401560211 SLP100",
    "RMK AO2 51018 SLP229",
    "RMK AO2 P0007 T02220194",
    "RMK AO2 4/012 SNINCR 2/10 T01000100",
    "RMK AO2 WSHFT 0207 T01890128",
]


def _fab(raw: str):
    s = O._strip_collisions(raw)
    mx, mn = (O.RE_MAX6.search(s), O.RE_MIN6.search(s))
    return (
        O.c_to_f(O.dec(mx.group(1), mx.group(2))) if mx else None,
        O.c_to_f(O.dec(mn.group(1), mn.group(2))) if mn else None,
    )


def run() -> int:
    fails = 0
    print("  PEAK-WIND STRIP -- must remove the wind group (no fabricated temp):")
    for raw in STRIP:
        mx, mn = _fab(raw)
        ok = mx is None and mn is None
        fails += 0 if ok else 1
        print(
            f"    {raw[:44]:<46} max={mx} min={mn}  {('ok' if ok else '*** STILL FABRICATES ***')}"
        )
    print("  KEEP -- a line with no peak-wind group must be left untouched:")
    for raw in KEEP:
        ok = O._strip_collisions(raw) == raw
        fails += 0 if ok else 1
        print(
            f"    {raw[:44]:<46} unchanged by strip   {('ok' if ok else '*** WRONGLY STRIPPED ***')}"
        )
    mx1, _ = _fab("RMK AO2 PKWND 11028/2334")
    _, mn1 = _fab("RMK AO2 PKK WND 20015/0044")
    fixed = mx1 is None and mn1 is None
    print(
        f"\n  the two archive spellings no longer fabricate 27.0F / 34.7F   {('ok' if fixed else '*** FAIL ***')}"
    )
    fails += 0 if fixed else 1
    print("\n  PHYSICAL ENVELOPE -- bounds a fabrication, never a real reading:")
    cases = [
        (99.9, True),
        (-40.0, True),
        (120.0, True),
        (-29.0, True),
        (211.8, False),
        (-147.8, False),
        (140.1, False),
        (-60.1, False),
        (None, False),
    ]
    for v, keep in cases:
        got = O._plausible(v)
        ok = got == keep
        fails += 0 if ok else 1
        print(
            f"    {v!s:>8}F  keep={keep!s:<5} got={got!s:<5} {('ok' if ok else '*** FAIL ***')}"
        )
    pool = [88.0, 211.8, 91.0, -147.8]
    keep, dropped = O._filter_pool(pool)
    ok = keep == [88.0, 91.0] and dropped == 2
    print(
        f"\n  _filter_pool keeps the 2 real, drops+counts the 2 fabricated   {('ok' if ok else '*** FAIL ***')} (keep={keep} dropped={dropped})"
    )
    fails += 0 if ok else 1
    keep2, _ = O._filter_pool([90.0, O.c_to_f(99.9)])
    winner = round(max(keep2), 1)
    ok = winner == 90.0
    print(
        f"  a +99.9C fabrication does not become the running max         {('ok' if ok else '*** FAIL ***')} (max={winner})"
    )
    fails += 0 if ok else 1
    print(f"\n  {('ALL PASS' if fails == 0 else str(fails) + ' FAILURE(S)')}")
    return fails


def test_obs_plausibility():
    assert run() == 0


if __name__ == "__main__":
    raise SystemExit(1 if run() else 0)
