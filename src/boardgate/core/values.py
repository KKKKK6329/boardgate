"""电子元件值解析与归一化（离线、确定性）。

支持：容值（pF/nF/uF/µF/mF/F）、阻值（R/k/M、2R2、4K7 写法）、
感值（nH/uH/mH）、电压（V/mV/kV）。解析不了返回 None，绝不猜。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

_PREFIX = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6,
           "m": 1e-3, "": 1.0, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9}

# 2R2 / 4K7 / 1M5 这类把单位字母当小数点的写法
_INLINE = re.compile(r"^(\d+)([RrKkMm])(\d+)$")
_NORMAL = re.compile(
    r"^(\d+(?:\.\d+)?)\s*([pnuµμmMkKG]?)\s*(F|H|Ω|ohm|R|V|A)?$", re.IGNORECASE)


@dataclass
class ParsedValue:
    raw: str
    kind: str        # capacitance / resistance / inductance / voltage / current
    si_value: float  # 法拉 / 欧姆 / 亨利 / 伏 / 安


def parse_value(raw: str) -> Optional[ParsedValue]:
    if not raw:
        return None
    s = raw.strip().replace(" ", "")
    # 去掉容差后缀如 100uF/20% 、10k±1%
    s = re.split(r"[/±]", s)[0]
    m = _INLINE.match(s)
    if m:
        whole, unit, frac = m.groups()
        mult = {"R": 1.0, "r": 1.0, "K": 1e3, "k": 1e3, "M": 1e6, "m": 1e-3}[unit]
        return ParsedValue(raw, "resistance",
                           (int(whole) + int(frac) / 10 ** len(frac)) * mult)
    m = _NORMAL.match(s)
    if not m:
        return None
    num, prefix, unit = m.groups()
    unit = (unit or "").upper()
    kind = {"F": "capacitance", "H": "inductance", "Ω": "resistance",
            "OHM": "resistance", "R": "resistance", "V": "voltage",
            "A": "current"}.get(unit)
    if kind is None:
        return None
    # 电阻的 M 是兆欧、电容的 m 是毫法，靠大小写区分；正则已保留原样
    mult = _PREFIX.get(prefix)
    if mult is None:
        return None
    return ParsedValue(raw, kind, float(num) * mult)


def values_equal(a: str, b: str, rel_tol: float = 0.01) -> Optional[bool]:
    """两值是否等价；任一解析不了返回 None（未知，不下结论）。"""
    pa, pb = parse_value(a), parse_value(b)
    if pa is None or pb is None or pa.kind != pb.kind:
        return None
    if pa.si_value == 0 or pb.si_value == 0:
        return pa.si_value == pb.si_value
    return abs(pa.si_value - pb.si_value) / max(pa.si_value, pb.si_value) <= rel_tol


# 常见封装别名归一化：英制代码 <-> 公制代码、嘉立创前缀
_FOOTPRINT_ALIASES = {
    "01005": "01005", "0201": "0201", "0402": "0402", "0603": "0603",
    "0805": "0805", "1206": "1206", "1210": "1210", "1812": "1812",
    "2010": "2010", "2512": "2512",
    "1005": "0402", "1608": "0603", "2012": "0805", "3216": "1206",
    "3225": "1210", "4532": "1812", "5025": "2010", "6432": "2512",
}


def normalize_footprint(fp: str) -> str:
    """封装名归一化到可比对形态。只做确定性变换，认不出的原样大写返回。"""
    if not fp:
        return ""
    s = fp.strip().upper()
    # 去掉嘉立创常见前缀 C/R/L + 尺寸码，如 C0603 -> 0603
    m = re.match(r"^[CRL](\d{4,5})$", s)
    if m:
        s = m.group(1)
    if s in _FOOTPRINT_ALIASES:
        return _FOOTPRINT_ALIASES[s]
    # 钽电容壳号：CASE-A/B/C/D/E、A_3216 等形态保留壳号字母
    m = re.search(r"CASE[-_ ]?([A-E])(?![A-Z])", s)
    if m:
        return f"TANT-{m.group(1)}"
    return s


def footprints_equal(a: str, b: str) -> Optional[bool]:
    na, nb = normalize_footprint(a), normalize_footprint(b)
    if not na or not nb:
        return None
    return na == nb
