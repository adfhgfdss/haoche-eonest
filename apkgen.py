# -*- coding: utf-8 -*-
"""
apkgen.py · 在容器里直接生成"带指定服务器地址"的安装包
--------------------------------------------------------
做的事：
  1. 拿一份已签名的模板 APK（/data/apk/template.apk）
  2. 把 assets/ui/app.js 里的 DEF_BASES 换成后台配置的地址（主线在前，备用在后）
  3. 不重新编译，原样写回 zip（保留 STORED 条目 4 字节对齐）
  4. 用 keystore 导出的私钥重签 APK Signature Scheme v2（纯标准库，不需要 JDK）

只依赖标准库：hashlib / zlib / struct / base64。
"""
import base64
import hashlib
import io
import os
import re
import struct
import zlib

# ============================ DER / RSA ============================


def _der_len(n):
    if n < 0x80:
        return bytes([n])
    b = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(b)]) + b


def _der(tag, body):
    return bytes([tag]) + _der_len(len(body)) + body


def _tlv_walk(buf):
    """逐个吐出 (tag, value)，只处理定长编码，够解析密钥用。"""
    i = 0
    n = len(buf)
    while i < n:
        tag = buf[i]
        i += 1
        ln = buf[i]
        i += 1
        if ln & 0x80:
            k = ln & 0x7F
            ln = int.from_bytes(buf[i:i + k], "big")
            i += k
        yield tag, buf[i:i + ln]
        i += ln


def _der_int(tag_val):
    return int(tag_val.hex() or "0", 16)


def parse_pkcs8(pem_bytes, passwd=None):
    """从 PEM 私钥里取出 (n, e, d)。支持 PKCS#8 与 PKCS#1。"""
    txt = pem_bytes.decode("ascii")
    m = re.search(r"-----BEGIN ([A-Z ]+)-----(.*?)-----END \1-----", txt, re.S)
    if not m:
        raise ValueError("ed25519/未知格式的私钥")
    body = base64.b64decode("".join(m.group(2).split()))
    tag, val = next(_tlv_walk(body))
    if tag != 0x30:
        raise ValueError("私钥外层不是 SEQUENCE")
    if m.group(1).startswith("RSA PRIVATE KEY"):
        return _parse_rsa_priv(val)
    # PKCS#8: SEQ { INTEGER 0, AlgId, OCTET STRING { RSAPrivateKey } }
    parts = list(_tlv_walk(val))
    for t, v in parts:
        if t == 0x04:
            inner_tag, inner = next(_tlv_walk(v))
            return _parse_rsa_priv(inner)
    raise ValueError("PKCS#8 里没找到私钥")


def _parse_rsa_priv(val):
    ints = [v for t, v in _tlv_walk(val) if t == 0x02]
    if len(ints) < 4:
        raise ValueError("RSA 私钥字段不足")
    n = _der_int(ints[1])
    e = _der_int(ints[2])
    d = _der_int(ints[3])
    return n, e, d


