"""Mật mã lai Twofish-256 (CTR + HMAC-SHA256) và ElGamal-2048 (RFC 3526 Group 14)."""
import base64
import hashlib
import hmac
import os
import secrets
import struct

# RFC 3526 Section 3: 2048-bit MODP Group (Group 14) safe prime
ELGAMAL_P = int(
    "FFFFFFFFFFFFFFFFC90FDAA22168C234C4C6628B80DC1CD1"
    "29024E088A67CC74020BBEA63B139B22514A08798E3404DD"
    "EF9519B3CD3A431B302B0A6DF25F14374FE1356D6D51C245"
    "E485B576625E7EC6F44C42E9A637ED6B0BFF5CB6F406B7ED"
    "EE386BFB5A899FA5AE9F24117C4B1FE649286651ECE45B3D"
    "C2007CB8A163BF0598DA48361C55D39A69163FA8FD24CF5F"
    "83655D23DCA3AD961C62F356208552BB9ED529077096966D"
    "670C354E4ABC9804F1746C08CA18217C32905E462E36CE3B"
    "E39E772C180E86039B2783A2EC07A28FB5C55DF06F4C52C9"
    "DE2BCBF6955817183995497CEA956AE515D2261898FA0510"
    "15728E5A8AACAA68FFFFFFFFFFFFFFFF",
    16,
)
ELGAMAL_G = 2
_SHORT_EXPONENT_BITS = 256

# Twofish S-box t-tables (Schneier et al., 1998)
_Q0_T = (
    (0x8, 0x1, 0x7, 0xD, 0x6, 0xF, 0x3, 0x2, 0x0, 0xB, 0x5, 0x9, 0xE, 0xC, 0xA, 0x4),
    (0xE, 0xC, 0xB, 0x8, 0x1, 0x2, 0x3, 0x5, 0xF, 0x4, 0xA, 0x6, 0x7, 0x0, 0x9, 0xD),
    (0xB, 0xA, 0x5, 0xE, 0x6, 0xD, 0x9, 0x0, 0xC, 0x8, 0xF, 0x3, 0x2, 0x4, 0x7, 0x1),
    (0xD, 0x7, 0xF, 0x4, 0x1, 0x2, 0x6, 0xE, 0x9, 0xB, 0x3, 0x0, 0x8, 0x5, 0xC, 0xA),
)
_Q1_T = (
    (0x2, 0x8, 0xB, 0xD, 0xF, 0x7, 0x6, 0xE, 0x3, 0x1, 0x9, 0x4, 0x0, 0xA, 0xC, 0x5),
    (0x1, 0xE, 0x2, 0xB, 0x4, 0xC, 0x3, 0x7, 0x6, 0xD, 0xA, 0x5, 0xF, 0x9, 0x0, 0x8),
    (0x4, 0xC, 0x7, 0x5, 0x1, 0x6, 0x9, 0xA, 0x0, 0xE, 0xD, 0x8, 0x2, 0xB, 0x3, 0xF),
    (0xB, 0x9, 0x5, 0x1, 0xC, 0x3, 0xD, 0xE, 0x6, 0x4, 0x7, 0xF, 0x2, 0x0, 0x8, 0xA),
)

_MDS = (
    (0x01, 0xEF, 0x5B, 0x5B),
    (0x5B, 0xEF, 0xEF, 0x01),
    (0xEF, 0x5B, 0x01, 0xEF),
    (0xEF, 0x01, 0xEF, 0x5B),
)

_RS = (
    (0x01, 0xA4, 0x55, 0x87, 0x5A, 0x58, 0xDB, 0x9E),
    (0xA4, 0x56, 0x82, 0xF3, 0x1E, 0xC6, 0x68, 0xE5),
    (0x02, 0xA1, 0xFC, 0xC1, 0x47, 0xAE, 0x3D, 0x19),
    (0xA4, 0x55, 0x87, 0x5A, 0x58, 0xDB, 0x9E, 0x03),
)


def _ror4(x):
    return ((x >> 1) | ((x & 1) << 3)) & 0xF


def _build_q_table(t):
    table = [0] * 256
    for x in range(256):
        a0, b0 = x >> 4, x & 0xF
        a1 = a0 ^ b0
        b1 = a0 ^ _ror4(b0) ^ ((8 * a0) & 0xF)
        a2, b2 = t[0][a1], t[1][b1]
        a3 = a2 ^ b2
        b3 = a2 ^ _ror4(b2) ^ ((8 * a2) & 0xF)
        a4, b4 = t[2][a3], t[3][b3]
        table[x] = (b4 << 4) | a4
    return tuple(table)


_Q0 = _build_q_table(_Q0_T)
_Q1 = _build_q_table(_Q1_T)


