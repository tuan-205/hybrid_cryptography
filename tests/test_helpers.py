"""Kiểm thử các chức năng bổ trợ trong helpers, write_csv và merkle_levels."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from hybrid_crypto import crypto, helpers, integrity, session
from hybrid_crypto.cli import write_key
from hybrid_crypto.records import read_csv, write_csv


class HelpersTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        priv, pub = crypto.generate_keypair()
        cls.issuer_priv_pem, cls.issuer_pub_pem = priv, pub
        cls.issuer_private, cls.issuer_public = crypto.load_private(priv), crypto.load_public(pub)
        priv, pub = crypto.generate_keypair()
        cls.shop_priv_pem, cls.shop_pub_pem = priv, pub
        cls.shop_private, cls.shop_public = crypto.load_private(priv), crypto.load_public(pub)
        cls.records = read_csv(Path(__file__).resolve().parents[1] / "data/input/sample_cod.csv")
        cls.package = session.seal(cls.records, "DS001", "SHOP001", cls.shop_public, cls.issuer_private)
        cls.opened = session.open_session(cls.package, cls.shop_private, cls.issuer_public)

    def test_format_and_summary(self):
        self.assertEqual(helpers.format_vnd(300000), "300.000 đ")
        self.assertEqual(helpers.format_vnd(-25000), "-25.000 đ")
        self.assertEqual(helpers.format_vnd_compact(800000), "800k đ")
        self.assertEqual(helpers.format_vnd_compact(1250000), "1,25M đ")

        summary = helpers.summarize_records(self.records, [True, False])
        self.assertEqual(summary["total_count"], 2)
        self.assertEqual(summary["valid_count"], 1)
        self.assertEqual(summary["invalid_count"], 1)
        self.assertEqual(summary["valid_pct"], 50)
        self.assertEqual(summary["total_cod"], 800000)
        self.assertEqual(summary["total_fee"], 55000)
        self.assertEqual(summary["total_shop_amount"], 745000)

    def test_filter_records(self):
        rows = helpers.filter_records(self.records, [True, False], query="vd002", status_filter="all")
        self.assertEqual([idx for idx, _, _ in rows], [1])
        only_valid = helpers.filter_records(self.records, [True, False], status_filter="valid")
        self.assertEqual([idx for idx, _, _ in only_valid], [0])
        only_invalid = helpers.filter_records(self.records, [True, False], status_filter="invalid")
        self.assertEqual([idx for idx, _, _ in only_invalid], [1])

    def test_write_and_read_csv_roundtrip(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "custom.csv"
            write_csv(out, self.records)
            self.assertEqual(read_csv(out), self.records)

    def test_inspect_key_dir(self):
        with tempfile.TemporaryDirectory() as folder:
            empty = helpers.inspect_key_dir(folder)
            self.assertTrue(empty["exists"])
            self.assertFalse(empty["ready"])

            d = Path(folder)
            write_key(d / "issuer_private.pem", self.issuer_priv_pem, True)
            write_key(d / "issuer_public.pem", self.issuer_pub_pem, False)
            write_key(d / "shop_private.pem", self.shop_priv_pem, True)
            write_key(d / "shop_public.pem", self.shop_pub_pem, False)

            full = helpers.inspect_key_dir(folder)
            self.assertTrue(full["ready"])
            self.assertTrue(full["issuer_pair_ok"])
            self.assertTrue(full["shop_pair_ok"])
            self.assertIsNotNone(full["issuer_fingerprint"])
            self.assertIsNotNone(full["shop_fingerprint"])

    def test_diff_sessions(self):
        newer = copy.deepcopy(self.records)
        newer[0].update(shipping_fee=75000, shop_amount=225000)
        newer.append({"tracking_id": "VD003", "cod": 100000, "shipping_fee": 15000, "shop_amount": 85000})
        diff = helpers.diff_sessions(self.records, newer)
        self.assertEqual(len(diff["changed"]), 1)
        self.assertEqual(diff["changed"][0]["tracking_id"], "VD001")
        self.assertEqual(diff["changed"][0]["changes"]["shipping_fee"]["delta"], 50000)
        self.assertEqual(diff["changed"][0]["changes"]["shop_amount"]["delta"], -50000)
        self.assertEqual(len(diff["added"]), 1)
        self.assertEqual(diff["unchanged"], ["VD002"])

    def test_simulate_attacks(self):
        for atk in ("metadata", "ciphertext", "proof"):
            res = helpers.simulate_attack(self.package, self.shop_private, self.issuer_public, atk, index=0)
            self.assertTrue(res["detected"], f"Attack {atk} should be detected")

    def test_merkle_tree_view_and_audit_report(self):
        levels = integrity.merkle_levels([b"a", b"b", b"c"])
        self.assertEqual(len(levels), 3)
        tree = helpers.build_merkle_tree_view(self.opened["records"], self.opened["metadata"])
        self.assertEqual(tree["root"], self.opened["metadata"]["merkle_root"])
        self.assertEqual(tree["labels"], ["VD001", "VD002"])

        report_dict, report_text = helpers.build_audit_report(self.package, self.opened)
        self.assertEqual(report_dict["session_id"], "DS001")
        self.assertIn("BÁO CÁO KIỂM TOÁN", report_text)
        self.assertIn(self.opened["metadata"]["merkle_root"], report_text)

        with tempfile.TemporaryDirectory() as folder:
            txt_p = Path(folder) / "audit.txt"
            json_p = Path(folder) / "audit.json"
            helpers.export_audit_text(txt_p, report_text)
            helpers.export_audit_json(json_p, report_dict)
            self.assertIn("VD001", txt_p.read_text(encoding="utf-8"))
            loaded = json.loads(json_p.read_text(encoding="utf-8"))
            self.assertEqual(loaded["merkle_root"], self.opened["metadata"]["merkle_root"])

    def test_paper_experiments(self):
        integrity_res = helpers.run_paper_integrity_experiment(alter_index=5)
        self.assertEqual(len(integrity_res["scenario_a"]), 10)
        self.assertTrue(all(x["paper_status"] == "Valid" for x in integrity_res["scenario_a"]))
        self.assertEqual([x["paper_status"] for x in integrity_res["scenario_b"][:5]], ["Valid"] * 5)
        self.assertEqual([x["paper_status"] for x in integrity_res["scenario_b"][5:]], ["Invalid"] * 5)
        self.assertEqual(integrity_res["scenario_b"][5]["merkle_proof_status"], "Invalid")

        eff_rows = helpers.run_paper_efficiency_experiment(repeats=2)
        self.assertEqual(len(eff_rows), 10)
        self.assertEqual(eff_rows[0]["paper_aes_rsa_ms"], 0.266)
        self.assertEqual(eff_rows[9]["paper_twofish_elgamal_ms"], 20.309)

        rep = helpers.build_paper_comparison_report(integrity_res, eff_rows)
        self.assertIn("5.1. KIỂM TRA TÍNH TOÀN VẸN", rep)
        self.assertIn("5.2. KIỂM TRA HIỆU QUẢ", rep)


if __name__ == "__main__":
    unittest.main()

