"""The cleaning report: every change the loader made, so nothing happens silently."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Literal

ActionKind = Literal["drop_empty", "drop_subtotal", "drop_duplicate", "flag_duplicate", "ffill", "coerce",
                     "variant_merge"]


def _num(x: float) -> str:
    return f"{x:,.2f}".rstrip("0").rstrip(".")


@dataclass
class CleaningAction:
    kind: ActionKind
    column: str | None
    rows: list[int]  # 0-based row indexes in the source sheet
    detail: str


@dataclass
class CleaningReport:
    table: str
    actions: list[CleaningAction] = field(default_factory=list)
    invariants: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"table": self.table, "actions": [asdict(a) for a in self.actions], "invariants": self.invariants}

    def to_text(self) -> str:
        lines = [f"Table {self.table}:"]
        if not self.actions:
            lines.append("  no changes")
        for a in self.actions:
            rows = ", ".join(str(r + 1) for r in a.rows[:10]) + (" ..." if len(a.rows) > 10 else "")
            col = f" [{a.column}]" if a.column else ""
            where = f" rows {rows}" if a.rows else ""
            lines.append(f"  {a.kind}{col}{where}: {a.detail}")
        for inv in self.invariants:
            mark = "ok" if inv["ok"] else "MISMATCH"
            lines.append(
                f"  check subtotal row {inv['row'] + 1} [{inv['column']}]: "
                f"sheet says {_num(inv['expected'])}, detail rows sum to {_num(inv['got'])} -> {mark}"
            )
        return "\n".join(lines)
