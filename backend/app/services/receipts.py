"""人工规格回执与鱼苗补证待办的协调逻辑。

回执只记录「出塘规格来自哪里、实测重量/尾数是多少、来源核对到哪一步」，
一旦收获批次已确认，实测数字就被冻结；后续补报的苗批只能补齐来源核对，
不得改写已确认的实测事实。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.specification import (
    format_spec,
    lookup_specification,
    parse_spec,
    resolve_source,
    source_label,
)
from app.store import store

SUPPLEMENT_MODULE = "fry_supplement"
SUPPLEMENT_ENTITY = "鱼苗补证待办"
SUPPLEMENT_STATUS_OPEN = "待复核"
SUPPLEMENT_STATUS_CHECKED = "已核对"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _zone_state_check(state: str, batch: dict[str, Any] | None) -> dict[str, Any]:
    """把取数状态翻译成经办能看懂的回执核对结论。"""
    if state == "loaded":
        return {
            "state": "matched",
            "can_close": True,
            "batch": (batch or {}).get("检疫编号"),
            "batch_status": (batch or {}).get("status"),
            "message": "已匹配同一出塘区的有效苗批，实测可直接结案",
            "conclusion": "实测可直接结案",
        }
    if state == "no_valid_batch":
        return {
            "state": "pending_batch",
            "can_close": False,
            "batch": None,
            "message": "暂无有效苗批，已同步鱼苗补证待办，仍待苗批核对",
            "conclusion": "实测已确认，仍待苗批补证核对",
        }
    if state == "query_failed":
        return {
            "state": "query_failed",
            "can_close": False,
            "batch": None,
            "message": "接口查询失败，预测数据未加载；实测按人工录入为准，来源待复核",
            "conclusion": "苗批查询失败，来源待复核",
        }
    if state == "zone_not_found":
        return {
            "state": "zone_not_found",
            "can_close": False,
            "batch": None,
            "message": "未找到对应养殖区，苗批来源无法核对",
            "conclusion": "养殖区未登记，来源待复核",
        }
    return {
        "state": "unverified",
        "can_close": False,
        "batch": None,
        "message": "规格来源未核实",
        "conclusion": "来源待复核",
    }


def build_receipt(
    entry: dict[str, Any],
    *,
    source: str,
    spec: str,
    weight_kg: float | None,
    count: int | None,
    zone_state: str,
    batch: dict[str, Any] | None = None,
    issued: bool = True,
) -> dict[str, Any]:
    """生成可长期留存的人工规格回执。"""
    source_code = resolve_source(source) or "unverified"
    source_check = _zone_state_check(zone_state, batch)
    grams = parse_spec(spec)
    return {
        "receipt_no": f"RCPT-{int(entry.get('id', 0)):04d}",
        "harvest_id": entry.get("id"),
        "zone": entry.get("养殖区"),
        "harvest_date": entry.get("收获日期"),
        "source": source_code,
        "source_label": source_label(source_code),
        "spec": spec,
        "grams_per_fish": grams,
        "weight_kg": weight_kg,
        "count": count,
        "status": "已出具" if issued else "待确认",
        "issued_at": _now(),
        "source_check": source_check,
        "verification_conclusion": source_check["conclusion"],
        "frozen": bool(issued or entry.get("已确认时间")),
        "history_readable": True,
        "source_check_rule": "shared_harvest_spec_v2",
    }


def ensure_legacy_receipt(entry: dict[str, Any]) -> dict[str, Any] | None:
    """历史记录没有回执时，按既有出塘规格补一份可读回执。

    来源优先取记录上的``规格来源``；没有标注则归为「历史规格」，
    与人工实测、预测明确区分，绝不把历史值说成实测。
    """
    if entry.get("人工规格回执"):
        return entry["人工规格回执"]
    spec = entry.get("出塘规格")
    if not spec:
        return None
    recorded = resolve_source(entry.get("规格来源")) or "historical"
    zone = str(entry.get("养殖区") or "")
    context = lookup_specification(zone) if zone else None
    state = context.state if context else "zone_not_found"
    batch = (
        context.batches[-1]
        if context and context.batches
        else None
    )
    receipt = build_receipt(
        entry,
        source=recorded,
        spec=str(spec),
        weight_kg=entry.get("实测重量kg"),
        count=entry.get("实测尾数"),
        zone_state=state,
        batch=batch,
    )
    receipt["receipt_no"] = f"LEGACY-{int(entry.get('id', 0)):04d}"
    receipt["legacy"] = True
    receipt["source_check"]["can_close"] = False
    receipt["source_check"]["message"] = "历史回执，仅按原出塘规格归档，来源需另行核对"
    receipt["verification_conclusion"] = "历史回执，来源需另行核对"
    return receipt


def _next_supplement(rows: list[dict[str, Any]]) -> dict[str, Any]:
    next_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
    return {
        "id": next_id,
        "待办编号": f"FRY-TODO-{next_id:04d}",
    }


def plan_supplement(
    entry: dict[str, Any],
    receipt: dict[str, Any],
    *,
    missing: str,
) -> dict[str, Any]:
    """构造待写入的补证待办（在收获事务内只做组装，提交后再落库）。"""
    rows = store.rows(SUPPLEMENT_MODULE)
    numeric_id = _next_supplement(rows)["id"]
    number = f"FRY-TODO-{numeric_id:04d}"
    existing = next(
        (
            row for row in rows
            if row.get("harvest_id") == entry.get("id")
            and row.get("status") == SUPPLEMENT_STATUS_OPEN
        ),
        None,
    )
    if existing:
        return {
            "_existing_id": existing.get("id"),
            "待办编号": existing.get("待办编号"),
            "收获批次": existing.get("收获批次"),
            "养殖区": entry.get("养殖区"),
            "缺失项": missing,
            "复核结论": receipt["source_check"]["conclusion"],
            "来源核对": receipt["source_check"]["state"],
            "处理人": existing.get("处理人", ""),
            "备注": receipt["source_check"]["message"],
            "harvest_id": entry.get("id"),
            "receipt_no": receipt["receipt_no"],
        }
    return {
        "id": numeric_id,
        "status": SUPPLEMENT_STATUS_OPEN,
        "pending": True,
        "abnormal": False,
        "待办编号": number,
        "收获批次": f"HS-{int(entry.get('id', 0)):04d}",
        "养殖区": entry.get("养殖区"),
        "缺失项": missing,
        "复核结论": receipt["source_check"]["conclusion"],
        "来源核对": receipt["source_check"]["state"],
        "处理人": "",
        "备注": receipt["source_check"]["message"],
        "harvest_id": entry.get("id"),
        "receipt_no": receipt["receipt_no"],
    }


def persist_supplement(planned: dict[str, Any]) -> dict[str, Any]:
    """落库补证待办；已有待办则更新结论，不重复建单。"""
    existing_id = planned.pop("_existing_id", None)
    with store.edit(SUPPLEMENT_MODULE):
        rows = store.rows(SUPPLEMENT_MODULE)
        if existing_id is not None:
            row = next((r for r in rows if r.get("id") == existing_id), None)
            if row is not None:
                row.update({key: value for key, value in planned.items() if key != "id"})
                return row
        column_values = {
            "待办编号": planned["待办编号"],
            "收获批次": planned["收获批次"],
            "养殖区": planned["养殖区"],
            "缺失项": planned["缺失项"],
            "复核结论": planned["复核结论"],
            "来源核对": planned["来源核对"],
            "处理人": planned.get("处理人", ""),
            "备注": planned["备注"],
        }
        row = {
            "id": planned["id"],
            "status": planned.get("status", SUPPLEMENT_STATUS_OPEN),
            "pending": True,
            "abnormal": False,
            "harvest_id": planned.get("harvest_id"),
            "receipt_no": planned.get("receipt_no"),
            **column_values,
        }
        rows.append(row)
        return row


def supplement_missing_reason(receipt: dict[str, Any]) -> str:
    state = receipt["source_check"]["state"]
    return {
        "pending_batch": "同一出塘区缺少有效苗批",
        "query_failed": "苗批预测数据未加载",
        "zone_not_found": "养殖区未登记，苗批无法归属",
        "unverified": "出塘规格来源未核实",
    }.get(state, "来源待核对")


def sync_batch_into_receipts(batch: dict[str, Any], zone_key: str | None) -> list[dict[str, Any]]:
    """鱼苗投放确认新增苗批后，为同出塘区的人工规格回执补齐来源核对。

    新苗批未写养殖区时，按鱼苗品种匹配同品种养殖区，兼容历史苗批字段。
    只更新来源核对与结论，已确认的实测重量/尾数/规格保持原值。
    """
    zone_keys: set[str] = set()
    if zone_key:
        zone_keys.add(str(zone_key))
    else:
        breed = str(batch.get("鱼苗品种") or "")
        if breed:
            zone_keys = {
                str(row.get("海域编号") or "")
                for row in store.rows("aquafarm")
                if str(row.get("养殖品种") or "") == breed
            }
            zone_keys.discard("")
    if not zone_keys:
        return []
    updated: list[dict[str, Any]] = []
    with store.edit("harvest"):
        rows = store.rows("harvest")
        for entry in rows:
            if str(entry.get("养殖区") or "") not in zone_keys:
                continue
            if str(entry.get("status") or "") != "已确认":
                continue
            receipt = entry.get("人工规格回执")
            if not receipt:
                continue
            check = receipt.get("source_check") or {}
            if check.get("state") not in (
                "pending_batch", "query_failed", "zone_not_found", "unverified"
            ):
                continue
            spec = str(receipt.get("spec") or entry.get("出塘规格") or "")
            if receipt.get("source") == "manual":
                conclusion = "实测可直接结案（苗批来源已核对）"
            elif receipt.get("source") == "prediction":
                conclusion = "补录苗批已核对，历史预测回执保留；如实测需另行录入"
            else:
                conclusion = "补录苗批已核对，出塘规格保持原确认值"
            receipt["source_check"] = {
                "state": "matched",
                "can_close": True,
                "batch": batch.get("检疫编号"),
                "batch_status": batch.get("status"),
                "message": f"已补报同一出塘区的有效苗批 {batch.get('检疫编号') or ''}".strip(),
                "conclusion": conclusion,
            }
            receipt["status"] = "已核对"
            receipt["verification_conclusion"] = conclusion
            receipt["verified_at"] = _now()
            # 冻结字段只读：这里绝不改写实测/已确认数字。
            frozen_snapshot = {
                key: entry.get(key)
                for key in ("已确认重量kg", "已确认尾数", "已确认规格", "实测重量kg", "实测尾数", "实测规格")
            }
            entry["来源核对"] = receipt["source_check"]
            entry["确认结论"] = conclusion
            entry["规格来源"] = receipt.get("source_label")
            for key, value in frozen_snapshot.items():
                if value is not None:
                    entry[key] = value
            updated.append({
                "harvest_id": entry.get("id"),
                "receipt_no": receipt.get("receipt_no"),
                "zone": entry.get("养殖区"),
                "source": receipt.get("source"),
                "source_label": receipt.get("source_label"),
                "spec": spec,
                "conclusion": conclusion,
                "batch": batch.get("检疫编号"),
            })
    if updated:
        _mark_supplements_checked(updated)
    return updated


def _mark_supplements_checked(updates: list[dict[str, Any]]) -> None:
    with store.edit(SUPPLEMENT_MODULE):
        rows = store.rows(SUPPLEMENT_MODULE)
        harvest_ids = {item["harvest_id"] for item in updates}
        for row in rows:
            if row.get("harvest_id") not in harvest_ids:
                continue
            if row.get("status") != SUPPLEMENT_STATUS_OPEN:
                continue
            update = next(item for item in updates if item["harvest_id"] == row.get("harvest_id"))
            row["status"] = SUPPLEMENT_STATUS_CHECKED
            row["pending"] = False
            row["复核结论"] = update["conclusion"]
            row["来源核对"] = "matched"
            row["备注"] = f"苗批 {update['batch'] or ''} 已确认，来源核对完成".strip()
            row["核对苗批"] = update["batch"]


def public_spec_text(spec: str) -> str:
    """把规格统一成前端展示口径，保留历史写法可读性。"""
    grams = parse_spec(spec)
    return format_spec(grams) if grams else str(spec)
