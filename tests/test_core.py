import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from boardgate.core.models import BoardData
from boardgate.core.values import parse_value, values_equal, footprints_equal
from boardgate.rules.bom_l1 import LibraryPart, check_board_l1
from boardgate.rules.silkscreen import check_board_silkscreen

FIX = Path(__file__).parent / "fixtures"


def load_board():
    return BoardData.from_dict(json.loads((FIX / "board_synthetic.json").read_text("utf-8")))


def load_library():
    raw = json.loads((FIX / "library_synthetic.json").read_text("utf-8"))
    return {k: LibraryPart(supplier_part=k, **v) for k, v in raw.items()}


def test_parse_value():
    assert abs(parse_value("100uF").si_value - 100e-6) < 1e-15
    assert abs(parse_value("100µF").si_value - 100e-6) < 1e-15
    assert abs(parse_value("0.1uF").si_value - 100e-9) < 1e-18
    assert parse_value("4K7").si_value == 4700
    assert parse_value("2R2").si_value == 2.2
    assert parse_value("10kΩ").si_value == 10000
    assert parse_value("AMS1117") is None
    assert parse_value("") is None


def test_values_equal():
    assert values_equal("100nF", "0.1uF") is True
    assert values_equal("100uF", "10uF") is False
    assert values_equal("100uF", "未知") is None


def test_footprints_equal():
    assert footprints_equal("C0603", "1608") is True
    assert footprints_equal("R0603", "0603") is True
    assert footprints_equal("CASE-B_3528", "CASE-D_7343") is False
    assert footprints_equal("", "0603") is None


def test_bom_l1_catches_value_mismatch_only():
    findings = check_board_l1(load_board().components, load_library())
    # C1 改值不改编号必须检出；C2/C3/R1 正常不误报；R2 无编号不下结论
    assert [(f.rule_id, f.designators) for f in findings] == [
        ("BOM-L1-VALUE", ["C1"])]


def test_silkscreen_font_and_overlap():
    findings = check_board_silkscreen(load_board())
    rules = {(f.rule_id, tuple(f.designators)) for f in findings}
    assert ("SILK-FONT-SIZE", ("R1",)) in rules          # 60 vs 主流 40
    assert any(r == "SILK-TEXT-OVERLAP" for r, _ in rules)  # 板名与 REV A 互压
    assert not any(r == "SILK-HIDDEN" for r, _ in rules)


def test_silk_over_pad_and_bbox():
    from boardgate.core.models import Component, Pad, SilkText
    from boardgate.rules.silkscreen import check_board_silkscreen
    board = load_board()
    board.components.append(Component(
        designator="C9", x=1000, y=1000,
        pads=[Pad(number="1", x=1000, y=1000, width=40, height=40, layer=1)]))
    board.silk_texts.append(SilkText(
        text="C9", kind="designator", parent_designator="C9", layer=3,
        x=990, y=990, font_size=45, line_width=6,
        bbox={"minX": 990, "minY": 990, "maxX": 1030, "maxY": 1035}))
    rules = {(f.rule_id, tuple(f.designators))
             for f in check_board_silkscreen(board)}
    assert ("SILK-OVER-PAD", ("C9", "C9")) in rules


def test_silk_over_body():
    from boardgate.core.models import BoardData, Component, SilkText
    body = {"minX": 900, "minY": 900, "maxX": 1100, "maxY": 1000}
    board = BoardData(
        components=[
            Component(designator="U1", layer=1, x=1000, y=950, body_bbox=body),
            # 底层器件：顶层丝印压上去不算（不在同一面）
            Component(designator="U2", layer=2, x=1000, y=950, body_bbox=body),
            # 无本体包围盒：不判，不拿焊盘范围冒充
            Component(designator="U3", layer=1, x=1000, y=950),
        ],
        silk_texts=[
            # 大半落在 U1 本体上 -> 报
            SilkText(text="U1", kind="designator", parent_designator="U1",
                     layer=3, x=950, y=940, font_size=45,
                     bbox={"minX": 950, "minY": 940, "maxX": 1010, "maxY": 985}),
            # 本体旁边 -> 不报
            SilkText(text="REV", kind="string", layer=3, x=1200, y=940,
                     font_size=45,
                     bbox={"minX": 1200, "minY": 940, "maxX": 1290, "maxY": 985}),
            # 只擦边（重叠 <30%）-> 不报
            SilkText(text="TP1", kind="designator", parent_designator="TP1",
                     layer=3, x=1080, y=940, font_size=45,
                     bbox={"minX": 1080, "minY": 940, "maxX": 1170, "maxY": 985}),
        ])
    hits = [f for f in check_board_silkscreen(board)
            if f.rule_id == "SILK-OVER-BODY"]
    assert [(f.designators, f.evidence["overlap_ratio"] >= 0.3)
            for f in hits] == [(["U1", "U1"], True)]


