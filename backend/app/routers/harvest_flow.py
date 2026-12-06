"""收获实测与人工规格回执 API：页面据此区分暂无苗批和查询失败。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services import service_for
from app.services.harvest import HarvestService

router = APIRouter(prefix="/api/cross/harvest", tags=["收获实测"])

harvest_svc: HarvestService = service_for("harvest")  # type: ignore[assignment]


class MeasurementPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    action: str = "确认实测"
    remark: str | None = None


@router.get("/spec/{zone}")
def specification_state(zone: str) -> dict[str, Any]:
    """返回共享取数规则的完整状态：loaded / no_valid_batch / query_failed。"""
    return harvest_svc.specification_context(zone)


@router.get("/{entry_id}/receipt")
def harvest_receipt(entry_id: int) -> dict[str, Any]:
    """读取人工规格回执；历史记录会自动补一份可读回执。"""
    receipt = harvest_svc.receipt_for(entry_id)
    if receipt is None:
        raise HTTPException(status_code=404, detail=f"收获批次 {entry_id} 无可读回执")
    return {"ok": True, "receipt": receipt}


@router.post("/{entry_id}/measurement")
def report_measurement(entry_id: int, payload: MeasurementPayload) -> dict[str, Any]:
    """按出塘规格录入实测重量和尾数，并取得人工规格回执。"""
    entry, message = harvest_svc.run_action(entry_id, payload.action, payload.values)
    return {"ok": entry is not None, "message": message, "entry": entry}
