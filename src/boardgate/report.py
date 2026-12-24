"""风险分级报告生成（Markdown）。"""
from __future__ import annotations

from collections import Counter

from .core.models import BoardData, Finding, Severity

_LABEL = {Severity.MUST_FIX: "🔴 必须改", Severity.SHOULD_FIX: "🟡 建议改",
          Severity.NOTE: "🔵 提示"}


def render_markdown(board: BoardData, findings: list[Finding],
                    impedance: dict | None = None) -> str:
    counts = Counter(f.severity for f in findings)
    lines = [f"# 投板守门员报告 · {board.project_name or '未命名工程'}", "",
             f"器件 {len(board.components)} 个，丝印文字 {len(board.silk_texts)} 处，"
             f"网络 {len(board.nets)} 个。",
             f"结论：必须改 {counts[Severity.MUST_FIX]} 项，"
             f"建议改 {counts[Severity.SHOULD_FIX]} 项，提示 {counts[Severity.NOTE]} 项。",
             ""]
    if not findings:
        lines.append("✅ 本次检查未发现问题（检查范围见 README 验收表）。")
    for sev in (Severity.MUST_FIX, Severity.SHOULD_FIX, Severity.NOTE):
        group = [f for f in findings if f.severity == sev]
        if not group:
            continue
        lines += [f"## {_LABEL[sev]}（{len(group)}）", ""]
        for f in group:
            lines.append(f"### [{f.rule_id}] {f.title}")
            lines.append(f.detail)
            if f.suggestion:
                lines.append(f"- 建议：{f.suggestion}")
            if f.source:
                lines.append(f"- 出处：{f.source}")
            lines.append("")
    if impedance is not None:
        lines += _impedance_section(impedance)
    return "\n".join(lines)


def _impedance_section(imp: dict) -> list[str]:
    """阻抗表 + 投板工艺说明（目标表口径与估算标注见 rules/impedance）。"""
    lines = ["## 阻抗表", "",
             f"叠层：{imp['stackup']['summary']}", ""]
    if not imp["rows"]:
        lines += ["未识别到阻抗控制网络（USB/以太网差分、射频单端）。", ""]
    else:
        lines += ["| 网络 | 类型 | 目标 | 状态 | 线宽(mil) | 间距边到边(mil) | 层 | 公式估算 |",
                  "|---|---|---|---|---|---|---|---|"]
        for r in imp["rows"]:
            lines.append(
                f"| {'/'.join(r['nets'])} | {r['kind_label']} | "
                f"{str(r['target_ohm']) + 'Ω' if r['target_ohm'] else '—'} | "
                f"{r['status']} | "
                f"{'/'.join(f'{w:g}' for w in r['widths_mil']) or '—'} | "
                f"{r['gap_mil'] if r['gap_mil'] is not None else '—'} | "
                f"{','.join(map(str, r['layers'])) or '—'} | "
                f"{str(r['estimate_ohm']) + 'Ω' if r['estimate_ohm'] else '—'} |")
        lines += ["", "公式估算为微带线近似式量级参考，公式估算，以板厂叠层为准；"
                      "不作阻抗合格判定。", ""]
    lines += ["## 投板工艺说明（可直接贴给板厂）", "", "```",
              imp["fab_notes"], "```", ""]
    return lines