def rsa_spki(n, e):
    """拼出 SubjectPublicKeyInfo（v2 签名块里要放这个）。"""
    def _i(x):
        b = x.to_bytes((x.bit_length() + 8) // 8, "big")
        return _der(0x02, b)

    rsa_pub = _der(0x30, _i(n) + _i(e))
    alg = _der(0x30, _der(0x06, bytes.fromhex("2a864886f70d010101")) + b"\x05\x00")
    return _der(0x30, alg + _der(0x03, b"\x00" + rsa_pub))


def _digest_info(sha256):
    alg = _der(0x30, _der(0x06, bytes.fromhex("608648016503040201")) + b"\x05\x00")
    return _der(0x30, alg + _der(0x04, sha256))


def rsa_sign(n, e, d, data):
    k = (n.bit_length() + 7) // 8
    t = _digest_info(hashlib.sha256(data).digest())
    em = b"\x00\x01" + b"\xff" * (k - 3 - len(t)) + b"\x00" + t
    return pow(int.from_bytes(em, "big"), d, n).to_bytes(k, "big")


# ============================ zip 读写 ============================

_STRIP_V1 = re.compile(r"^META-INF/(MANIFEST\.MF|[^/]+\.(SF|RSA|DSA|EC))$", re.I)


def _local_header(name_b, extra, method, crc, csize, usize, flags, mtime, mdate):
    return (b"PK\x03\x04" + struct.pack("<HHHHHIIIHH", 20, flags, method,
                                        mtime, mdate, crc, csize, usize,
                                        len(name_b), len(extra)) + name_b + extra)


def rebuild_zip(src_zip_path, replace=None, strip_v1=True):
    """读入 APK，按需替换若干条目，重新写出 zip 字节。
    返回 (body_bytes, cd_start, cd_size, entry_count)；body 为 entries + 中央目录，不含 EOCD。
    STORED 条目做 4 字节对齐（resources.arsc 必须对齐，否则 R+ 上装不上）。"""
    import zipfile

    replace = replace or {}
    out = io.BytesIO()
    central = []
    with zipfile.ZipFile(src_zip_path) as zf:
        for zi in zf.infolist():
            name = zi.filename
            if strip_v1 and _STRIP_V1.match(name):
                continue
            data = replace.get(name)
            if data is None:
                data = zf.read(name)
            method = 8 if zi.compress_type == zipfile.ZIP_DEFLATED else 0
            if name.endswith("/"):
                method = 0
            if method == 8:
                co = zlib.compressobj(9, zlib.DEFLATED, -15)
                payload = co.compress(data) + co.flush()
            else:
                payload = data
            crc = zlib.crc32(data) & 0xFFFFFFFF
            name_b = name.encode("utf-8")
            flags = 0x0800 if any(ord(c) > 127 for c in name) else 0
            y, mo, dd, hh, mi, ss = zi.date_time
            mtime = (hh << 11) | (mi << 5) | (ss // 2)
            mdate = ((y - 1980) << 9) | (mo << 5) | dd
            pos = out.tell()
            extra = b""
            if method == 0:
                need = (4 - ((pos + 30 + len(name_b) + 4) % 4)) % 4
                if need:
                    extra = struct.pack("<HH", 0x0000, need) + b"\x00" * need
            offset = out.tell()
            out.write(b"PK\x03\x04" + struct.pack(
                "<HHHHHIIIHH", 20, flags, method, mtime, mdate,
                crc, len(payload), len(data), len(name_b), len(extra)) + name_b + extra)
            out.write(payload)
            central.append((name_b, extra, method, crc, len(payload), len(data),
                            flags, mtime, mdate, offset))
    cd_start = out.tell()
    for name_b, extra, method, crc, csize, usize, flags, mtime, mdate, offset in central:
        out.write(b"PK\x01\x02" + struct.pack(
            "<HHHHHHIIIHHHHHII", 20, 20, flags, method, mtime, mdate,
            crc, csize, usize, len(name_b), len(extra), 0, 0, 0, 0, offset)
            + name_b + extra)
    body = out.getvalue()
    cd_size = len(body) - cd_start
    return body, cd_start, cd_size, len(central)


def _eocd(count, cd_size, cd_offset):
    return b"PK\x05\x06" + struct.pack("<HHHHIIH", 0, 0, count, count, cd_size, cd_offset, 0)


# ============================ v2 签名 ============================

_V2_ID = 0x7109871A
_MAGIC = b"APK Sig Block 42"
_SHA256_RSA = 0x0103


def _lp(b):
    return struct.pack("<I", len(b)) + b


def _chunk_digest(sections):
    """按 AOSP 规则分三段各自 1MB 分块：条目区 / 中央目录 / EOCD。
    注意：分块边界在每个 section 开头重置，不能把三段拼起来一次切。"""
    chunk = 1024 * 1024
    parts = []
    for sec in sections:
        for i in range(0, len(sec), chunk):
            piece = sec[i:i + chunk]
            parts.append(hashlib.sha256(b"\xa5" + struct.pack("<I", len(piece)) + piece).digest())
    if not parts:
        parts.append(hashlib.sha256(b"\xa5" + struct.pack("<I", 0)).digest())
    return hashlib.sha256(b"\x5a" + struct.pack("<I", len(parts)) + b"".join(parts)).digest()


def sign_v2(body, cd_start, cd_size, entry_count, cert_der, n, e, d):
    """在中央目录前插入 APK Signing Block，重算摘要并做 RSA 签名。"""
    digest = _chunk_digest([body[:cd_start], body[cd_start:],
                            _eocd(entry_count, cd_size, cd_start)])

    signed_data = (_lp(_lp(struct.pack("<I", _SHA256_RSA) + _lp(digest)))
                   + _lp(_lp(cert_der)) + _lp(b""))
    signature = rsa_sign(n, e, d, signed_data)
    signer = (_lp(signed_data)
              + _lp(_lp(struct.pack("<I", _SHA256_RSA) + _lp(signature)))
              + _lp(rsa_spki(n, e)))
    v2_value = _lp(_lp(signer))
    pair = struct.pack("<Q", 4 + len(v2_value)) + struct.pack("<I", _V2_ID) + v2_value
    # 块结构：[size u64][pairs][size u64]["APK Sig Block 42" 16B]
    size = len(pair) + 8 + 16
    block = struct.pack("<Q", size) + pair + struct.pack("<Q", size) + _MAGIC

    return (body[:cd_start] + block + body[cd_start:]
            + _eocd(entry_count, cd_size, cd_start + len(block)))


# ============================ 对外入口 ============================

DEF_BASES_RE = re.compile(r"(var\s+DEF_BASES\s*=\s*)\[[^\]]*\]")


def patch_appjs(text, bases):
    """把 app.js 里的 DEF_BASES 换成新地址列表。"""
    arr = "[" + ", ".join("'" + str(u).replace("\\", "\\\\").replace("'", "\\'") + "'" for u in bases) + "]"
    new, cnt = DEF_BASES_RE.subn(lambda m: m.group(1) + arr, text, count=1)
    if not cnt:
        raise ValueError("app.js 里没找到 DEF_BASES")
    return new


def load_key(key_path):
    with open(key_path, "rb") as f:
        pem = f.read()
    n, e, d = parse_pkcs8(pem)
    return n, e, d


def load_cert(cert_path):
    with open(cert_path, "rb") as f:
        txt = f.read().decode("ascii")
    m = re.search(r"-----BEGIN CERTIFICATE-----(.*?)-----END CERTIFICATE-----", txt, re.S)
    return base64.b64decode("".join(m.group(1).split()))


# ============================ JKS 支持 ============================
# 直接读 Android 的 .jks，省掉 openssl 转 PEM 那一步

_JKS_MAGIC = 0xFEEDFEED


def _jks_decrypt(enc, password):
    """解 keystore 里的私钥。
    JKS 存的是 EncryptedPrivateKeyInfo(DER)；里面可能是
      · 新版：salt(20) + 密文 + SHA1(20)
      · 老版：FE FE FE FE + 密文 + SHA1(20)
    密钥流 = SHA1(password_utf16be + salt) 每 20 字节滚动一次。"""
    if enc[:4] != b"\xfe\xfe\xfe\xfe":
        for t, v in _tlv_walk(enc):
            if t == 0x30:
                for t2, v2 in _tlv_walk(v):
                    if t2 == 0x04:
                        enc = v2
                        break
                break
    pw = password.encode("utf-16-be")
    if enc[:4] == b"\xfe\xfe\xfe\xfe":
        body, checksum, salt, encr = enc[4:-20], enc[-20:], enc[4:24], enc[24:-20]
    else:
        salt, encr, checksum = enc[:20], enc[20:-20], enc[-20:]
    digest = hashlib.sha1(pw + salt).digest()
    out = bytearray()
    for i, b in enumerate(encr):
        if i and i % 20 == 0:
            digest = hashlib.sha1(pw + digest).digest()
        out.append(b ^ digest[i % 20])
    if hashlib.sha1(pw + bytes(out)).digest() != checksum:
        raise ValueError("keystore 密码不对")
    return bytes(out)


def load_jks(path, password):
    """返回 (cert_der, n, e, d)。"""
    import struct as _st
    data = open(path, "rb").read()
    magic, ver, count = _st.unpack(">III", data[:12])
    if magic != _JKS_MAGIC:
        raise ValueError("不是 JKS 文件")
    i = 12
    cert_der = None
    key_der = None

    def ustr():
        nonlocal i
        (ln,) = _st.unpack(">H", data[i:i + 2])
        i += 2
        v = data[i:i + ln].decode("utf-8", "replace")
        i += ln
        return v

    for _ in range(count):
        tag = _st.unpack(">I", data[i:i + 4])[0]
        i += 4
        ustr()
        i += 8
        if tag == 1:
            kl = _st.unpack(">I", data[i:i + 4])[0]
            i += 4
            blob = data[i:i + kl]
            i += kl
            cn = _st.unpack(">I", data[i:i + 4])[0]
            i += 4
            for k in range(cn):                 # 证书链逐条跳
                ustr()
                cl = _st.unpack(">I", data[i:i + 4])[0]
                i += 4
                if cert_der is None:
                    cert_der = data[i:i + cl]
                i += cl
            if key_der is None:
                key_der = blob
        elif tag == 2:
            ustr()
            cl = _st.unpack(">I", data[i:i + 4])[0]
            i += 4
            if cert_der is None:
                cert_der = data[i:i + cl]
            i += cl
    if key_der is None or cert_der is None:
        raise ValueError("keystore 里没找到私钥/证书")
    der = _jks_decrypt(key_der, password)
    inner = None
    for t, v in _tlv_walk(der):          # 外层 SEQUENCE
        if t != 0x30:
            continue
        for t2, v2 in _tlv_walk(v):      # 里面的 OCTET STRING 才是 RSAPrivateKey
            if t2 == 0x04:
                inner = next(_tlv_walk(v2))[1]
                break
        if inner:
            break
    if inner is None:
        raise ValueError("私钥解出来不是 PKCS#8")
    n, e, d = _parse_rsa_priv(inner)
    return cert_der, n, e, d


def build_apk(src, out_path, bases, key_path, cert_path=None,
              appjs_entry="assets/ui/app.js", jks_password=None):
    """模板 APK → 改写地址 → v2 重签。key_path 可以是 .pem 也可以是 .jks。"""
    import zipfile

    with zipfile.ZipFile(src) as zf:
        old = zf.read(appjs_entry).decode("utf-8")
    new = patch_appjs(old, bases)

    body, cd_start, cd_size, count = rebuild_zip(src, {appjs_entry: new.encode("utf-8")})
    if str(key_path).lower().endswith(".jks"):
        cert, n, e, d = load_jks(key_path, jks_password or "")
    else:
        n, e, d = load_key(key_path)
        cert = load_cert(cert_path)
    final = sign_v2(body, cd_start, cd_size, count, cert, n, e, d)
    tmp = out_path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(final)
    os.replace(tmp, out_path)
    return len(final), (bases[0] if bases else ""), new
