#!/usr/bin/env python3
"""Fetch only Firmware/sptm.t8101.release.im4p from the iPhone13,1 27.0.1 IPSW
using HTTP Range over the remote ZIP central directory (no 11 GB download)."""
import sys, struct, zlib, hashlib, urllib.request

URL = sys.argv[2] if len(sys.argv) > 2 else "https://updates.cdn-apple.com/2026FallFCS/d1cd8e9c-7afc-42aa-99d4-dda92b9fe9db/iPhone13,1_27.0.1_24A446_Restore.ipsw"
TARGET = "Firmware/sptm.t8101.release.im4p"
OUT = sys.argv[1] if len(sys.argv) > 1 else "sptm.t8101.release.im4p"

def rng(start, end, url=URL):
    if end < start:
        return b""
    req = urllib.request.Request(url, headers={"Range": f"bytes={start}-{end}"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()

def size_of(url=URL):
    req = urllib.request.Request(url, method="HEAD")
    with urllib.request.urlopen(req, timeout=60) as r:
        return int(r.headers["Content-Length"])

size = size_of()
print("IPSW size:", size)
tail = rng(size - 1024 * 1024, size - 1)
eocd = tail.rfind(b"PK\x05\x06")
assert eocd != -1, "EOCD not found"
eocd_abs = size - len(tail) + eocd
_, disk, cd_disk, n_this, n_total, cd_size, cd_off, comment_len = struct.unpack_from("<4sHHHHIIH", tail, eocd)[:8]
print("EOCD entries:", n_total, "cd_size:", cd_size, "cd_off:", cd_off)
if cd_off == 0xFFFFFFFF or cd_size == 0xFFFFFFFF or n_total == 0xFFFF:
    loc = tail.rfind(b"PK\x06\x07", 0, eocd)
    assert loc != -1, "ZIP64 locator not found"
    z64_off = struct.unpack_from("<Q", tail, loc + 8)[0]
    z64 = rng(z64_off, z64_off + 56)
    sig, zsize, vm, vn, dno, dcno, ent_disk, cd_entries, cd_sz, cdo = struct.unpack_from("<4sQHHIIQQQQ", z64)
    cd_size, cd_off, n_total = cd_sz, cdo, cd_entries
    print("ZIP64 cd_size:", cd_size, "cd_off:", cd_off, "entries:", n_total)

cd = rng(cd_off, cd_off + cd_size - 1)
print("CD bytes:", len(cd))
off = 0
found = None
while off + 46 <= len(cd):
    if cd[off:off+4] != b"PK\x01\x02":
        break
    (sig, vmade, vneed, flags, method, mtime, mdate, crc, csize, usize,
     nlen, elen, clen, dstart, iattr, eattr, local_off) = struct.unpack_from("<4sHHHHHHIIIHHHHHII", cd, off)
    name = cd[off+46:off+46+nlen]
    extra = cd[off+46+nlen:off+46+nlen+elen]
    if csize == 0xFFFFFFFF or usize == 0xFFFFFFFF or local_off == 0xFFFFFFFF:
        p = 0
        while p + 4 <= len(extra):
            hid, hsz = struct.unpack_from("<HH", extra, p)
            if hid == 1:
                vals = extra[p+4:p+4+hsz]
                q = 0
                if usize == 0xFFFFFFFF:
                    usize = struct.unpack_from("<Q", vals, q)[0]; q += 8
                if csize == 0xFFFFFFFF:
                    csize = struct.unpack_from("<Q", vals, q)[0]; q += 8
                if local_off == 0xFFFFFFFF:
                    local_off = struct.unpack_from("<Q", vals, q)[0]; q += 8
            p += 4 + hsz
    if name.decode("utf-8", "replace") == TARGET:
        found = dict(method=method, csize=csize, usize=usize, local_off=local_off,
                     flags=flags, crc=crc, name=name.decode())
        print("FOUND:", found)
        break
    off += 46 + nlen + elen + clen
assert found, "target entry not found"

lh = rng(found["local_off"], found["local_off"] + 30 - 1)
lnlen, lelen = struct.unpack_from("<HH", lh, 26)
data_off = found["local_off"] + 30 + lnlen + lelen
data = rng(data_off, data_off + found["csize"] - 1)
print("fetched:", len(data), "method:", found["method"])
if found["method"] == 8:
    data = zlib.decompressobj(-15).decompress(data)
elif found["method"] != 0:
    raise SystemExit(f"unsupported method {found['method']}")
print("uncompressed:", len(data), "expected:", found["usize"])
print("sha256:", hashlib.sha256(data).hexdigest())
open(OUT, "wb").write(data)
print("wrote", OUT)