def _gf_mult(a, b, modulus):
    res = 0
    for _ in range(8):
        if b & 1:
            res ^= a
        hi = a & 0x80
        a = (a << 1) & 0xFF
        if hi:
            a ^= modulus & 0xFF
        b >>= 1
    return res


def _build_mds_tables():
    tables = [[0] * 256 for _ in range(4)]
    for col in range(4):
        for val in range(256):
            w = 0
            for row in range(4):
                prod = _gf_mult(_MDS[row][col], val, 0x169)
                w |= prod << (8 * row)
            tables[col][val] = w
    return tuple(tuple(t) for t in tables)


_MDS_TABLES = _build_mds_tables()


def _rol32(x, n):
    x &= 0xFFFFFFFF
    return ((x << n) | (x >> (32 - n))) & 0xFFFFFFFF


def _ror32(x, n):
    x &= 0xFFFFFFFF
    return ((x >> n) | (x << (32 - n))) & 0xFFFFFFFF


def _h_func(x, l_words):
    """Hàm h(X, L) cho khóa 256-bit (len(l_words) == 4)."""
    y0 = x & 0xFF
    y1 = (x >> 8) & 0xFF
    y2 = (x >> 16) & 0xFF
    y3 = (x >> 24) & 0xFF

    l3, l2, l1, l0 = l_words[3], l_words[2], l_words[1], l_words[0]

    y0 = _Q1[y0] ^ (l3 & 0xFF)
    y1 = _Q0[y1] ^ ((l3 >> 8) & 0xFF)
    y2 = _Q0[y2] ^ ((l3 >> 16) & 0xFF)
    y3 = _Q1[y3] ^ ((l3 >> 24) & 0xFF)

    y0 = _Q1[y0] ^ (l2 & 0xFF)
    y1 = _Q1[y1] ^ ((l2 >> 8) & 0xFF)
    y2 = _Q0[y2] ^ ((l2 >> 16) & 0xFF)
    y3 = _Q0[y3] ^ ((l2 >> 24) & 0xFF)

    y0 = _Q1[_Q0[_Q0[y0] ^ (l1 & 0xFF)] ^ (l0 & 0xFF)]
    y1 = _Q0[_Q0[_Q1[y1] ^ ((l1 >> 8) & 0xFF)] ^ ((l0 >> 8) & 0xFF)]
    y2 = _Q1[_Q1[_Q0[y2] ^ ((l1 >> 16) & 0xFF)] ^ ((l0 >> 16) & 0xFF)]
    y3 = _Q0[_Q1[_Q1[y3] ^ ((l1 >> 24) & 0xFF)] ^ ((l0 >> 24) & 0xFF)]

    return _MDS_TABLES[0][y0] ^ _MDS_TABLES[1][y1] ^ _MDS_TABLES[2][y2] ^ _MDS_TABLES[3][y3]


def _rs_word(chunk8):
    w = 0
    for row in range(4):
        acc = 0
        for col in range(8):
            acc ^= _gf_mult(_RS[row][col], chunk8[col], 0x14D)
        w |= acc << (8 * row)
    return w


