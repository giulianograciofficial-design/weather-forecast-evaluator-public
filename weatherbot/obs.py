import re
import urllib.parse
import urllib.request

RE_T = re.compile("\\bT([01])(\\d{3})([01])(\\d{3})\\b")
RE_MAX6 = re.compile("\\b1([01])(\\d{3})\\b")
RE_MIN6 = re.compile("\\b2([01])(\\d{3})\\b")
UA = {"User-Agent": "weather-forecast-evaluator"}
RE_PKWND = re.compile("\\bP[A-Z]{0,2}\\s*WND\\s+\\d+(?:/\\d+)?\\b")
RE_WINDBODY = re.compile("\\b\\d{5,6}/\\d{4}\\b")


def _strip_collisions(m: str) -> str:
    s = RE_PKWND.sub(" ", m or "")
    return RE_WINDBODY.sub(" ", s)


def _remark_text(m: str) -> str:
    raw = m or ""
    if " RMK " not in raw:
        return ""
    return _strip_collisions(raw.split(" RMK ", 1)[1])


def _get(url: str, timeout: int = 30, accept: str | None = None) -> str:
    h = dict(UA)
    if accept:
        h["Accept"] = accept
    return (
        urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout)
        .read()
        .decode(errors="replace")
    )


def c_to_f(c):
    return c * 9.0 / 5.0 + 32.0


def dec(sign, digits):
    v = int(digits) / 10.0
    return -v if sign == "1" else v


PLAUSIBLE_F = (-60.0, 140.0)


def _plausible(f) -> bool:
    return f is not None and PLAUSIBLE_F[0] <= f <= PLAUSIBLE_F[1]


def _filter_pool(pool: list) -> tuple[list, int]:
    keep = [f for f in pool if _plausible(f)]
    return (keep, len(pool) - len(keep))
