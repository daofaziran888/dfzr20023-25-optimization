"""鱼苗补证待办：承接收获实测确认时缺失的有效苗批，供经办复核。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.receipts import SUPPLEMENT_STATUS_CHECKED, SUPPLEMENT_STATUS_OPEN
from app.store import store


class FrySupplementService(BaseModuleService):
    MODULE = "fry_supplement"
    ENTITY = "鱼苗补证待办"
    OPERATION_TERM = "提交复核"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "待办编号", "收获批次", "养殖区", "缺失项", "复核结论", "来源核对", "处理人", "备注",
    ]
    REQUIRED_FIELDS = ["养殖区", "缺失项"]
    STATUS_ORDER = [SUPPLEMENT_STATUS_OPEN, SUPPLEMENT_STATUS_CHECKED, "已退回"]
    ACTION_RULES = {
        "提交复核": SUPPLEMENT_STATUS_CHECKED,
        "复核完成": SUPPLEMENT_STATUS_CHECKED,
        "退回补证": "已退回",
    }
    NEGATIVE_ACTIONS = ["退回补证"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        entry["status"] = target
        entry["pending"] = target == SUPPLEMENT_STATUS_OPEN
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS
        if target == SUPPLEMENT_STATUS_CHECKED:
            entry["复核结论"] = entry.get("复核结论") or "经办已复核"
        return entry, f"{self.ENTITY}已{action}"
