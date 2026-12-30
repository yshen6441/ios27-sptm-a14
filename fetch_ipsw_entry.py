#!/usr/bin/env python3
"""Fetch a single entry from a remote ZIP (IPSW) using HTTP Range + ZIP64.

Usage: fetch_ipsw_entry.py <ipsw_url> <entry_name> <out_path>
"""
import sys, struct, zlib, urllib.request


def rng(url, a, b):
    r = urllib.request.Request(url, headers={"Range": f"bytes={a}-{b}"})
    return urllib.request.urlopen(r, timeout=180).read()


def main():
    url, target, out = sys.argv[1], sys.argv[2], sys.argv[3]
    size = int(urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=60).headers["Content-Length"])
    tail = rng(url, size - 1024 * 1024, size - 1)
    e = tail.rfind(b"PK\x05\x06")
    loc = tail.rfind(b"PK\x06\x07", 0, e)
    cdo = cds = None
    if loc != -1:
        zoff = struct.unpack_from("<Q", tail, loc + 8)[0]
        z64 = rng(url, zoff, zoff + 55)
        _, _, _, _, _, _, _, _, cds, cdo = struct.unpack_from("<4sQHHIIQQQQ", z64)
    else:
        _, _, _, _, _, _, cds, cdo, _ = struct.unpack_from("<4sHHHHIIH", tail, e)
    cd = rng(url, cdo, cdo + cds - 1)
    off = 0
    while off + 46 <= len(cd):
        (sig, vmade, vneed, flags, method, mt, md, crc, csz, usz, nl, el, cl, ds, ia, ea, lo) = \
            struct.unpack_from("<4sHHHHHHIIIHHHHHII", cd, off)
        name = cd[off + 46:off + 46 + nl].decode()
        extra = cd[off + 46 + nl:off + 46 + nl + el]
        if usz == 0xFFFFFFFF or csz == 0xFFFFFFFF or lo == 0xFFFFFFFF:
            p = 0
            while p + 4 <= len(extra):
                hid, hsz = struct.unpack_from("<HH", extra, p)
                if hid == 1:
                    vals = extra[p + 4:p + 4 + hsz]
                    q = 0
                    if usz == 0xFFFFFFFF:
                        usz = struct.unpack_from("<Q", vals, q)[0]; q += 8
                    if csz == 0xFFFFFFFF:
                        csz = struct.unpack_from("<Q", vals, q)[0]; q += 8
                    if lo == 0xFFFFFFFF:
                        lo = struct.unpack_from("<Q", vals, q)[0]; q += 8
                p += 4 + hsz
        if name == target:
            lh = rng(url, lo, lo + 29)
            ln, le = struct.unpack_from("<HH", lh, 26)
            data = rng(url, lo + 30 + ln + le, lo + 30 + ln + le + csz - 1)
            if method == 8:
                data = zlib.decompressobj(-15).decompress(data)
            elif method != 0:
                raise SystemExit(f"unsupported method {method}")
            open(out, "wb").write(data)
            print(f"wrote {out}: {len(data)} bytes (expected {usz})")
            return
        off += 46 + nl + el + cl
    raise SystemExit("entry not found: " + target)


if __name__ == "__main__":
    main()
