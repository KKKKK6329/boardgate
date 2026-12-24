"""BoardGate 核心数据结构。

采集层（lceda-pro invoke / .eprj3 离线解析）统一输出 BoardData JSON，
检查引擎只吃这份结构，与 EDA 解耦，可用合成夹具做单元测试。
坐标单位：mil（与嘉立创EDA PCB API 一致）。角度：逆时针为正。
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Any, Optional


class Severity(str, Enum):
    MUST_FIX = "must_fix"      # 投板前必须改
    SHOULD_FIX = "should_fix"  # 建议改
    NOTE = "note"              # 提示


@dataclass
class Finding:
    rule_id: str
    severity: Severity
    title: str
    detail: str
    designators: list[str] = field(default_factory=list)
    location: Optional[dict[str, float]] = None  # {"x": mil, "y": mil}
    suggestion: str = ""
    evidence: dict[str, Any] = field(default_factory=dict)
    source: str = ""  # 规则出处（公开规范/经验），规范规则包必填

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["severity"] = self.severity.value
        return d


@dataclass
class Pad:
    number: str
    net: str = ""
    x: float = 0.0
    y: float = 0.0
    width: float = 0.0   # mil
    height: float = 0.0  # mil
    layer: int = 1       # 1=顶层 2=底层 12=多层
    shape: str = ""      # RECT/ELLIPSE/...
    hole_diameter: float = 0.0


@dataclass
class Component:
    designator: str
    name: str = ""                 # 器件名（可能为 ={Value} 模板，解析时注意）
    value: str = ""                # Value 属性原文，如 "100uF"
    footprint: str = ""            # 封装名，如 "C0603" / "CASE-D_7343"
    supplier_part: str = ""        # 立创 C 编号
    manufacturer: str = ""
    manufacturer_part: str = ""
    description: str = ""
    voltage_rated: str = ""        # Voltage Rated 属性原文，如 "6.3V"
    layer: int = 1
    x: float = 0.0
    y: float = 0.0
    rotation: float = 0.0
    add_into_bom: bool = True
    other_property: dict[str, str] = field(default_factory=dict)
    pads: list[Pad] = field(default_factory=list)
    # 本体包围盒（mil，板坐标）；来源分级见 PROBE_PLAN P4，None=未知
    body_bbox: Optional[dict[str, float]] = None
    primitive_id: str = ""


@dataclass
class SilkText:
    """丝印文字：位号/值属性图元与自由文本统一成这个结构。"""
    text: str
    kind: str = "string"           # designator / value / string
    parent_designator: str = ""    # 属性图元所属器件位号
    layer: int = 3                 # 3=顶层丝印 4=底层丝印
    x: float = 0.0                 # 锚点（AlignMode 语义待探针 P3 定版）
    y: float = 0.0
    font_size: float = 0.0         # 原始数值，单位待探针确认（推测 mil）
    line_width: float = 0.0
    rotation: float = 0.0
    mirror: bool = False
    visible: bool = True
    align_mode: str = ""
    primitive_id: str = ""
    bbox: Optional[dict[str, float]] = None  # 实测包围盒（mil），优先于估算


@dataclass
class Net:
    name: str
    differential_name: str = ""   # 已建差分对名称，空=未建对/未知
    is_positive: Optional[bool] = None
    length: float = 0.0           # mil，pcb_Net.getAllNets 实测字段


@dataclass
class Track:
    """走线段（pcb_PrimitiveLine.getAll 实测字段，单位 mil）。"""
    net: str
    layer: int = 1
    width: float = 0.0
    start_x: float = 0.0
    start_y: float = 0.0
    end_x: float = 0.0
    end_y: float = 0.0


@dataclass
class BoardData:
    project_name: str = ""
    components: list[Component] = field(default_factory=list)
    silk_texts: list[SilkText] = field(default_factory=list)
    nets: list[Net] = field(default_factory=list)
    tracks: list[Track] = field(default_factory=list)
    # 已建差分对 [{"name","positiveNet","negativeNet"}]（pcb_Drc 实测）
    differential_pairs: list[dict[str, Any]] = field(default_factory=list)
    board_outline: list[dict[str, float]] = field(default_factory=list)  # 多边形点
    stackup: Optional[dict[str, Any]] = None
    meta: dict[str, Any] = field(default_factory=dict)  # 采集来源/版本/模式

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "BoardData":
        comps = []
        for c in d.get("components", []):
            pads = [Pad(**p) for p in c.pop("pads", [])]
            comps.append(Component(pads=pads, **c))
        return cls(
            project_name=d.get("project_name", ""),
            components=comps,
            silk_texts=[SilkText(**t) for t in d.get("silk_texts", [])],
            nets=[Net(**n) for n in d.get("nets", [])],
            tracks=[Track(**t) for t in d.get("tracks", [])],
            differential_pairs=d.get("differential_pairs", []),
            board_outline=d.get("board_outline", []),
            stackup=d.get("stackup"),
            meta=d.get("meta", {}),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
