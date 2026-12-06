"""跨模块业务链路测试 — 海洋牧场监测管理平台。"""
from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient


class MarineRanchTests(unittest.TestCase):
    """测试必须覆盖所有模块，至少10条跨模块业务断言。"""

    @classmethod
    def setUpClass(cls):
        cls.tempdir = tempfile.TemporaryDirectory()
        db_path = str(Path(cls.tempdir.name) / "workbench.sqlite3")
        with patch.dict(os.environ, {"WORKBENCH_DB": db_path}):
            from app.main import app
            cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        cls.tempdir.cleanup()

    # ==================== 基础路由与健康检查 ====================

    def test_01_health(self):
        resp = self.client.get("/api/health")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["ok"])
        self.assertGreater(data["modules"], 0)

    def test_02_overview(self):
        resp = self.client.get("/api/overview")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn("cards", data)
        self.assertIn("modules", data)
        self.assertGreater(len(data["modules"]), 0)

    # ==================== CRUD 模块测试 ====================

    def test_03_aquafarm_list(self):
        resp = self.client.get("/api/aquafarm")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertGreater(data["total"], 0)
        self.assertIn("海域编号", data["items"][0])

    def test_04_aquafarm_create_with_validation(self):
        # 海域编号格式错误
        resp = self.client.post("/api/aquafarm", json={
            "values": {"海域编号": "INVALID", "养殖品种": "大黄鱼", "投放密度": "10尾/m³"}
        })
        data = resp.json()
        self.assertFalse(data["ok"])
        self.assertIn("海域编号需为AQUA-XXX", data["message"])

    def test_05_aquafarm_create_duplicate(self):
        # 尝试重复创建已存在的海域编号
        resp = self.client.post("/api/aquafarm", json={
            "values": {"海域编号": "AQUA-001", "养殖品种": "黄鱼", "投放密度": "5尾/m³"}
        })
        data = resp.json()
        self.assertFalse(data["ok"])

    def test_06_aquafarm_create_valid(self):
        resp = self.client.post("/api/aquafarm", json={
            "values": {
                "海域编号": "AQUA-099", "养殖品种": "多宝鱼", "投放密度": "8尾/m³",
                "面积": "3.0公顷", "负责人": "测试员", "建区日期": "2026-11-20"
            }
        })
        data = resp.json()
        self.assertTrue(data["ok"])
        self.assertIsNotNone(data["entry"])
        # 跨模块验证：新创建的记录应该在列表中
        list_resp = self.client.get("/api/aquafarm?养殖品种=多宝鱼")
        self.assertEqual(list_resp.json()["total"], 1)

    # ==================== 水质检测业务校验 ====================

    def test_07_water_test_ph_validation(self):
        # pH超出范围
        resp = self.client.post("/api/water_test", json={
            "values": {"监测点位": "TEST-A", "pH值": "15.0", "溶解氧": "6.0mg/L"}
        })
        data = resp.json()
        self.assertFalse(data["ok"])
        self.assertIn("pH值必须在0-14之间", data["message"])

    def test_08_water_test_create_auto_abnormal(self):
        # 低pH低溶解氧应自动标记为abnormal
        resp = self.client.post("/api/water_test", json={
            "values": {
                "监测点位": "TEST-LOW", "pH值": "5.5", "溶解氧": "3.0mg/L",
                "氨氮浓度": "0.80mg/L", "水温": "25℃", "采样日期": "2026-11-20", "检测员": "李敏"
            }
        })
        data = resp.json()
        self.assertTrue(data["ok"])
        self.assertTrue(data["entry"]["abnormal"])

    # ==================== 投喂记录与跨模块关联 ====================

    def test_09_feed_log_cross_module_zone_validation(self):
        # 投喂记录要求投喂区域存在
        resp = self.client.post("/api/feed_log", json={
            "values": {
                "饲料类型": "颗粒饲料", "投喂量": "50kg", "投喂时间": "2026-11-20 07:00",
                "投喂区域": "NONEXIST-ZONE"
            }
        })
        data = resp.json()
        self.assertFalse(data["ok"])
        self.assertIn("未在养殖区登记中找到", data["message"])

    def test_10_feed_log_create_valid(self):
        resp = self.client.post("/api/feed_log", json={
            "values": {
                "饲料类型": "膨化配合饲料", "投喂量": "100kg", "投喂时间": "2026-11-20 07:00",
                "投喂区域": "AQUA-001", "操作员": "测试员"
            }
        })
        data = resp.json()
        self.assertTrue(data["ok"])

    # ==================== 鱼苗投放业务规则 ====================

    def test_11_fry_batch_validation(self):
        # 检疫编号格式错误
        resp = self.client.post("/api/fry_batch", json={
            "values": {
                "鱼苗品种": "大黄鱼", "投放数量": 10000, "来源苗场": "宁德育苗中心",
                "检疫编号": "INVALID-CERT"
            }
        })
        data = resp.json()
        self.assertFalse(data["ok"])

    def test_12_fry_batch_auto_survival(self):
        # 自动计算存活预估
        resp = self.client.post("/api/fry_batch", json={
            "values": {
                "鱼苗品种": "大黄鱼", "投放数量": 20000, "来源苗场": "宁德育苗中心",
                "检疫编号": "FRY-TEST-20261120"
            }
        })
        data = resp.json()
        self.assertTrue(data["ok"])
        self.assertIn("存活预估", data["entry"])
        # 存活预估应该自动计算
        self.assertTrue(data["entry"]["存活预估"].endswith("%"))

    # ==================== 收获批次预测联动 ====================

    def test_13_harvest_predict_cross_module(self):
        # 根据鱼苗存活预估预测收货规格
        resp = self.client.get("/api/cross/harvest/predict/AQUA-001")
        data = resp.json()
        self.assertTrue(data["ok"])
        self.assertIsNotNone(data.get("prediction"))
        self.assertIn("survival_rate", data["prediction"])

    def test_14_harvest_create(self):
        resp = self.client.post("/api/harvest", json={
            "values": {
                "收获日期": "2026-12-25", "养殖区": "AQUA-001", "出塘规格": "500g/尾",
                "总重量": "10000kg", "收购商": "测试收购商", "质量等级": "一级", "操作员": "测试员"
            }
        })
        data = resp.json()
        self.assertTrue(data["ok"])

    # ==================== 跨模块饲料库存查询 ====================

    def test_15_feed_availability_cross_module(self):
        resp = self.client.get("/api/cross/feed/availability?feed_type=膨化配合饲料")
        data = resp.json()
        self.assertTrue(data["ok"])
        avail = data.get("availability", {})
        self.assertIn("total_purchased_kg", avail)

    # ==================== 状态流转 ====================

    def test_16_aquafarm_status_transition(self):
        # 提交确认
        resp = self.client.post("/api/aquafarm/4/actions", json={"action": "提交确认"})
        data = resp.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["entry"]["status"], "待确认")
        # 提交养殖区
        resp = self.client.post("/api/aquafarm/4/actions", json={"action": "提交养殖区"})
        self.assertTrue(resp.json()["ok"])
        self.assertEqual(resp.json()["entry"]["status"], "已确认")

    def test_17_water_test_status_transition(self):
        resp = self.client.post("/api/water_test/4/actions", json={"action": "提交确认"})
        self.assertTrue(resp.json()["ok"])
        resp = self.client.post("/api/water_test/4/actions", json={"action": "提交水质记录"})
        self.assertTrue(resp.json()["ok"])

    # ==================== 导出功能 ====================

    def test_18_export_csv(self):
        resp = self.client.get("/api/aquafarm/export")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/csv", resp.headers["content-type"])

    # ==================== 其他模块基础功能 ====================

    def test_19_all_modules_listable(self):
        """验证所有20个模块都可列表。"""
        modules = [
            "aquafarm", "water_test", "feed_log", "fry_batch", "harvest",
            "equip_maint", "disease_ctrl", "env_observe", "schedule", "sale_contract",
            "ship_schedule", "env_assess", "trace_link", "patrol", "feed_purchase",
            "quality", "certificate", "parent_fish", "cost_calc", "audit_check"
        ]
        for mod in modules:
            with self.subTest(module=mod):
                resp = self.client.get(f"/api/{mod}")
                self.assertEqual(resp.status_code, 200, f"{mod} 列表失败")
                data = resp.json()
                self.assertIsInstance(data.get("total"), int)
                self.assertIsInstance(data.get("items"), list)

    def test_20_aquafarm_summary(self):
        resp = self.client.get("/api/cross/aquafarm/summary")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["ok"])
        self.assertIn("total_zones", data)

    def test_21_harvest_predict_nonexistent_zone(self):
        resp = self.client.get("/api/cross/harvest/predict/NONEXISTENT")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertFalse(data["ok"])

    def test_22_feed_history(self):
        resp = self.client.get("/api/cross/feed/history/AQUA-001")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["ok"])
        self.assertIn("feeds", data)

    # ==================== 出塘规格取数：暂无苗批 vs 查询失败 ====================

    def test_23_spec_no_valid_batch_vs_query_failed(self):
        """AQUA-005 只有草稿苗批：应返回 no_valid_batch，而不是查询失败。"""
        resp = self.client.get("/api/cross/harvest/spec/AQUA-005")
        data = resp.json()
        self.assertEqual(data["state"], "no_valid_batch")
        self.assertEqual(data["valid_batch_count"], 0)
        self.assertFalse(data["ok"])
        self.assertIn("暂无可用苗批", data["message"])

        from app.services import specification

        original = specification.store.rows

        def failing_rows(module):
            if module == "fry_batch":
                raise RuntimeError("database unavailable")
            return original(module)

        with patch.object(specification.store, "rows", side_effect=failing_rows):
            resp = self.client.get("/api/cross/harvest/spec/AQUA-001")
        data = resp.json()
        self.assertEqual(data["state"], "query_failed")
        self.assertFalse(data["ok"])
        self.assertIsNotNone(data["error"])
        self.assertNotIn("no_valid_batch", data["state"])

    def test_24_spec_legacy_spec_parsing(self):
        """历史 480g/尾 与预测 约408g/尾 共用一份解析规则。"""
        from app.services.specification import parse_spec

        self.assertEqual(parse_spec("480g/尾"), 480.0)
        self.assertEqual(parse_spec("约408g/尾"), 408.0)
        self.assertEqual(parse_spec("每尾400克"), 400.0)
        self.assertIsNone(parse_spec("待实测"))

    # ==================== H07：人工实测与回执 ====================

    def test_25_h07_manual_measurement_receipt(self):
        """H07 当天 20kg/50尾，应得出 400g/尾 并取得人工规格回执。"""
        created = self.client.post("/api/harvest", json={
            "values": {
                "收获日期": "2026-12-05", "养殖区": "AQUA-005", "出塘规格": "待实测",
                "总重量": "20kg", "实测尾数": "50", "操作员": "收获员",
            }
        }).json()
        self.assertTrue(created["ok"])
        harvest_id = created["entry"]["id"]

        result = self.client.post(
            f"/api/harvest/{harvest_id}/actions",
            json={"action": "确认实测", "values": {"实测重量": "20kg", "实测尾数": "50"}},
        ).json()
        self.assertTrue(result["ok"])
        entry = result["entry"]
        self.assertEqual(entry["status"], "已确认")
        self.assertEqual(entry["出塘规格"], "400g/尾")
        self.assertEqual(entry["实测重量kg"], 20.0)
        self.assertEqual(entry["实测尾数"], 50)

        receipt = entry["人工规格回执"]
        self.assertEqual(receipt["source"], "manual")
        self.assertEqual(receipt["source_label"], "人工实测")
        self.assertEqual(receipt["grams_per_fish"], 400.0)
        self.assertTrue(receipt["frozen"])

        # 未确认苗批 → 回执说明仍待苗批核对，并同步补证待办
        self.assertFalse(receipt["source_check"]["can_close"])
        self.assertEqual(receipt["source_check"]["state"], "pending_batch")
        todos = self.client.get("/api/fry_supplement").json()["items"]
        self.assertTrue(any(
            todo.get("harvest_id") == harvest_id and todo.get("status") == "待复核"
            for todo in todos
        ))

    def test_26_manual_measurement_rejects_zero_tail(self):
        """尾数未填或填 0 不得确认成 0g 出塘。"""
        created = self.client.post("/api/harvest", json={
            "values": {"收获日期": "2026-12-05", "养殖区": "AQUA-005", "出塘规格": "待实测"}
        }).json()
        harvest_id = created["entry"]["id"]

        zero = self.client.post(
            f"/api/harvest/{harvest_id}/actions",
            json={"action": "确认实测", "values": {"实测重量": "20kg", "实测尾数": "0"}},
        ).json()
        self.assertFalse(zero["ok"])
        self.assertIn("实测尾数必须大于0", zero["message"])

        missing = self.client.post(
            f"/api/harvest/{harvest_id}/actions",
            json={"action": "确认实测", "values": {"实测重量": "20kg"}},
        ).json()
        self.assertFalse(missing["ok"])
        self.assertIn("实测尾数不能为空", missing["message"])

    def test_27_supplemented_batch_does_not_override_measurement(self):
        """收获已确认后，补到的苗批只能补来源核对，不能覆盖实测事实。"""
        created = self.client.post("/api/harvest", json={
            "values": {"收获日期": "2026-12-05", "养殖区": "AQUA-005", "出塘规格": "待实测"}
        }).json()
        harvest_id = created["entry"]["id"]
        confirmed = self.client.post(
            f"/api/harvest/{harvest_id}/actions",
            json={"action": "确认实测", "values": {"实测重量": "20kg", "实测尾数": "50"}},
        ).json()["entry"]
        self.assertEqual(confirmed["出塘规格"], "400g/尾")

        batch = self.client.post("/api/fry_batch", json={
            "values": {
                "鱼苗品种": "鲍鱼", "投放数量": 10000, "来源苗场": "福建鲍鱼育苗基地",
                "检疫编号": "FRY-FJ-20261205", "投放日期": "2026-12-01",
                "养殖区": "AQUA-005", "存活预估": "80%",
            }
        }).json()["entry"]
        response = self.client.post(
            f"/api/fry_batch/{batch['id']}/actions", json={"action": "确认苗批"}
        ).json()
        self.assertTrue(response["ok"])

        after = self.client.get(f"/api/harvest/{harvest_id}").json()
        self.assertEqual(after["出塘规格"], "400g/尾")
        self.assertEqual(after["实测重量kg"], 20.0)
        self.assertEqual(after["实测尾数"], 50)
        receipt = after["人工规格回执"]
        self.assertEqual(receipt["source"], "manual")
        self.assertEqual(receipt["source_label"], "人工实测")
        self.assertTrue(receipt["source_check"]["can_close"])
        self.assertIn("实测可直接结案", receipt["verification_conclusion"])

        frozen = self.client.post(
            f"/api/harvest/{harvest_id}/actions",
            json={"action": "确认实测", "values": {"实测重量": "35kg", "实测尾数": "50"}},
        ).json()
        self.assertFalse(frozen["ok"])
        self.assertIn("已冻结", frozen["message"])

    def test_28_legacy_receipt_distinguishes_source(self):
        """历史回执必须能分辨预测与人工实测。"""
        legacy = self.client.get("/api/harvest/1").json()
        receipt = legacy["人工规格回执"]
        self.assertTrue(receipt["legacy"])
        self.assertNotEqual(receipt["source"], "manual")
        self.assertEqual(receipt["source_label"], "历史规格")
        self.assertEqual(receipt["spec"], "480g/尾")
        self.assertEqual(receipt["grams_per_fish"], 480.0)

    def test_29_fry_confirmation_fills_receipt_source_check(self):
        """鱼苗投放确认新增苗批时向人工规格回执补齐来源核对。"""
        from app.services.receipts import sync_batch_into_receipts
        from app.store import store

        created = self.client.post("/api/harvest", json={
            "values": {"收获日期": "2026-12-05", "养殖区": "AQUA-004", "出塘规格": "待实测"}
        }).json()["entry"]
        self.client.post(
            f"/api/harvest/{created['id']}/actions",
            json={"action": "确认实测", "values": {"实测重量": "20kg", "实测尾数": "50"}},
        )
        before = self.client.get(f"/api/harvest/{created['id']}").json()["人工规格回执"]
        self.assertEqual(before["source_check"]["state"], "pending_batch")

        batch = {"检疫编号": "FRY-FJ-20261206", "status": "已确认"}
        updated = sync_batch_into_receipts(batch, "AQUA-004")
        self.assertGreaterEqual(len(updated), 1)
        entry = store.find("harvest", created["id"])
        self.assertEqual(entry["出塘规格"], "400g/尾")
        self.assertEqual(entry["人工规格回执"]["source_check"]["state"], "matched")
        self.assertEqual(entry["人工规格回执"]["source_check"]["batch"], "FRY-FJ-20261206")
        self.assertEqual(entry["人工规格回执"]["verification_conclusion"],
                         "实测可直接结案（苗批来源已核对）")

    def test_30_all_modules_listable_including_supplement(self):
        resp = self.client.get("/api/fry_supplement")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIsInstance(data["total"], int)
        self.assertIn("待办编号", data["items"][0])

    def test_31_missing_count_rejected_on_confirm(self):
        created = self.client.post("/api/harvest", json={
            "values": {"收获日期": "2026-12-05", "养殖区": "AQUA-005", "出塘规格": "待实测"}
        }).json()["entry"]
        result = self.client.post(
            f"/api/harvest/{created['id']}/actions",
            json={"action": "确认实测", "values": {"实测重量": "20kg", "实测尾数": ""}},
        ).json()
        self.assertFalse(result["ok"])
        self.assertIn("实测尾数不能为空", result["message"])

    def test_32_legacy_prediction_receipt_marked_prediction(self):
        from app.store import store

        with store.edit("harvest"):
            row = store.find("harvest", 1)
            row["规格来源"] = "预测"
        receipt = self.client.get("/api/cross/harvest/1/receipt").json()["receipt"]
        self.assertEqual(receipt["source"], "prediction")
        self.assertEqual(receipt["source_label"], "预测")

    def _fresh_zone(self, zone_no: str, breed: str) -> str:
        created = self.client.post("/api/aquafarm", json={
            "values": {
                "海域编号": zone_no, "养殖品种": breed, "投放密度": "10尾/m³",
                "面积": "1.0公顷", "负责人": "测试员", "建区日期": "2026-12-01",
            }
        }).json()
        self.assertTrue(created["ok"], created["message"])
        return zone_no

    def test_33_supplement_review_visible(self):
        zone = self._fresh_zone("AQUA-091", "测试石斑")
        created = self.client.post("/api/harvest", json={
            "values": {"收获日期": "2026-12-05", "养殖区": zone, "出塘规格": "待实测"}
        }).json()["entry"]
        confirmed = self.client.post(
            f"/api/harvest/{created['id']}/actions",
            json={"action": "确认实测", "values": {"实测重量": "20kg", "实测尾数": "50"}},
        ).json()["entry"]
        self.assertEqual(confirmed["出塘规格"], "400g/尾")
        self.assertEqual(confirmed["人工规格回执"]["source"], "manual")
        self.assertFalse(confirmed["人工规格回执"]["source_check"]["can_close"])

        todos = self.client.get("/api/fry_supplement").json()["items"]
        matching = [t for t in todos if t.get("harvest_id") == created["id"]]
        self.assertTrue(matching)
        todo = matching[-1]
        self.assertEqual(todo["status"], "待复核")
        self.assertIn("仍待苗批", todo["复核结论"])
        review = self.client.post(
            f"/api/fry_supplement/{todo['id']}/actions", json={"action": "复核完成"}
        ).json()
        self.assertTrue(review["ok"])
        self.assertEqual(review["entry"]["status"], "已核对")

    def test_34_batch_without_zone_matches_by_breed(self):
        """历史苗批没有养殖区字段时，按品种补齐同品种养殖区的回执。"""
        from app.services.receipts import sync_batch_into_receipts
        from app.store import store

        zone = self._fresh_zone("AQUA-092", "测试真鲷")
        harvest = self.client.post("/api/harvest", json={
            "values": {"收获日期": "2026-12-05", "养殖区": zone, "出塘规格": "待实测"}
        }).json()["entry"]
        self.client.post(
            f"/api/harvest/{harvest['id']}/actions",
            json={"action": "确认实测", "values": {"实测重量": "20kg", "实测尾数": "50"}},
        )
        before = store.find("harvest", harvest["id"])["人工规格回执"]["source_check"]["state"]
        self.assertEqual(before, "pending_batch")
        updated = sync_batch_into_receipts(
            {"检疫编号": "FRY-LEGACY-20261206", "status": "已确认", "鱼苗品种": "测试真鲷"}, None
        )
        self.assertGreaterEqual(len(updated), 1)
        after = store.find("harvest", harvest["id"])["人工规格回执"]
        self.assertEqual(after["source_check"]["state"], "matched")
        self.assertEqual(after["source_label"], "人工实测")
        self.assertEqual(store.find("harvest", harvest["id"])["出塘规格"], "400g/尾")
