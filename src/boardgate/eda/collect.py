"""采集层：经 lceda-pro CLI invoke 从嘉立创EDA专业版读取当前 PCB。

实测（2026-12-22，客户端 4.1.128，半离线未登录）：
- 带 C 编号器件放上 PCB 后，getState_SupplierId() 即立创编号，
  OtherProperty 带 Value / Voltage Rated / Footprint / Supplier Footprint，
  Name 为模板串 ={Value} / ={Manufacturer Part}。
- 属性图元 getAll() 返回全板属性；位号 Key="Designator"，FontSize 单位 mil，
  alignMode=3 为左下锚点；getPrimitivesBBox 给精确文字包围盒。
- 焊盘 getState_Pad() 形如 ["RECT", 宽mil, 高mil, 圆角]。
- 注意：pcb_PrimitiveComponent.modify 只传 otherProperty 会清空
  supplier/manufacturer 字段，回写须两步补回（见 writeback.py）。
"""
from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

COLLECT_JS = r"""
const comps = await eda.pcb_PrimitiveComponent.getAll();
const attrs = await eda.pcb_PrimitiveAttribute.getAll();
const strings = await eda.pcb_PrimitiveString.getAll();
const pads = await eda.pcb_PrimitivePad.getAll();
const compDes = {}; comps.forEach(c => compDes[c.getState_PrimitiveId()] = c.getState_Designator());
async function bbox(id){ try { return await eda.pcb_Primitive.getPrimitivesBBox([id]); } catch(e){ return null; } }
const out = {components: [], silk_texts: [], pads: []};
for (const c of comps) {
  const op = c.getState_OtherProperty() || {};
  out.components.push({
    designator: c.getState_Designator(), name: c.getState_Name() || '',
    value: op['Value'] || '', footprint: op['Footprint'] || (c.getState_Footprint()||{}).name || '',
    supplier_part: c.getState_SupplierId() || '',
    manufacturer: c.getState_Manufacturer() || '',
    manufacturer_part: c.getState_ManufacturerId() || '',
    description: op['Description'] || '', voltage_rated: op['Voltage Rated'] || '',
    layer: c.getState_Layer(), x: c.getState_X(), y: c.getState_Y(),
    rotation: c.getState_Rotation(), add_into_bom: c.getState_AddIntoBom(),
    other_property: op, primitive_id: c.getState_PrimitiveId(),
    pad_ids: (c.getState_Pads() || []).map(p => c.getState_PrimitiveId() + p.primitiveId),  // 焊盘全ID=器件ID+后缀（实测）
  });
}
for (const a of attrs) {
  const key = a.getState_Key();
  if (key !== 'Designator' && key !== 'Value') continue;
  out.silk_texts.push({
    text: a.getState_Value(), kind: key.toLowerCase(),
    parent_designator: compDes[a.getState_ParentPrimitiveId()] || '',
    layer: a.getState_Layer(), x: a.getState_X(), y: a.getState_Y(),
    font_size: a.getState_FontSize(), line_width: a.getState_LineWidth(),
    rotation: a.getState_Rotation(), mirror: a.getState_Mirror(),
    visible: a.getState_ValueVisible(), align_mode: String(a.getState_AlignMode()),
    primitive_id: a.getState_PrimitiveId(),
    bbox: a.getState_ValueVisible() ? await bbox(a.getState_PrimitiveId()) : null,
  });
}
for (const s of strings) {
  out.silk_texts.push({
    text: s.getState_Text(), kind: 'string', parent_designator: '',
    layer: s.getState_Layer(), x: s.getState_X(), y: s.getState_Y(),
    font_size: s.getState_FontSize(), line_width: s.getState_LineWidth(),
    rotation: s.getState_Rotation(), mirror: s.getState_Mirror(),
    visible: true, align_mode: String(s.getState_AlignMode()),
    primitive_id: s.getState_PrimitiveId(), bbox: await bbox(s.getState_PrimitiveId()),
  });
}
for (const p of pads) {
  const shape = p.getState_Pad() || [];
  out.pads.push({id: p.getState_PrimitiveId(), number: p.getState_PadNumber(),
    net: p.getState_Net() || '', x: p.getState_X(), y: p.getState_Y(),
    width: shape[1] || 0, height: shape[2] || 0, layer: p.getState_Layer(),
    shape: shape[0] || '', rotation: p.getState_Rotation()});
}
try { out.stackup = await eda.pcb_Layer.getStackup(); } catch(e) { out.stackup = null; }
// 网络/差分对/走线（2026-12-24 探针实测，见 PROBE_RESULTS P15）
try { out.nets_raw = await eda.pcb_Net.getAllNets(); } catch(e) { out.nets_raw = []; }
try { out.differential_pairs = await eda.pcb_Drc.getAllDifferentialPairs(); }
catch(e) { out.differential_pairs = []; }
out.tracks = [];
try {
  const lines = await eda.pcb_PrimitiveLine.getAll();
  for (const l of lines) out.tracks.push({net: l.getState_Net() || '',
    layer: l.getState_Layer(), width: l.getState_LineWidth(),
    start_x: l.getState_StartX(), start_y: l.getState_StartY(),
    end_x: l.getState_EndX(), end_y: l.getState_EndY()});
} catch(e) { /* 无走线通道时保持空，阻抗模块降级 */ }
return out;
"""

