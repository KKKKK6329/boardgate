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
