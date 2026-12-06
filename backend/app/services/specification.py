"""出塘规格取数规则：预测与收获登记共用同一份查询/解析实现。

这里把三类结果明确分开，避免页面把「没有苗批」和「接口查询失败」混为一谈：

- ``loaded``          找到有效苗批，可以给出预测规格
- ``no_valid_batch``  查询成功，但同一出塘区暂无已确认的有效苗批
- ``query_failed``    查询过程失败，预测数据没有加载，不能拿默认值冒充实测
- ``zone_not_found``  养殖区本身不存在

历史收获记录里形如 ``480g/尾``、``约408g/尾`` 的规格也由这里统一解析，
新旧数据共用一套口径。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.store import store

# 不同页面/历史接口用过的字段别名。收获登记和实测录入都按这一份别名取数。
WEIGHT_KEYS = (
    "实测重量", "人工实测重量", "实测总重量", "实测重量(kg)", "实测重量（kg）",
    "称重", "测量重量",
)
COUNT_KEYS = (
    "实测尾数", "人工实测尾数", "实测数量", "尾数", "测量尾数",
)
SOURCE_KEYS = ("规格来源", "数据来源", "规格数据来源")

SOURCE_LABELS = {
    "manual": "人工实测",
    "prediction": "预测",
    "historical": "历史规格",
    "unverified": "未核实",
}
SOURCE_CODES = {label: code for code, label in SOURCE_LABELS.items()}


@dataclass
class SpecificationContext:
    """一次规格取数的完整结果，页面和登记逻辑都消费这个结构。"""

    state: str
    zone: dict[str, Any] | None = None
    batches: list[dict[str, Any]] = field(default_factory=list)
    prediction: dict[str, Any] | None = None
    message: str = ""
    error: str | None = None

    @property
    def loaded(self) -> bool:
        return self.state == "loaded"

    def as_dict(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "code": self.state,
            "ok": self.state == "loaded",
            "zone": (self.zone or {}).get("海域编号") if self.zone else None,
            "prediction": self.prediction,
            "valid_batch_count": len(self.batches),
            "message": self.message,
            "error": self.error,
            "source_rule": "shared_harvest_spec_v2",
            "compatible_specs": ["480g/尾", "约408g/尾", "400g/尾"],
        }


def first_value(values: dict[str, Any], keys: tuple[str, ...]) -> str:
    """按别名顺序取第一个非空字段，保留原字符串便于回显。"""
    for key in keys:
        raw = values.get(key)
        if raw is not None and str(raw).strip():
            return str(raw).strip()
    return ""


def parse_weight_kg(raw: str) -> float | None:
    """解析重量并统一成 kg；``20000g`` 会换算为 20kg。"""
    if not raw:
        return None
    number = re.search(r"[\d.]+", str(raw))
    if not number:
        return None
    value = float(number.group())
    text = str(raw).casefold()
    if "kg" in text or "公斤" in text or "千克" in text:
        return value
    # 明确写了克(g)，但没有 kg。避免把 "20g" 当成 20kg。
    if re.search(r"(?<!k)g\b", text) or "克" in text:
        return value / 1000
    # 历史表单的「总重量 / 实测重量」默认按 kg 处理。
    return value


def parse_count(raw: str) -> int | None:
    """解析尾数；尾数必须是正整数，0、空值和小数都不算有效实测。"""
    if not raw:
        return None
    number = re.search(r"[\d.]+", str(raw))
    if not number:
        return None
    value = float(number.group())
    if value != int(value):
        return None
    return int(value)


def resolve_measurement(values: dict[str, Any]) -> dict[str, Any]:
    """从登记参数中解析人工实测的两个事实：重量和尾数。"""
    weight_raw = first_value(values, WEIGHT_KEYS)
    count_raw = first_value(values, COUNT_KEYS)
    # H07 类场景往往把当天称重填在「总重量」里，同时单独报尾数。
    if not weight_raw and count_raw:
        weight_raw = first_value(values, ("总重量", "收获总重量"))
    started = bool(weight_raw or count_raw)
    weight_kg = parse_weight_kg(weight_raw)
    count = parse_count(count_raw)
    errors: list[str] = []
    if started and not weight_raw:
        errors.append("实测重量不能为空，无法按实测确认出塘规格")
    elif weight_raw and weight_kg is None:
        errors.append("实测重量需为有效数值")
    elif weight_kg is not None and weight_kg <= 0:
        errors.append("实测重量必须大于0")
    if started and not count_raw:
        errors.append("实测尾数不能为空，不能按0g/尾确认出塘")
    elif count_raw and count is None:
        errors.append("实测尾数需为整数")
    elif count is not None and count <= 0:
        errors.append("实测尾数必须大于0，不能按0g/尾确认出塘")
    complete = bool(
        weight_kg is not None and weight_kg > 0 and count is not None and count > 0
    )
    return {
        "started": started,
        "weight_raw": weight_raw,
        "count_raw": count_raw,
        "weight_kg": weight_kg,
        "count": count,
        "complete": complete,
        "errors": errors,
        "spec_grams": (weight_kg * 1000 / count) if complete else None,
    }


def format_spec(grams: float | None) -> str:
    """把每尾克重格式化成历史记录一直使用的 ``400g/尾``。"""
    if grams is None or grams <= 0:
        return ""
    value = round(float(grams), 2)
    if abs(value - int(value)) < 1e-9:
        text = str(int(value))
    else:
        text = f"{value:.2f}".rstrip("0").rstrip(".")
    return f"{text}g/尾"


def parse_spec(spec: Any) -> float | None:
    """兼容 ``480g/尾``、``约408g/尾``、``每尾400克`` 等历史规格。"""
    text = str(spec or "").strip()
    if not text:
        return None
    patterns = (
        r"([\d.]+)\s*(?:g|克|G)\s*/\s*(?:尾|只)",
        r"(?:每|/)\s*(?:尾|只)\s*([\d.]+)\s*(?:g|克|G)",
        r"([\d.]+)\s*(?:g|克|G)",
    )
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            try:
                return float(match.group(1))
            except ValueError:
                return None
    return None


def spec_is_zero(spec: Any) -> bool:
    grams = parse_spec(spec)
    return grams is not None and grams <= 0


def _batch_matches_zone(row: dict[str, Any], zone: dict[str, Any]) -> bool:
    """苗批归属：优先看鱼苗记录上的养殖区，历史记录没有该字段则按品种关联。"""
    batch_zone = str(row.get("养殖区") or "").strip()
    if batch_zone:
        return batch_zone in {
            str(zone.get("海域编号") or ""),
            str(zone.get("id") or ""),
        }
    return str(row.get("鱼苗品种") or "") == str(zone.get("养殖品种") or "")


def _is_valid_batch(row: dict[str, Any], zone: dict[str, Any]) -> bool:
    """有效苗批：已确认，且能归属到同一出塘区。"""
    if str(row.get("status") or "") != "已确认":
        return False
    return _batch_matches_zone(row, zone)


def _survival_rate(row: dict[str, Any]) -> float:
    survival_text = str(row.get("存活预估", "85%"))
    match = re.search(r"(\d+(?:\.\d+)?)", survival_text)
    return float(match.group(1)) / 100 if match else 0.85


def _build_prediction(zone: dict[str, Any], batch: dict[str, Any]) -> dict[str, Any]:
    survival = _survival_rate(batch)
    density_text = str(zone.get("投放密度", ""))
    density_match = re.search(r"(\d+)", density_text)
    initial_density = int(density_match.group(1)) if density_match else 10
    effective_density = initial_density * survival
    grams = effective_density * 40
    return {
        "aquafarm": zone.get("海域编号"),
        "breed": zone.get("养殖品种"),
        "fry_batch": batch.get("检疫编号"),
        "batch_status": batch.get("status"),
        "survival_rate": f"{int(survival * 100)}%",
        "estimated_spec": f"约{int(grams)}g/尾",
        "spec": format_spec(int(grams)),
        "grams_per_fish": int(grams),
        "effective_density": f"{effective_density:.1f}尾/m³",
        "source": "prediction",
    }


def lookup_specification(zone_key: str) -> SpecificationContext:
    """预测和收获登记共用的取数入口。

    查询异常不会被吞成「暂无苗批」，而是显式返回 ``query_failed``，
    页面据此提示用户重试，而不是把表单默认值当成真实测量。
    """
    if not str(zone_key or "").strip():
        return SpecificationContext(
            state="zone_not_found",
            message="未提供养殖区，无法查询苗批",
        )
    try:
        farms = store.rows("aquafarm")
        fry_rows = store.rows("fry_batch")
    except Exception as exc:  # noqa: BLE001 - 取数失败要明确告知页面
        return SpecificationContext(
            state="query_failed",
            message="接口查询失败，预测数据未加载，请重试后再确认实测",
            error=str(exc),
        )

    zone = next(
        (
            row for row in farms
            if str(row.get("海域编号", "")) == str(zone_key)
            or str(row.get("id", "")) == str(zone_key)
        ),
        None,
    )
    if zone is None:
        return SpecificationContext(
            state="zone_not_found",
            message=f"未找到养殖区 {zone_key}，无法查询苗批",
        )

    valid_batches = [row for row in fry_rows if _is_valid_batch(row, zone)]
    if not valid_batches:
        return SpecificationContext(
            state="no_valid_batch",
            zone=zone,
            message="暂无可用苗批，可按出塘规格录入实测重量和尾数",
        )

    latest = max(
        valid_batches,
        key=lambda row: (str(row.get("投放日期", "")), int(row.get("id", 0) or 0)),
    )
    return SpecificationContext(
        state="loaded",
        zone=zone,
        batches=valid_batches,
        prediction=_build_prediction(zone, latest),
        message="预测数据已加载",
    )


def resolve_source(value: Any) -> str:
    """把中英文来源统一成 manual / prediction / historical / unverified。"""
    text = str(value or "").strip()
    if not text:
        return ""
    folded = text.casefold()
    if "人工" in text or "实测" in text or folded in {"manual", "measured"}:
        return "manual"
    if "预测" in text or "预估" in text or folded in {"prediction", "predicted"}:
        return "prediction"
    if "历史" in text or "沿用" in text or folded in {"historical", "history"}:
        return "historical"
    if "未核" in text or folded in {"unverified", "unknown"}:
        return "unverified"
    return SOURCE_CODES.get(text, "")


def source_label(code: str) -> str:
    return SOURCE_LABELS.get(code, "未核实")
