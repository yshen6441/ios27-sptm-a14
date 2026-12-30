#!/usr/bin/env python3
"""
chained_fixups.py — Parse LC_DYLD_CHAINED_FIXUPS from a kernelcache fileset and
resolve auth-rebase pointers. Focused on outer Mach-O; inner fileset entries
can be passed by extracting a slice first.
Usage: python3 chained_fixups.py <image> [target_va_hex]
"""
import struct
import sys

def parse_load_commands(data):
    magic, _, _, _, ncmds, _, _, _ = struct.unpack_from("<IIIIIIII", data, 0)
    if magic != 0xfeedfacf:
        raise ValueError(f"not a Mach-O 64: {hex(magic)}")
    off = 32
    segs, chained, dyld_info = [], None, None
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from("<II", data, off)
        if cmd == 0x19:  # LC_SEGMENT_64
            name = data[off + 8:off + 24].rstrip(b"\x00").decode(errors="replace")
            vmaddr, vmsize, fileoff, filesize = struct.unpack_from("<QQQQ", data, off + 24)
            segs.append((name, vmaddr, vmsize, fileoff, filesize))
        elif cmd == 0x80000034:  # LC_DYLD_CHAINED_FIXUPS
            chained = struct.unpack_from("<II", data, off + 8)
        elif cmd == 0x80000022:  # LC_DYLD_INFO_ONLY
            dyld_info = struct.unpack_from("<IIIIIIIIII", data, off + 8)
        off += cmdsize
    return segs, chained, dyld_info

def main():
    if len(sys.argv) < 2:
        print("usage: chained_fixups.py <image> [target_va_hex]")
        sys.exit(1)
    path = sys.argv[1]
    target = int(sys.argv[2], 16) if len(sys.argv) > 2 else None
    data = open(path, "rb").read()
    segs, chained, dyld_info = parse_load_commands(data)

    print("Segments:")
    for s in segs:
        print(" ", s[0], hex(s[1]), hex(s[3]), hex(s[4]))
    print("Chained fixups:", chained)
    print("DYLD_INFO:", dyld_info)

    if not chained:
        print("no LC_DYLD_CHAINED_FIXUPS, exiting")
        return

    dataoff, datasize = chained
    ver, starts_off, imports_off, symbols_off, imports_cnt, imports_fmt, symbols_fmt = \
        struct.unpack_from("<IIIIIII", data, dataoff)
    starts_base = dataoff + starts_off
    seg_count = struct.unpack_from("<I", data, starts_base)[0]
    print(f"fixups version={ver} segments={seg_count}")
    seg_info_offsets = struct.unpack_from(f"<{seg_count}I", data, starts_base + 4)

    target_cands = set()
    if target is not None:
        for _, vm, _, _, _ in segs:
            target_cands.add((target - vm) & 0xffffffff)

    for si, sio in enumerate(seg_info_offsets):
        if sio == 0:
            continue
        si_addr = starts_base + sio
        size, page_size, pointer_format, segment_offset, max_valid, page_count = \
            struct.unpack_from("<IHHQIH", data, si_addr)
        print(f"seg {si}: fmt={pointer_format} page_size={page_size} "
              f"seg_off={hex(segment_offset)} pages={page_count}")
        page_starts = struct.unpack_from(f"<{page_count}H", data, si_addr + 22)

        for pi, pstart in enumerate(page_starts):
            if pstart == 0xFFFF or (pstart & 0x8000):
                continue
            cur = segment_offset + pi * page_size + pstart
            while True:
                # cur is an offset inside the file for the outer kernelcache image
                fo = cur
                if fo + 8 > len(data):
                    break
                raw = struct.unpack_from("<Q", data, fo)[0]
                auth = (raw >> 63) & 1
                bind = (raw >> 62) & 1
                if bind:
                    nxt = (raw >> 51) & 0x7FF
                    if nxt == 0:
                        break
                    cur += nxt * 8
                    continue
                tgt = raw & 0xffffffff if auth else raw & ((1 << 43) - 1)
                if target_cands and tgt in target_cands:
                    print(f"HIT fo={hex(fo)} raw={hex(raw)} tgt_low={hex(tgt)} auth={auth}")
                nxt = (raw >> 51) & 0x7FF
                if nxt == 0:
                    break
                cur += nxt * 8

if __name__ == "__main__":
    main()