class Twofish256:
    """Block cipher Twofish chuẩn 128-bit block, 256-bit key (16 vòng Feistel)."""

    def __init__(self, key: bytes):
        if len(key) != 32:
            raise ValueError("Twofish256 yeu cau khoa 32 byte (256 bit)")
        m = struct.unpack("<8I", key)
        me = (m[0], m[2], m[4], m[6])
        mo = (m[1], m[3], m[5], m[7])
        # Vector S đảo ngược thứ tự các nhóm 8 byte
        s = tuple(_rs_word(key[8 * i : 8 * (i + 1)]) for i in range(3, -1, -1))

        rho = 0x01010101
        k_sched = [0] * 40
        for i in range(20):
            a = _h_func((2 * i) * rho, me)
            b = _rol32(_h_func((2 * i + 1) * rho, mo), 8)
            k_sched[2 * i] = (a + b) & 0xFFFFFFFF
            k_sched[2 * i + 1] = _rol32((a + 2 * b) & 0xFFFFFFFF, 9)
        self.k = tuple(k_sched)

        # Dựng sẵn 4 bảng S-box đầy đủ của hàm g(X) = h(X, S)
        sboxes = [[0] * 256 for _ in range(4)]
        s3, s2, s1, s0 = s[3], s[2], s[1], s[0]
        for x in range(256):
            b0 = _Q1[_Q0[_Q0[_Q1[_Q1[x] ^ (s3 & 0xFF)] ^ (s2 & 0xFF)] ^ (s1 & 0xFF)] ^ (s0 & 0xFF)]
            b1 = _Q0[_Q0[_Q1[_Q1[_Q0[x] ^ ((s3 >> 8) & 0xFF)] ^ ((s2 >> 8) & 0xFF)] ^ ((s1 >> 8) & 0xFF)] ^ ((s0 >> 8) & 0xFF)]
            b2 = _Q1[_Q1[_Q0[_Q0[_Q0[x] ^ ((s3 >> 16) & 0xFF)] ^ ((s2 >> 16) & 0xFF)] ^ ((s1 >> 16) & 0xFF)] ^ ((s0 >> 16) & 0xFF)]
            b3 = _Q0[_Q1[_Q1[_Q0[_Q1[x] ^ ((s3 >> 24) & 0xFF)] ^ ((s2 >> 24) & 0xFF)] ^ ((s1 >> 24) & 0xFF)] ^ ((s0 >> 24) & 0xFF)]
            sboxes[0][x] = _MDS_TABLES[0][b0]
            sboxes[1][x] = _MDS_TABLES[1][b1]
            sboxes[2][x] = _MDS_TABLES[2][b2]
            sboxes[3][x] = _MDS_TABLES[3][b3]
        self.s0 = tuple(sboxes[0])
        self.s1 = tuple(sboxes[1])
        self.s2 = tuple(sboxes[2])
        self.s3 = tuple(sboxes[3])

    def _g(self, x):
        return (
            self.s0[x & 0xFF]
            ^ self.s1[(x >> 8) & 0xFF]
            ^ self.s2[(x >> 16) & 0xFF]
            ^ self.s3[(x >> 24) & 0xFF]
        )

    def encrypt_block(self, block: bytes) -> bytes:
        if len(block) != 16:
            raise ValueError("Khoi Twofish phai dung 16 byte")
        r0, r1, r2, r3 = struct.unpack("<4I", block)
        k = self.k
        r0 ^= k[0]
        r1 ^= k[1]
        r2 ^= k[2]
        r3 ^= k[3]

        s0, s1, s2, s3 = self.s0, self.s1, self.s2, self.s3
        for rnd in range(16):
            t0 = s0[r0 & 0xFF] ^ s1[(r0 >> 8) & 0xFF] ^ s2[(r0 >> 16) & 0xFF] ^ s3[(r0 >> 24) & 0xFF]
            r1_rot = ((r1 << 8) | (r1 >> 24)) & 0xFFFFFFFF
            t1 = s0[r1_rot & 0xFF] ^ s1[(r1_rot >> 8) & 0xFF] ^ s2[(r1_rot >> 16) & 0xFF] ^ s3[(r1_rot >> 24) & 0xFF]
            f0 = (t0 + t1 + k[2 * rnd + 8]) & 0xFFFFFFFF
            f1 = (t0 + 2 * t1 + k[2 * rnd + 9]) & 0xFFFFFFFF
            new_r0 = ((r2 ^ f0) >> 1) | (((r2 ^ f0) & 1) << 31)
            new_r1 = (((r3 << 1) | (r3 >> 31)) & 0xFFFFFFFF) ^ f1
            r2, r3 = r0, r1
            r0, r1 = new_r0, new_r1

        # Bỏ hoán đổi vòng cuối và output whitening
        c0 = r2 ^ k[4]
        c1 = r3 ^ k[5]
        c2 = r0 ^ k[6]
        c3 = r1 ^ k[7]
        return struct.pack("<4I", c0, c1, c2, c3)

    def decrypt_block(self, block: bytes) -> bytes:
        if len(block) != 16:
            raise ValueError("Khoi Twofish phai dung 16 byte")
        c0, c1, c2, c3 = struct.unpack("<4I", block)
        k = self.k
        r2 = c0 ^ k[4]
        r3 = c1 ^ k[5]
        r0 = c2 ^ k[6]
        r1 = c3 ^ k[7]

        s0, s1, s2, s3 = self.s0, self.s1, self.s2, self.s3
        for rnd in range(15, -1, -1):
            r0, r1, r2, r3 = r2, r3, r0, r1
            t0 = s0[r0 & 0xFF] ^ s1[(r0 >> 8) & 0xFF] ^ s2[(r0 >> 16) & 0xFF] ^ s3[(r0 >> 24) & 0xFF]
            r1_rot = ((r1 << 8) | (r1 >> 24)) & 0xFFFFFFFF
            t1 = s0[r1_rot & 0xFF] ^ s1[(r1_rot >> 8) & 0xFF] ^ s2[(r1_rot >> 16) & 0xFF] ^ s3[(r1_rot >> 24) & 0xFF]
            f0 = (t0 + t1 + k[2 * rnd + 8]) & 0xFFFFFFFF
            f1 = (t0 + 2 * t1 + k[2 * rnd + 9]) & 0xFFFFFFFF
            r2 = (((r2 << 1) | (r2 >> 31)) & 0xFFFFFFFF) ^ f0
            tmp_r3 = r3 ^ f1
            r3 = (tmp_r3 >> 1) | ((tmp_r3 & 1) << 31)

        p0 = r0 ^ k[0]
        p1 = r1 ^ k[1]
        p2 = r2 ^ k[2]
        p3 = r3 ^ k[3]
        return struct.pack("<4I", p0, p1, p2, p3)


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _unb64(value: str) -> bytes:
    return base64.b64decode(value, validate=True)