LIBRARY_JS = r"""
const ids = __CLI__.args.ids;
const out = {};
for (const id of ids) {
  try {
    const d = await eda.lib_Device.getByLcscIds(id);
    if (!d) { out[id] = null; continue; }
    const op = d.otherProperty || {};
    out[id] = {value: op['Value'] || '', footprint: d.footprintName || op['Footprint'] || '',
      manufacturer_part: op['Manufacturer Part'] || d.name || '',
      description: d.description || '', voltage_rated: op['Voltage Rated'] || ''};
  } catch(e) { out[id] = null; }
}
return out;
"""


def invoke(session: str, js: str, lceda: str, args: dict | None = None,
           timeout_s: int = 180) -> dict:
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
        f.write(js)
        path = f.name
    cmd = [lceda, "invoke", "--session", session, "--code-file", path,
           "--timeout", str(timeout_s * 1000)]
    if args is not None:
        cmd += ["--args", json.dumps(args)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s + 30)
    Path(path).unlink(missing_ok=True)
    data = json.loads(r.stdout)
    if not data.get("ok"):
        raise RuntimeError(f"invoke 失败: {data.get('error')}")
    return data["value"]


def collect_board(session: str, lceda: str, project_name: str = "") -> dict:
    """返回 BoardData 兼容 dict（焊盘按 pad_ids 归到器件）。"""
    raw = invoke(session, COLLECT_JS, lceda)
    pads_by_id = {p.pop("id"): p for p in raw.pop("pads", [])}
    for comp in raw["components"]:
        comp["pads"] = [pads_by_id[i] for i in comp.pop("pad_ids", [])
                        if i in pads_by_id]
        for p in comp["pads"]:
            p.pop("rotation", None)
            p["hole_diameter"] = 0.0
    raw["project_name"] = project_name
    diff_of = {}
    for dp in raw.get("differential_pairs", []):
        diff_of[dp.get("positiveNet", "")] = (dp.get("name", ""), True)
        diff_of[dp.get("negativeNet", "")] = (dp.get("name", ""), False)
    raw["nets"] = [{
        "name": n.get("net", ""),
        "differential_name": diff_of.get(n.get("net", ""), ("", None))[0],
        "is_positive": diff_of.get(n.get("net", ""), ("", None))[1],
        "length": n.get("length", 0.0),
    } for n in raw.pop("nets_raw", []) if n.get("net")]
    raw.setdefault("tracks", [])
    raw.setdefault("differential_pairs", [])
    raw["board_outline"] = []
    raw["meta"] = {"source": "lceda-pro invoke", "client": "4.1.128"}
    return raw


def collect_library(session: str, lceda: str, supplier_ids: list[str]) -> dict:
    ids = sorted({i for i in supplier_ids if i})
    if not ids:
        return {}
    raw = invoke(session, LIBRARY_JS, lceda, args={"ids": ids})
    return {k: v for k, v in raw.items() if v}


SEARCH_JS = r"""
const out = {};
for (const kw of __CLI__.args.keywords) {
  try {
    const r = await eda.lib_Device.search(kw, undefined, undefined, undefined,
                                          __CLI__.args.limit, 1);
    out[kw] = (r || []).map(d => { const op = d.otherProperty || {};
      return {name: d.name || '', supplier_part: d.supplierId || '',
        footprint: d.footprintName || '',
        supplier_footprint: op['Supplier Footprint'] || '',
        value: op['Value'] || '', voltage_rated: op['Voltage Rated'] || '',
        description: d.description || '',
        classification: d.classification || []}; });
  } catch(e) { out[kw] = null; }
}
return out;
"""


def collect_search(session: str, lceda: str, keywords: list[str],
                   limit: int = 50) -> dict:
    """L2 查库：逐词 lib_Device.search（2026-12-24 实测，免登录可用；
    冷启动库未初始化会报错，该词返回 None 表示查不了、不下结论）。
    返回 {keyword: [候选 dict] | None}。"""
    kws = sorted({k for k in keywords if k})
    if not kws:
        return {}
    return invoke(session, SEARCH_JS, lceda,
                  args={"keywords": kws, "limit": limit})