def test_polarity_suspect_list():
    from boardgate.core.models import BoardData, Component, Pad, SilkText
    from boardgate.rules.polarity import check_board_polarity

    def pads(x, y, layer=1):
        return [Pad(number="1", net="3V3", x=x - 60, y=y, layer=layer),
                Pad(number="2", net="GND", x=x + 60, y=y, layer=layer)]

    board = BoardData(
        components=[
            # 钽电容（CASE 壳号）附近无标记 -> 报
            Component(designator="C10", layer=1, x=1000, y=1000,
                      footprint="CASE-D_7343", description="钽电容 100uF",
                      pads=pads(1000, 1000)),
            # 钽电容附近有 + -> 不报
            Component(designator="C11", layer=1, x=2000, y=1000,
                      footprint="CASE-B_3528", pads=pads(2000, 1000)),
            # 普通陶瓷电容 -> 不报
            Component(designator="C12", layer=1, x=3000, y=1000,
                      footprint="C0603", description="陶瓷电容 MLCC 100nF",
                      pads=pads(3000, 1000)),
            # 二极管无标记 -> 报
            Component(designator="D1", layer=1, x=1000, y=2000,
                      footprint="SOD-123", pads=pads(1000, 2000)),
            # 底层钽电容：+ 在顶层丝印不算（同面才算）-> 报
            Component(designator="C13", layer=2, x=2000, y=2000,
                      footprint="CASE-C_6032", pads=pads(2000, 2000, 2)),
            # 电阻 / LED 驱动 IC（描述含 LED）-> 不报
            Component(designator="R9", layer=1, x=3000, y=2000,
                      footprint="R0603", pads=pads(3000, 2000)),
            Component(designator="U9", layer=1, x=3000, y=3000,
                      footprint="SOT-23-6", description="LED 驱动芯片"),
        ],
        silk_texts=[
            SilkText(text="+", kind="string", layer=3, x=1900, y=1000,
                     font_size=45),
            SilkText(text="+", kind="string", layer=3, x=1900, y=2000,
                     font_size=45),
            # +5V 电源标不是极性标，贴着 D1 也不算数
            SilkText(text="+5V", kind="string", layer=3, x=900, y=2000,
                     font_size=45),
        ])
    hits = check_board_polarity(board)
    assert [f.designators for f in hits] == [["C10"], ["D1"], ["C13"]]
    assert all(f.rule_id == "POLARITY-NO-MARK" for f in hits)
    assert all(f.severity.value == "note" for f in hits)
    assert all("需人工确认" in f.title and "不代表极性反了" in f.detail
               for f in hits)
    c10 = hits[0]
    assert c10.evidence["kind"] == "钽电容"
    assert c10.evidence["pads"][0] == {"number": "1", "net": "3V3"}
    assert c10.evidence["nearest_mark"]["text"] == "+"
    assert c10.evidence["nearest_mark"]["distance_mil"] > 200
    assert hits[2].evidence["checked_silk_layer"] == 4

    # 底层器件 + 底层丝印标记 -> 不报
    board.silk_texts.append(SilkText(text="+", kind="string", layer=4,
                                     x=1900, y=2000, font_size=45))
    assert [f.designators for f in check_board_polarity(board)] == \
        [["C10"], ["D1"]]


# ---- 阻抗模块（设计稿六用例，2026-12-24）----
from boardgate.core.models import Net, Track
from boardgate.rules.impedance import build_impedance

_DEFAULT_STACKUP = {"totalThickness": 62.99, "unit": "mil", "layers": [
    {"layerId": 1, "kind": "copper", "thickness": 1.379},
    {"layerId": 361, "kind": "dielectric", "material": "FR4",
     "thickness": 59.45, "permittivity": 4.5},
    {"layerId": 2, "kind": "copper", "thickness": 1.378}]}


def _imp_board(net_names, pairs=None, stackup=_DEFAULT_STACKUP):
    tracks = [Track(net=n, layer=1, width=8, start_x=1000,
                    start_y=3000 - 40 * i, end_x=3000,
                    end_y=3000 - 40 * i)
              for i, n in enumerate(net_names)]
    return BoardData(nets=[Net(name=n) for n in net_names], tracks=tracks,
                     differential_pairs=pairs or [], stackup=stackup)


