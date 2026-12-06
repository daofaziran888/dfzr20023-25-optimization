"""收获批次领域服务：预测规格与人工实测共用一份取数规则，实测确认后冻结事实。"""
from __future__ import annotations

from typing import Any

import re

from app.services.base import BaseModuleService
from app.services.receipts import (
    build_receipt,
    ensure_legacy_receipt,
    persist_supplement,
    plan_supplement,
    public_spec_text,
    supplement_missing_reason,
)
from app.services.specification import (
    format_spec,
    lookup_specification,
    parse_spec,
    resolve_measurement,
    resolve_source,
    source_label,
)
from app.store import store


class HarvestService(BaseModuleService):
    MODULE = "harvest"
    ENTITY = "收获批次"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "收获日期", "养殖区", "出塘规格", "总重量", "收购商", "质量等级", "操作员",
        "实测重量kg", "实测尾数", "规格来源",
    ]
    REQUIRED_FIELDS = ["收获日期", "养殖区"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {
        "提交确认": "待确认",
        "提交收获批次": "已确认",
        "确认实测": "已确认",
        "撤回记录": "已撤回",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]
    CONFIRM_ACTIONS = {"提交收获批次", "确认实测"}

    # ------------------------------------------------------------------
    # 预测：保持旧接口形态，同时复用统一取数规则
    # ------------------------------------------------------------------
    def predict_specification(self, aquafarm_zone: str) -> dict[str, Any] | None:
        """基于同一出塘区的有效苗批预估出塘规格；没有有效苗批时返回 None。"""
        context = lookup_specification(aquafarm_zone)
        if context.state != "loaded":
            return None
        prediction = dict(context.prediction or {})
        # 历史接口字段名保持兼容
        prediction.setdefault("estimated_spec", prediction.get("spec"))
        return prediction

    def specification_context(self, zone_key: str) -> dict[str, Any]:
        """页面用：明确区分暂无苗批与接口查询失败。"""
        return lookup_specification(zone_key).as_dict()

    def receipt_for(self, entry_id: int) -> dict[str, Any] | None:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None
        return ensure_legacy_receipt(entry)

    # ------------------------------------------------------------------
    # 登记
    # ------------------------------------------------------------------
    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        planned = None
        with store.edit(self.MODULE):
            entry, errors, planned = self._create_entry(values)
        if entry is not None and planned:
            persist_supplement(planned)
        return entry, errors

    def _create_entry(
        self, values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, list[str], dict[str, Any] | None]:
        errors: list[str] = []
        zone_key = str(values.get("养殖区", "") or "").strip()
        context = lookup_specification(zone_key)
        measurement = resolve_measurement(values)
        explicit_source = resolve_source(values.get("规格来源"))

        entry: dict[str, Any] | None = None
        if measurement["started"]:
            errors.extend(measurement["errors"])
        spec_input = str(values.get("出塘规格", "") or "").strip()
        if (
            not measurement["started"]
            and spec_input
            and parse_spec(spec_input) is None
            and re.search(r"\d", spec_input)
        ):
            # 明显想写规格却解析不出数值时才拒绝；留空/“待实测”可先登记。
            errors.append("出塘规格需包含数值，例如 480g/尾；或留空待实测")

        if errors:
            return None, errors, None

        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False

        if measurement["complete"]:
            spec = format_spec(measurement["spec_grams"])
            source = "manual"
            entry["出塘规格"] = spec
            entry["实测重量kg"] = measurement["weight_kg"]
            entry["实测尾数"] = measurement["count"]
            entry["实测重量"] = measurement["weight_raw"]
            entry["实测规格"] = spec
            if not str(values.get("总重量", "") or "").strip():
                entry["总重量"] = f"{measurement['weight_kg']:g}kg"
            receipt = build_receipt(
                entry,
                source=source,
                spec=spec,
                weight_kg=measurement["weight_kg"],
                count=measurement["count"],
                zone_state=context.state,
                batch=context.batches[-1] if context.batches else None,
                issued=False,
            )
            entry["人工规格回执"] = receipt
            entry["规格来源"] = source_label(source)
            entry["来源核对"] = receipt["source_check"]
            entry["确认结论"] = "待确认实测，暂未结案"
            planned = None
        else:
            if context.state == "loaded":
                predicted = str((context.prediction or {}).get("spec", ""))
                if not spec_input:
                    entry["出塘规格"] = predicted
                    source = explicit_source or "prediction"
                elif explicit_source:
                    source = explicit_source
                elif parse_spec(spec_input) == parse_spec(predicted):
                    source = "prediction"
                else:
                    source = "unverified"
            else:
                source = explicit_source or "unverified"
                if context.state == "query_failed":
                    # 查询失败时用户手填规格也不能冒充预测或实测。
                    entry["预测状态"] = "query_failed"
            receipt = build_receipt(
                entry,
                source=source,
                spec=str(entry.get("出塘规格") or ""),
                weight_kg=None,
                count=None,
                zone_state=context.state,
                batch=context.batches[-1] if context.batches else None,
                issued=False,
            )
            entry["人工规格回执"] = receipt
            entry["规格来源"] = source_label(source)
            entry["来源核对"] = receipt["source_check"]
            entry["确认结论"] = "待确认，来源尚未核对"
            planned = None

        if context.prediction and context.state == "loaded":
            entry["_prediction"] = context.prediction
        entry["预测状态"] = context.state
        # 草稿允许先留空出塘规格，但确认时必须有可用规格或完整实测。
        entry["待实测"] = not bool(parse_spec(entry.get("出塘规格")))
        rows.append(entry)
        return entry, [], planned

    # ------------------------------------------------------------------
    # 动作
    # ------------------------------------------------------------------
    def run_action(
        self, entry_id: int, action: str, values: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        planned = None
        with store.edit(self.MODULE):
            entry, message, planned = self._execute_action(entry_id, action, values or {})
        if entry is not None and planned:
            persist_supplement(planned)
        return entry, message

    def _execute_action(
        self, entry_id: int, action: str, values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str, dict[str, Any] | None]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档", None
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围", None

        if action == "撤回记录":
            entry["status"] = "已撤回"
            entry["pending"] = True
            entry["abnormal"] = True
            return entry, f"{self.ENTITY}已撤回", None

        if action in self.CONFIRM_ACTIONS:
            return self._confirm(entry, action, values)

        entry["status"] = target
        entry["pending"] = target not in ("已确认", self.STATUS_ORDER[-1])
        entry["abnormal"] = False
        return entry, f"{self.ENTITY}已{action}", None

    def _confirm(
        self, entry: dict[str, Any], action: str, values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str, dict[str, Any] | None]:
        if str(entry.get("status")) == "已确认":
            return self._guard_confirmed(entry, values)

        measurement = resolve_measurement(values) if values else None
        if measurement and measurement["started"]:
            if not measurement["complete"]:
                return None, "；".join(measurement["errors"]), None
            spec = format_spec(measurement["spec_grams"])
            entry["出塘规格"] = spec
            entry["实测重量kg"] = measurement["weight_kg"]
            entry["实测尾数"] = measurement["count"]
            entry["实测重量"] = measurement["weight_raw"]
            entry["实测规格"] = spec
            entry["规格来源"] = source_label("manual")
        elif not entry.get("实测重量kg") or not entry.get("实测尾数"):
            # 没有实测时只能按既有规格确认（预测或历史），不能伪造成实测。
            spec = str(entry.get("出塘规格") or "")
            if not parse_spec(spec):
                return None, "缺少有效出塘规格，无法确认", None

        context = lookup_specification(str(entry.get("养殖区") or ""))
        is_manual = (
            resolve_source(entry.get("规格来源")) == "manual"
            and entry.get("实测重量kg")
            and entry.get("实测尾数")
        )
        source = "manual" if is_manual else resolve_source(entry.get("规格来源")) or "unverified"
        spec = str(entry.get("出塘规格") or "")
        receipt = build_receipt(
            entry,
            source=source,
            spec=spec,
            weight_kg=entry.get("实测重量kg") if is_manual else None,
            count=entry.get("实测尾数") if is_manual else None,
            zone_state=context.state,
            batch=context.batches[-1] if context.batches else None,
            issued=True,
        )
        if entry.get("人工规格回执"):
            receipt["receipt_no"] = entry["人工规格回执"].get("receipt_no", receipt["receipt_no"])
        entry["人工规格回执"] = receipt
        entry["规格来源"] = source_label(source)
        entry["来源核对"] = receipt["source_check"]
        entry["确认结论"] = receipt["source_check"]["conclusion"]
        entry["预测状态"] = context.state
        entry["已确认时间"] = receipt["issued_at"]
        # 冻结实测事实，后续补录苗批只能补核对，不改这些数字。
        entry["已确认规格"] = spec
        if is_manual:
            entry["已确认重量kg"] = entry.get("实测重量kg")
            entry["已确认尾数"] = entry.get("实测尾数")
        entry["status"] = "已确认"
        entry["pending"] = False
        entry["abnormal"] = False

        planned = None
        if context.state != "loaded" and (is_manual or source == "prediction"):
            planned = plan_supplement(
                entry, receipt, missing=supplement_missing_reason(receipt)
            )
        message = f"{self.ENTITY}已确认：{receipt['source_check']['conclusion']}"
        return entry, message, planned

    def _guard_confirmed(
        self, entry: dict[str, Any], values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str, dict[str, Any] | None]:
        """已确认的实测事实不可被新提交或补录覆盖。"""
        measurement = resolve_measurement(values) if values else None
        if measurement and measurement["started"]:
            if not measurement["complete"]:
                return None, "；".join(measurement["errors"]), None
            if (
                measurement["weight_kg"] != entry.get("已确认重量kg")
                or measurement["count"] != entry.get("已确认尾数")
            ):
                return (
                    None,
                    "该批次已确认，实测重量和尾数已冻结，不能推翻已确认事实",
                    None,
                )
        conclusion = (entry.get("人工规格回执") or {}).get(
            "verification_conclusion", entry.get("确认结论", "已确认")
        )
        return entry, f"{self.ENTITY}已确认：{conclusion}", None

    # ------------------------------------------------------------------
    # 读取展示
    # ------------------------------------------------------------------
    def _public_entry(self, entry: dict[str, Any]) -> dict[str, Any]:
        readable = dict(entry)
        readable.setdefault("规格来源", source_label(resolve_source(entry.get("规格来源"))))
        receipt = ensure_legacy_receipt(entry)
        if receipt:
            readable["人工规格回执"] = receipt
            readable["规格来源"] = receipt.get("source_label")
            readable["确认结论"] = receipt.get("verification_conclusion")
            readable["来源核对"] = receipt.get("source_check")
        return readable

    def list_entries(self, **kwargs):  # type: ignore[override]
        items, total = super().list_entries(**kwargs)
        return [self._public_entry(item) for item in items], total

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        entry = super().get_entry(entry_id)
        return self._public_entry(entry) if entry else None

    def public_spec(self, spec: str) -> str:
        return public_spec_text(spec)
