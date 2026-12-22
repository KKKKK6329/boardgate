"""模块④ L1：物料自相矛盾检查（离线逻辑部分）。

典型指纹：复制器件只改 Value，Supplier Part（立创 C 编号）/型号还是旧的。
本模块不直接查库——库真身由调用方经 LIB_Device.getByLcscIds 取得后传入
（eda 层负责），这里只做确定性比对，方便单元测试与断网降级。

判定口径（宁可漏报不可误报，L1 是招牌）：
- 值与库真身值明确不等 -> MUST_FIX
- 封装与库真身封装明确不等 -> MUST_FIX
- 耐压：器件 Voltage Rated 与库真身明确不等 -> SHOULD_FIX
- 任一字段缺失/解析不了 -> 不下结论（返回 None 语义，不产生 Finding）
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from ..core.models import Component, Finding, Severity
from ..core.values import values_equal, footprints_equal


@dataclass
class LibraryPart:
    """器件库真身（LIB_Device 返回字段映射，字段名以探针 P7 定版为准）。"""
    supplier_part: str          # C 编号
    value: str = ""
    footprint: str = ""
    manufacturer_part: str = ""
    description: str = ""
    voltage_rated: str = ""


def check_component_l1(comp: Component,
                       lib: Optional[LibraryPart]) -> list[Finding]:
    findings: list[Finding] = []
    if not comp.supplier_part or lib is None:
        return findings  # 无编号走 L2；库查不到不下结论

    eq = values_equal(comp.value, lib.value)
    if eq is False:
        findings.append(Finding(
            rule_id="BOM-L1-VALUE",
            severity=Severity.MUST_FIX,
            title=f"{comp.designator} 的值与立创编号对不上",
            detail=(f"原理图标注 Value={comp.value}，但编号 {comp.supplier_part} "
                    f"在器件库里是 {lib.value}（{lib.manufacturer_part or lib.description}）。"
                    "常见原因：复制器件只改了值、编号没跟上，SMT 匹配会按编号上料。"),
            designators=[comp.designator],
            location={"x": comp.x, "y": comp.y},
            suggestion="确认要哪颗料：改回 Value，或换成与新值匹配的编号+封装。",
            evidence={"value": comp.value, "lib_value": lib.value,
                      "supplier_part": comp.supplier_part},
        ))

    feq = footprints_equal(comp.footprint, lib.footprint)
    if feq is False:
        findings.append(Finding(
            rule_id="BOM-L1-FOOTPRINT",
            severity=Severity.MUST_FIX,
            title=f"{comp.designator} 的封装与立创编号对不上",
            detail=(f"板上封装 {comp.footprint}，编号 {comp.supplier_part} "
                    f"的库封装是 {lib.footprint}。贴片会贴不上或贴错。"),
            designators=[comp.designator],
            location={"x": comp.x, "y": comp.y},
            suggestion="换封装或换编号，二者必须指向同一颗真实器件。",
            evidence={"footprint": comp.footprint, "lib_footprint": lib.footprint,
                      "supplier_part": comp.supplier_part},
        ))

    veq = values_equal(comp.voltage_rated, lib.voltage_rated)
    if veq is False:
        findings.append(Finding(
            rule_id="BOM-L1-VOLTAGE",
            severity=Severity.SHOULD_FIX,
            title=f"{comp.designator} 的耐压标注与库真身不一致",
            detail=(f"标注 Voltage Rated={comp.voltage_rated}，库里是 "
                    f"{lib.voltage_rated}。以库真身为准复核降额。"),
            designators=[comp.designator],
            location={"x": comp.x, "y": comp.y},
            evidence={"voltage_rated": comp.voltage_rated,
                      "lib_voltage_rated": lib.voltage_rated},
        ))
    return findings


def check_board_l1(components: list[Component],
                   library: dict[str, LibraryPart]) -> list[Finding]:
    """library: C 编号 -> 库真身（eda 层批量查询结果）。"""
    out: list[Finding] = []
    for comp in components:
        if not comp.add_into_bom:
            continue
        out.extend(check_component_l1(comp, library.get(comp.supplier_part)))
    return out