def test_imp_usb_uncreated_pair():
    imp = build_impedance(_imp_board(["USB_DP", "USB_DM"]))
    row = imp["rows"][0]
    assert (row["kind"], row["target_ohm"]) == ("usb", 90)
    assert row["gap_mil"] == 32.0  # 中心距40 - 线宽8
    assert [f.rule_id for f in imp["findings"]] == [
        "IMP-DIFF-NOT-CREATED", "IMP-STACKUP-DEFAULT"]
    assert "USB_DP/USB_DM：差分阻抗 90Ω" in imp["fab_notes"]
    assert "公式估算，以板厂叠层为准" in imp["fab_notes"]


def test_imp_ethernet_created_pair():
    imp = build_impedance(_imp_board(
        ["ETH_TXP", "ETH_TXN"],
        pairs=[{"name": "ETH_TX", "positiveNet": "ETH_TXP",
                "negativeNet": "ETH_TXN"}]))
    row = imp["rows"][0]
    assert (row["kind"], row["target_ohm"], row["status"]) == (
        "ethernet", 100, "已建差分对")
    assert not any(f.rule_id == "IMP-DIFF-NOT-CREATED"
                   for f in imp["findings"])


def test_imp_rf_single_ended():
    imp = build_impedance(_imp_board(["RF_ANT"]))
    assert [(r["kind"], r["target_ohm"]) for r in imp["rows"]] == [("rf", 50)]


def test_imp_ordinary_signals_not_flagged():
    # RESET_N 的 _N 是低有效、CLK_25M 是普通时钟：不套目标、不误报
    imp = build_impedance(_imp_board(["CLK_25M", "RESET_N"]))
    assert imp["rows"] == [] and imp["findings"] == []


def test_imp_missing_stackup_no_crash():
    imp = build_impedance(_imp_board(["USB_DP", "USB_DM"], stackup=None))
    assert imp["rows"][0]["estimate_ohm"] is None
    assert any(f.rule_id == "IMP-STACKUP-DEFAULT" for f in imp["findings"])
    assert "叠层：未定" in imp["fab_notes"]


def test_imp_unidentified_pair_no_target():
    imp = build_impedance(_imp_board(["SIG_A", "SIG_B"]))
    row = imp["rows"][0]
    assert row["kind"] == "unknown" and row["target_ohm"] is None
    assert any(f.rule_id == "IMP-PAIR-UNIDENTIFIED" for f in imp["findings"])
    assert "SIG_A" not in imp["fab_notes"]  # 未识别不进投板说明


# ---- BOM L2/L3 + 规范包 R1/R3（2026-12-24）----
from boardgate.core.models import Component, Pad, SilkText
from boardgate.rules.bom_l2_l3 import check_board_l2, check_board_l3
from boardgate.rules.spec_pack import check_board_spec_r1_r3

# 夹具候选取自 2026-12-24 lib_Device.search 实测返回形态
_SEARCH_100UF = [
    {"name": "CA45A-B-6.3V-100uF-K", "supplier_part": "C166700",
     "footprint": "CAP-SMD_L3.5-W2.8-R-RD", "supplier_footprint": "CASE-B_3528",
     "value": "100uF", "classification": ["电容", "钽电容"]},
    {"name": "T491D107K020AT", "supplier_part": "C122302",
     "footprint": "CAP-SMD_L7.3-W4.3-R-RD", "supplier_footprint": "CASE-D_7343",
     "value": "100uF", "classification": ["电容", "钽电容"]},
]
_SEARCH_10UF = [
    {"name": "0603X106M250NT", "supplier_part": "C479655",
     "footprint": "C0603", "supplier_footprint": "0603",
     "value": "10uF", "classification": ["电容", "贴片电容(MLCC)"]},
]


def test_l2_not_found_and_exact_match():
    comps = [
        # 100uF/0603 库里未查到（同值只有钽壳号）-> 报，给候选
        Component(designator="C1", value="100uF", footprint="C0603"),
        # 10uF/1608 与库里 0603 别名等价 -> 查到，不报
        Component(designator="C2", value="10uF", footprint="1608"),
        # 有编号走 L1，L2 不查
        Component(designator="C3", value="100uF", footprint="C0603",
                  supplier_part="C19702"),
    ]
    cache = {"100uF": _SEARCH_100UF, "10uF": _SEARCH_10UF}
    hits = check_board_l2(comps, lambda kw: cache.get(kw))
    assert [(f.rule_id, f.designators) for f in hits] == [
        ("BOM-L2-NOT-FOUND", ["C1"])]
    assert "未查到" in hits[0].title and "不代表现实中不存在" in hits[0].detail
    assert hits[0].evidence["nearest"][0]["supplier_part"] == "C166700"