def twofish_ctr_crypt(cipher: Twofish256, nonce_16: bytes, data: bytes) -> bytes:
    """Mã hóa/giải mã dòng theo chế độ Twofish-256-CTR với nonce 16 byte."""
    if len(nonce_16) != 16:
        raise ValueError("Nonce Twofish-CTR phai dung 16 byte")
    ctr = int.from_bytes(nonce_16, "big")
    out = bytearray(len(data))
    mask128 = (1 << 128) - 1
    for offset in range(0, len(data), 16):
        keystream = cipher.encrypt_block(((ctr) & mask128).to_bytes(16, "big"))
        chunk = data[offset : offset + 16]
        for j, b in enumerate(chunk):
            out[offset + j] = b ^ keystream[j]
        ctr += 1
    return bytes(out)


def generate_keypair():
    """Sinh cặp khóa ElGamal-2048 trên RFC 3526 MODP Group 14."""
    bound = (1 << _SHORT_EXPONENT_BITS) - 2
    x = secrets.randbelow(bound) + 2
    y = pow(ELGAMAL_G, x, ELGAMAL_P)
    private_key = {"p": ELGAMAL_P, "g": ELGAMAL_G, "x": x}
    public_key = {"p": ELGAMAL_P, "g": ELGAMAL_G, "y": y}
    return private_key, public_key


def elgamal_encrypt_bytes(key_bytes: bytes, public_key: dict) -> dict:
    """Bọc khóa phiên 32 byte bằng ElGamal-2048."""
    if len(key_bytes) != 32:
        raise ValueError("Khoa phien can boc phai dung 32 byte")
    p, g, y = public_key["p"], public_key["g"], public_key["y"]
    m = int.from_bytes(b"\x01" + key_bytes, "big")
    k = secrets.randbelow((1 << _SHORT_EXPONENT_BITS) - 2) + 2
    c1 = pow(g, k, p)
    s = pow(y, k, p)
    c2 = (m * s) % p
    return {
        "c1": _b64(c1.to_bytes(256, "big")),
        "c2": _b64(c2.to_bytes(256, "big")),
    }


def elgamal_decrypt_bytes(wrapped: dict, private_key: dict) -> bytes:
    """Giải bọc khóa phiên 32 byte bằng khóa riêng ElGamal-2048."""
    p, x = private_key["p"], private_key["x"]
    c1 = int.from_bytes(_unb64(wrapped["c1"]), "big")
    c2 = int.from_bytes(_unb64(wrapped["c2"]), "big")
    s = pow(c1, x, p)
    m = (c2 * pow(s, -1, p)) % p
    raw = m.to_bytes(33, "big")
    if raw[0] != 1:
        raise ValueError("Khoa phien ElGamal khong hop le")
    return raw[1:]


def _derive_keys(session_key: bytes):
    enc_key = hashlib.sha256(b"twofish-enc:" + session_key).digest()
    mac_key = hashlib.sha256(b"twofish-mac:" + session_key).digest()
    return enc_key, mac_key


def encrypt(data: bytes, public_key: dict, aad: bytes) -> dict:
    """Mã hóa lai bằng Twofish-256-CTR + HMAC-SHA256 và bọc khóa bằng ElGamal-2048."""
    session_key = os.urandom(32)
    nonce = os.urandom(16)
    enc_key, mac_key = _derive_keys(session_key)
    ciphertext = twofish_ctr_crypt(Twofish256(enc_key), nonce, data)
    mac = hmac.new(mac_key, aad + nonce + ciphertext, hashlib.sha256).digest()
    return {
        "nonce": _b64(nonce),
        "ciphertext": _b64(ciphertext),
        "mac": _b64(mac),
        "wrapped_key": elgamal_encrypt_bytes(session_key, public_key),
    }


def decrypt(item: dict, private_key: dict, aad: bytes) -> bytes:
    """Giải mã và xác thực MAC gói mã hóa lai Twofish-256 + ElGamal-2048."""
    session_key = elgamal_decrypt_bytes(item["wrapped_key"], private_key)
    nonce = _unb64(item["nonce"])
    ciphertext = _unb64(item["ciphertext"])
    mac = _unb64(item["mac"])
    enc_key, mac_key = _derive_keys(session_key)
    expected_mac = hmac.new(mac_key, aad + nonce + ciphertext, hashlib.sha256).digest()
    if not hmac.compare_digest(mac, expected_mac):
        raise ValueError("MAC khong hop le")
    return twofish_ctr_crypt(Twofish256(enc_key), nonce, ciphertext)
