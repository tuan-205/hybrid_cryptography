"""Kiểm tra luồng xử lý của giao diện mà không cần màn hình."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from hybrid_crypto.gui import App


class Variable:
    def __init__(self, value=""):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class Table:
    def __init__(self, initial=("0",)):
        self._selected = initial
        self._children = list(initial)

    def get_children(self):
        return list(self._children)

    def selection(self):
        return self._selected

    def selection_set(self, value):
        self._selected = (str(value),)


class EfficiencyTable:
    def __init__(self):
        self.rows = []

    def get_children(self):
        return [str(i) for i in range(len(self.rows))]

    def delete(self, *items):
        if items:
            self.rows = []

    def insert(self, _parent, _index, values=()):
        self.rows.append(tuple(values))


class EfficiencyChart:
    def __init__(self):
        self.rows = []

    def set_rows(self, rows):
        self.rows = list(rows or [])


class HeadlessApp:
    key = App.key
    create_keys = App.create_keys
    signing_keys = App.signing_keys
    validate_output = App.validate_output
    seal_csv = App.seal_csv
    tamper = App.tamper
    new_version = App.new_version
    show_package = App.show_package
    _evaluate_edited_checks = App._evaluate_edited_checks
    _measure_single_package_ms = App._measure_single_package_ms
    _measure_version_benchmarks = App._measure_version_benchmarks
    _record_version_in_history = App._record_version_in_history
    _activate_version = App._activate_version
    activate_selected_version = App.activate_selected_version
    go_to_latest_version = App.go_to_latest_version
    _build_commit_plan = App._build_commit_plan
    commit_session = App.commit_session
    _next_suggested_tid = App._next_suggested_tid
    _current_records_and_checks = App._current_records_and_checks
    _records_for_csv_save = App._records_for_csv_save
    _format_chain_status = App._format_chain_status
    _build_diff_rows = staticmethod(App._build_diff_rows)
    measure_and_refresh_efficiency = App.measure_and_refresh_efficiency
    refresh_efficiency_section = App.refresh_efficiency_section
    reset_tamper = App.reset_tamper

    def __init__(self, folder):
        self.key_dir = Variable(str(folder))
        self.csv_path = Variable(str(Path(__file__).resolve().parents[1] / "data/input/sample_cod.csv"))
        self.session_id = Variable("DS001")
        self.shop_id = Variable("SHOP001")
        self.fee, self.amount = Variable("75000"), Variable("225000")
        self.status, self.info = Variable(), Variable()
        self.table = Table()
        self.table_51 = Table(initial=("1",))
        self.table_52 = EfficiencyTable()
        self.eff_chart = EfficiencyChart()
        self.version_history = {}
        self.csv_preview_rows = []
        self._tampered_version = None
        self._tampered_records = None
        self.package = self.opened = self.edited = None
        self.saved = []

    def save_package(self, package):
        self.saved.append(package)
        return True

    def render(self, records, checks):
        self.displayed = records, checks
        self.table._children = [str(i) for i in range(len(records))]


class GuiFlowTests(unittest.TestCase):
    def test_seal_edit_version(self):
        with tempfile.TemporaryDirectory() as folder:
            app = HeadlessApp(folder)
            app.create_keys()
            app.seal_csv()
            self.assertEqual(app.displayed[1], [True, True])
            app.tamper()
            self.assertEqual(app.displayed[1], [False, True])
            app.new_version()
            self.assertEqual(app.opened["chain"], "khop")
            self.assertEqual(app.opened["metadata"]["version"], 2)
            self.assertEqual(app.opened["records"][0]["shipping_fee"], 75000)
            self.assertEqual(len(app.saved), 2)
            self.assertEqual(app.saved[0]["metadata"]["version"], 1)

    def test_invalid_edit_clears_old_copy(self):
        with tempfile.TemporaryDirectory() as folder:
            app = HeadlessApp(folder)
            app.create_keys()
            app.seal_csv()
            app.tamper()
            app.amount.set("1")
            with self.assertRaises(ValueError):
                app.tamper()
            self.assertIsNone(app.edited)
            with self.assertRaises(ValueError):
                app.new_version()

    def test_efficiency_empty_on_startup(self):
        with tempfile.TemporaryDirectory() as folder:
            app = HeadlessApp(folder)
            app.refresh_efficiency_section()
            self.assertEqual(app.table_52.rows, [])
            self.assertEqual(app.eff_chart.rows, [])
            with self.assertRaises(ValueError):
                app.measure_and_refresh_efficiency()
            self.assertEqual(app.table_52.rows, [])
            self.assertEqual(app.eff_chart.rows, [])

    def test_efficiency_measures_real_per_version_without_fallback(self):
        with tempfile.TemporaryDirectory() as folder:
            app = HeadlessApp(folder)
            app.create_keys()
            app.seal_csv()
            app._record_version_in_history(app.package, app.opened)
            app.tamper()
            app.new_version()
            app._record_version_in_history(app.package, app.opened)

            self.assertEqual(sorted(app.version_history.keys()), [1, 2])
            app.version_history[1]["benchmarks"] = None
            app.version_history[1]["elapsed_ms"] = None
            app.version_history[2]["benchmarks"] = None
            app.version_history[2]["elapsed_ms"] = None

            app.measure_and_refresh_efficiency()

            self.assertEqual(len(app.table_52.rows), 2)
            self.assertEqual(len(app.table_52.rows[0]), 5)
            self.assertEqual(app.table_52.rows[0][:2], ("v1", "2"))
            self.assertEqual(app.table_52.rows[1][:2], ("v2", "2"))

            b1 = app.version_history[1]["benchmarks"]
            b2 = app.version_history[2]["benchmarks"]
            for bench in (b1, b2):
                self.assertIsNotNone(bench)
                self.assertGreater(bench["project_ms"], 0)
                self.assertGreater(bench["aes_rsa_ms"], 0)
                self.assertGreater(bench["twofish_elgamal_ms"], 0)

            self.assertEqual(app.eff_chart.rows[0]["project_ms"], b1["project_ms"])
            self.assertEqual(app.eff_chart.rows[0]["aes_rsa_ms"], b1["aes_rsa_ms"])
            self.assertEqual(app.eff_chart.rows[0]["twofish_elgamal_ms"], b1["twofish_elgamal_ms"])
            self.assertEqual(app.eff_chart.rows[1]["project_ms"], b2["project_ms"])
            self.assertEqual(app.eff_chart.rows[1]["aes_rsa_ms"], b2["aes_rsa_ms"])
            self.assertEqual(app.eff_chart.rows[1]["twofish_elgamal_ms"], b2["twofish_elgamal_ms"])
            self.assertNotEqual(b2["project_ms"], round(b1["project_ms"] + b2["project_ms"], 3))

            (Path(folder) / "shop_public.pem").unlink()
            with self.assertRaises(FileNotFoundError):
                app._measure_single_package_ms(app.opened["records"], app.opened["metadata"])
            with self.assertRaises(FileNotFoundError):
                app.measure_and_refresh_efficiency()

    def test_activate_tampered_version_preserves_error(self):
        with tempfile.TemporaryDirectory() as folder:
            app = HeadlessApp(folder)
            app.create_keys()
            app.seal_csv()
            v1_pkg, v1_opened = app.package, app.opened
            app._record_version_in_history(v1_pkg, v1_opened)

            app.tamper()
            app.new_version()
            app._record_version_in_history(app.package, app.opened)

            # Quay lại v1 và sửa dòng #2 (index=1)
            app.table_51.selection_set("1")
            app.activate_selected_version()
            rec1 = app.opened["records"][1]
            app.table.selection_set("1")
            new_fee = rec1["shipping_fee"] + 10000
            app.fee.set(str(new_fee))
            app.amount.set(str(rec1["cod"] - new_fee))
            app.tamper()
            self.assertEqual(app._tampered_version, 1)
            self.assertEqual(app.displayed[1], [True, False])

            # Chuyển sang xem v2 trước, rồi quay lại nhấp đúp vào v1 (gốc bị sửa)
            app.table_51.selection_set("2")
            app.activate_selected_version()
            self.assertEqual(app.opened["metadata"]["version"], 2)
            self.assertEqual(app._tampered_version, 1)

            app.table_51.selection_set("1")
            app.activate_selected_version()
            self.assertEqual(app.opened["metadata"]["version"], 1)
            self.assertEqual(app._tampered_version, 1)
            self.assertIsNotNone(app.edited)
            self.assertEqual(app.displayed[1], [True, False])
            self.assertEqual(app.table.selection(), ("1",))

            # Chỉ khôi phục khi người dùng bấm Khôi phục gốc
            app.reset_tamper()
            self.assertIsNone(app.edited)
            self.assertIsNone(app._tampered_version)
            self.assertIsNone(app._tampered_records)
            self.assertEqual(app.displayed[1], [True, True])

    def test_commit_session_routes_and_summarizes(self):
        with tempfile.TemporaryDirectory() as folder:
            app = HeadlessApp(folder)
            app.create_keys()
            plan1 = app._build_commit_plan()
            self.assertEqual(plan1["mode"], "seal_csv")
            self.assertEqual(plan1["next_ver"], 1)
            self.assertEqual(plan1["count"], 2)
            self.assertEqual(plan1["total_cod"], 800000)

            app.commit_session()
            self.assertEqual(app.opened["metadata"]["version"], 1)

            # Chưa sửa gì và bỏ đường dẫn CSV -> báo lỗi rõ ràng
            app.csv_path.set("")
            with self.assertRaises(ValueError):
                app._build_commit_plan()

            # Sửa dòng rồi chốt tiếp -> tự chuyển sang new_version v2
            app.tamper()
            plan2 = app._build_commit_plan()
            self.assertEqual(plan2["mode"], "new_version")
            self.assertEqual(plan2["next_ver"], 2)
            self.assertEqual(plan2["count"], 2)
            app.commit_session()
            self.assertEqual(app.opened["metadata"]["version"], 2)
            self.assertEqual(app.opened["chain"], "khop")

    def test_go_to_latest_version_from_older_version(self):
        with tempfile.TemporaryDirectory() as folder:
            app = HeadlessApp(folder)
            app.create_keys()
            app.seal_csv()
            app._record_version_in_history(app.package, app.opened)

            app.tamper()
            app.new_version()
            app._record_version_in_history(app.package, app.opened)

            rec1 = app.opened["records"][1]
            app.table.selection_set("1")
            new_fee = rec1["shipping_fee"] + 5000
            app.fee.set(str(new_fee))
            app.amount.set(str(rec1["cod"] - new_fee))
            app.tamper()
            app.new_version()
            app._record_version_in_history(app.package, app.opened)
            self.assertEqual(app.opened["metadata"]["version"], 3)

            # Quay lại v1 rồi bấm Về bản mới nhất
            app.table_51.selection_set("1")
            app.activate_selected_version()
            self.assertEqual(app.opened["metadata"]["version"], 1)

            app.go_to_latest_version()
            self.assertEqual(app.opened["metadata"]["version"], 3)
            self.assertEqual(app.opened["chain"], "khop")

    def test_next_suggested_tid_and_records_for_csv_save(self):
        with tempfile.TemporaryDirectory() as folder:
            app = HeadlessApp(folder)
            app.create_keys()
            app.seal_csv()
            self.assertEqual(app._next_suggested_tid(), "VD003")
            self.assertEqual(app._records_for_csv_save(), app.opened["records"])

            app.tamper()
            self.assertEqual(app._records_for_csv_save(), app.edited)

    def test_build_diff_rows_formats_changed_added_removed(self):
        old_recs = [
            {"tracking_id": "VD001", "cod": 300000, "shipping_fee": 25000, "shop_amount": 275000},
            {"tracking_id": "VD002", "cod": 500000, "shipping_fee": 30000, "shop_amount": 470000},
        ]
        new_recs = [
            {"tracking_id": "VD001", "cod": 300000, "shipping_fee": 75000, "shop_amount": 225000},
            {"tracking_id": "VD003", "cod": 200000, "shipping_fee": 20000, "shop_amount": 180000},
        ]
        rows, diff = HeadlessApp._build_diff_rows(old_recs, new_recs)
        self.assertEqual(len(diff["changed"]), 1)
        self.assertEqual(len(diff["added"]), 1)
        self.assertEqual(len(diff["removed"]), 1)
        changed_rows = [r for r in rows if r[5] == "changed"]
        self.assertEqual(len(changed_rows), 2)
        self.assertEqual(changed_rows[0][0], "VD001")
        self.assertEqual(changed_rows[0][1], "Phí ship")
        self.assertEqual(changed_rows[0][4], "+50.000 đ")
        self.assertTrue(any(r[5] == "added" and r[0] == "VD003" for r in rows))
        self.assertTrue(any(r[5] == "removed" and r[0] == "VD002" for r in rows))

    def test_format_chain_status_accented_vietnamese(self):
        with tempfile.TemporaryDirectory() as folder:
            app = HeadlessApp(folder)
            app.create_keys()
            app.seal_csv()
            app._record_version_in_history(app.package, app.opened)
            self.assertEqual(app._format_chain_status(app.opened), ("Không có (phiên v1 đầu tiên)", "idle"))

            app.tamper()
            app.new_version()
            self.assertEqual(app._format_chain_status(app.opened), ("✓ Khớp v1", "ok"))

            app.opened["chain"] = "chua doi chieu phien truoc"
            app.version_history.pop(1, None)
            self.assertEqual(app._format_chain_status(app.opened), ("Chưa đối chiếu phiên trước", "warn"))


if __name__ == "__main__":
    unittest.main()