def test_l2_search_unavailable_no_conclusion():
    comps = [Component(designator="C1", value="100uF", footprint="C0603")]
    assert check_board_l2(comps, lambda kw: None) == []
    def boom(kw):
        raise RuntimeError("offline")
    assert check_board_l2(comps, boom) == []


def test_l3_cap_range_mlcc_and_tantalum():
    comps = [
        Component(designator="C1", value="100uF", footprint="C0603"),   # 报
        Component(designator="C2", value="10uF", footprint="C0603"),    # 正常
        Component(designator="C3", value="100uF", footprint="CASE-A_3216",
                  description="钽电容"),                                  # A壳超47uF 报
        Component(designator="C4", value="100uF", footprint="CASE-D_7343",
                  description="钽电容"),                                  # D壳正常
    ]
    hits = check_board_l3(comps)
    assert [(f.rule_id, f.designators) for f in hits] == [
        ("BOM-L3-CAP-RANGE", ["C1"]), ("BOM-L3-CAP-RANGE", ["C3"])]
    assert all(f.severity.value == "note" for f in hits)
    assert all("需人工确认" in f.title for f in hits)


def test_l3_voltage_vs_net_and_resistor_power():
    comps = [
        Component(designator="C1", value="10uF", footprint="C0805",
                  voltage_rated="6.3V",
                  pads=[Pad(number="1", net="12V"), Pad(number="2", net="GND")]),
        Component(designator="C2", value="10uF", footprint="C0805",
                  voltage_rated="16V",
                  pads=[Pad(number="1", net="12V"), Pad(number="2", net="GND")]),
        Component(designator="R1", value="10k", footprint="R0603",
                  description="贴片电阻 1/4W"),
        Component(designator="R2", value="10k", footprint="R1206",
                  description="贴片电阻 1/4W"),
    ]
    hits = check_board_l3(comps)
    assert [(f.rule_id, f.designators) for f in hits] == [
        ("BOM-L3-VOLTAGE-NET", ["C1"]),
        ("BOM-L3-RESISTOR-POWER", ["R1"])]


def test_spec_r1_interface_label():
    board = BoardData(
        components=[
            # UART 排针旁无功能名 -> R1，建议文案 UART
            Component(designator="J1", footprint="HDR-1x4", x=1000, y=1000,
                      pads=[Pad(number="1", net="TX"), Pad(number="2", net="RX"),
                            Pad(number="3", net="GND")]),
            # USB 口旁有 USB 字样 -> 不报
            Component(designator="J2", description="USB连接器", x=3000, y=1000,
                      pads=[Pad(number="1", net="USB_DP")]),
            # 普通 IC 不查
            Component(designator="U1", footprint="SOT-223", x=1000, y=3000),
        ],
        silk_texts=[SilkText(text="USB", kind="string", layer=3,
                             x=3100, y=1100, font_size=45)])
    hits = check_board_spec_r1_r3(board)
    assert [(f.rule_id, f.designators) for f in hits] == [
        ("SPEC-R1-IFACE-LABEL", ["J1"])]
    assert hits[0].evidence["suggested_label"] == "UART"
    assert hits[0].source  # 规范包必填出处


def test_spec_r3_power_entry_label():
    board = BoardData(
        components=[
            # DC 座 12V 入口无标记 -> R1+R3
            Component(designator="J1", description="DC座", x=1000, y=1000,
                      pads=[Pad(number="1", net="12V"), Pad(number="2", net="GND")]),
            # 有 DC 12V 字样 -> 都不报
            Component(designator="J2", description="DC座", x=3000, y=1000,
                      pads=[Pad(number="1", net="12V"), Pad(number="2", net="GND")]),
        ],
        silk_texts=[SilkText(text="DC 12V", kind="string", layer=3,
                             x=3100, y=1100, font_size=45)])
    hits = check_board_spec_r1_r3(board)
    assert [(f.rule_id, f.designators) for f in hits] == [
        ("SPEC-R1-IFACE-LABEL", ["J1"]), ("SPEC-R3-POWER-LABEL", ["J1"])]
    assert hits[1].evidence["voltage"] == "12V"
    assert "DC 12V" in hits[1].suggestion
