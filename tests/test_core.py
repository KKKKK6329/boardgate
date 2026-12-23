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
