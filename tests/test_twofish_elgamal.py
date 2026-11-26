"""Kiểm thử chuẩn Twofish-256 (Schneier vectors) và mật mã lai Twofish-256 + ElGamal-2048."""
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from hybrid_crypto import twofish_elgamal


class TwofishElGamalTests(unittest.TestCase):
    def test_twofish256_official_vectors(self):
        # Vector 1: all-zero 256-bit key & 128-bit zero plaintext
        c1 = twofish_elgamal.Twofish256(bytes(32))
        pt1 = bytes(16)
        ct1 = c1.encrypt_block(pt1)
        self.assertEqual(ct1.hex(), "57ff739d4dc92c1bd7fc01700cc8216f")
        self.assertEqual(c1.decrypt_block(ct1), pt1)

        # Vector 2: Schneier ecb_ival 256-bit test key & zero plaintext
        key2 = bytes.fromhex("0123456789ABCDEFFEDCBA987654321000112233445566778899AABBCCDDEEFF")
        c2 = twofish_elgamal.Twofish256(key2)
        pt2 = bytes(16)
        ct2 = c2.encrypt_block(pt2)
        self.assertEqual(ct2.hex(), "37527be0052334b89f0cfccae87cfa20")
        self.assertEqual(c2.decrypt_block(ct2), pt2)

    def test_hybrid_roundtrip_and_tamper_detection(self):
        priv, pub = twofish_elgamal.generate_keypair()
        sample = b'{"cod":300000,"shipping_fee":25000,"shop_amount":275000,"tracking_id":"VD001"}'
        aad = b'{"index":0,"session_id":"DS001","shop_id":"SHOP001","version":1}'

        t0 = time.perf_counter()
        pkg = twofish_elgamal.encrypt(sample, pub, aad)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertGreater(elapsed_ms, 0.0)
        self.assertEqual(twofish_elgamal.decrypt(pkg, priv, aad), sample)

        # Lật 1 bit bản mã phải bị HMAC-SHA256 từ chối
        raw_ct = bytearray(twofish_elgamal._unb64(pkg["ciphertext"]))
        raw_ct[0] ^= 0x01
        bad_ct_pkg = dict(pkg, ciphertext=twofish_elgamal._b64(bytes(raw_ct)))
        with self.assertRaises(ValueError):
            twofish_elgamal.decrypt(bad_ct_pkg, priv, aad)

        # Sai AAD phải bị từ chối
        wrong_aad = b'{"index":1,"session_id":"DS001","shop_id":"SHOP001","version":1}'
        with self.assertRaises(ValueError):
            twofish_elgamal.decrypt(pkg, priv, wrong_aad)


if __name__ == "__main__":
    unittest.main()
