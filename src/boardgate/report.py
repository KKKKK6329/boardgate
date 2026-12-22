"""风险分级报告生成（Markdown）。"""
from __future__ import annotations

from collections import Counter

from .core.models import BoardData, Finding, Severity

_LABEL = {Severity.MUST_FIX: "🔴 必须改", Severity.SHOULD_FIX: "🟡 建议改",
          Severity.NOTE: "🔵 提示"}


def render_markdown(board: BoardData, findings: list[Finding]) -> str:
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
    return "\n".join(lines)
