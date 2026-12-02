#!/usr/bin/env python3
"""dex 小補丁工具：就地改幾條指令，重算 header 的 checksum / SHA-1。

只做「同長度改寫」，不改動碼表、寄存器數、insns_size，
所以不需要重排任何偏移，改完 dex 仍可正常 odex。
"""
import hashlib
import struct
import sys
import zlib


def patch(dex: bytearray, offset: int, new_bytes: bytes) -> None:
    old = bytes(dex[offset:offset + len(new_bytes)])
    print(f"  @0x{offset:x}: {old.hex(' ')}  ->  {new_bytes.hex(' ')}")
    dex[offset:offset + len(new_bytes)] = new_bytes


def fix_header(dex: bytearray) -> None:
    if dex[:4] != b"dex\n":
        raise SystemExit("not a dex file")
    file_size = struct.unpack_from("<I", dex, 32)[0]
    if file_size != len(dex):
        raise SystemExit(f"size mismatch: header {file_size}, file {len(dex)}")
    sha1 = hashlib.sha1(bytes(dex[32:])).digest()
    dex[12:32] = sha1
    adler = zlib.adler32(bytes(dex[12:])) & 0xFFFFFFFF
    struct.pack_into("<I", dex, 8, adler)
    print(f"  header: sha1={sha1.hex()[:16]}… adler32={adler:#010x}")


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        print("usage: patch_dex.py <in.dex> <out.dex> <offset:hexbytes> [...]")
        return 2
    src, dst = sys.argv[1], sys.argv[2]
    dex = bytearray(open(src, "rb").read())
    for spec in sys.argv[3:]:
        off, hexstr = spec.split(":")
        patch(dex, int(off, 0), bytes.fromhex(hexstr))
    fix_header(dex)
    open(dst, "wb").write(dex)
    print(f"  wrote {dst} ({len(dex)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
