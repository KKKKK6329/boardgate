"""回写层：用户确认后才调用。实测（2026-12-22，4.1.128）：
- pcb_PrimitiveAttribute.modify(id,{fontSize}) / {x,y} 部分更新可用，
  保存重开持久（探针 P5）。
- pcb_PrimitiveComponent.modify 只传 otherProperty 会清空
  supplier/manufacturer/supplierId/manufacturerId——改值带全字段也保不住，必须改完 otherProperty 后单独补回 supplier 四字段（两步）。
"""
from __future__ import annotations

from .collect import invoke

FIX_FONT_JS = r"""
const fixes = __CLI__.args.fixes;  // [{id, fontSize}]
let done = 0;
for (const f of fixes) {
  await eda.pcb_PrimitiveAttribute.modify(f.id, {fontSize: f.fontSize});
  done++;
}
return {done};
"""

MOVE_TEXT_JS = r"""
const moves = __CLI__.args.moves;  // [{id, x, y}]
let done = 0;
for (const m of moves) {
  await eda.pcb_PrimitiveAttribute.modify(m.id, {x: m.x, y: m.y});
  done++;
}
return {done};
"""


def fix_font_sizes(session: str, lceda: str, fixes: list[dict]) -> dict:
    return invoke(session, FIX_FONT_JS, lceda, args={"fixes": fixes})


def move_texts(session: str, lceda: str, moves: list[dict]) -> dict:
    return invoke(session, MOVE_TEXT_JS, lceda, args={"moves": moves})


FIX_VALUE_JS = r"""
const f = __CLI__.args;  // {designator, value}
// 实测：modify 带 otherProperty 会清空 supplierId，必须随后单独补回
const comps = await eda.pcb_PrimitiveComponent.getAll();
const c = comps.find(c => c.getState_Designator() === f.designator);
if (!c) throw new Error('找不到器件 ' + f.designator);
const keep = {supplier: c.getState_Supplier(), supplierId: c.getState_SupplierId(),
  manufacturer: c.getState_Manufacturer(), manufacturerId: c.getState_ManufacturerId()};
const op = {...c.getState_OtherProperty(), Value: f.value};
await eda.pcb_PrimitiveComponent.modify(c.getState_PrimitiveId(), {otherProperty: op});
await eda.pcb_PrimitiveComponent.modify(c.getState_PrimitiveId(), keep);
const b = await eda.pcb_PrimitiveComponent.get(c.getState_PrimitiveId());
return {value: b.getState_OtherProperty().Value, supplierId: b.getState_SupplierId()};
"""


def fix_value(session: str, lceda: str, designator: str, value: str) -> dict:
    """改 Value 并保住 C 编号（两步 modify，见上）。"""
    return invoke(session, FIX_VALUE_JS, lceda,
                  args={"designator": designator, "value": value})
