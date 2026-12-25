#!/usr/bin/env python3
"""Native Linksys NAS200 firmware packer & verifier.

Replaces the legacy 32-bit x86 `images/bind` binary with a deterministic,
bounds-checked Python tool implementing the exact SerComm/Linksys 8 MB NOR
flash image format verified from NAS200_V34R62_GPL:

  0x000000 .. 0x1c0000  mtd0: Kernel (bzImage, max 1,835,008 bytes)
  0x1c0000 .. 0x7bffba  mtd1: Initrd (SquashFS rootfs, max 6,291,386 bytes)
  0x7bffba .. 0x7c0000  SerComm PID block (70 bytes: "sErCoMm" + 56B + "sErCoMm")
  0x7c0000 .. 0x7dffe0  mtd2: Config (zeroed in factory image)
  0x7dffe0 .. 0x7e0000  ASCII hex MD5 (32 bytes) over full 8 MB image w/ slot zeroed
  0x7e0000 .. 0x800000  mtd3: RedBoot (128 KB, with PID copy at 0x7ff9a0)

Also generates safe runtime flash bundles (kernel + rootfs + manifest) that
NEVER touch mtd3 (RedBoot).
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import pathlib
import re
import sys
import tarfile

VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,31}$")

FLASH_SIZE = 0x800000          # 8 MB
KERNEL_OFFSET = 0x000000
KERNEL_MAX = 0x1C0000          # 1,792 KB (mtd0)
ROOTFS_OFFSET = 0x1C0000
ROOTFS_PART_SIZE = 0x600000    # 6,144 KB (mtd1)
ERASE_BLOCK_SIZE = 0x020000    # 128 KB NOR flash erase block
PID_LEN = 0x46                 # 70 bytes
PID_OFFSET_1 = 0x7BFFBA        # End of mtd1 (inside final 128 KB erase block)
ROOTFS_MAX = PID_OFFSET_1 - ROOTFS_OFFSET  # 0x5fffba (factory image writes PID explicitly)
# Runtime flashcp erases whole 128 KB blocks; keep flash OTA rootfs below final erase block to preserve PID
FLASH_OTA_ROOTFS_MAX = ROOTFS_PART_SIZE - ERASE_BLOCK_SIZE  # 0x5e0000 (6,016 KiB)
MD5_OFFSET = 0x7DFFE0          # End of mtd2 (FLASH_SIZE - 0x20020)
MD5_LEN = 0x20                 # 32 ASCII hex bytes
REDBOOT_OFFSET = 0x7E0000
REDBOOT_MAX = 0x020000         # 128 KB (mtd3)
PID_OFFSET_2 = 0x7FF9A0        # Inside RedBoot image slot
SERCOMM_TAG = b"sErCoMm"


def build_pid_block(pid_path: pathlib.Path) -> bytes:
    """Build the 70-byte SerComm PID block from nd51.pid."""
    raw = pid_path.read_text(encoding="ascii").strip()
    if len(raw) < 0x70:
        raise ValueError(f"PID file {pid_path} too short: expected >=112 hex chars, got {len(raw)}")
    hex_str = raw[:0x70]
    try:
        payload = bytes.fromhex(hex_str)
    except ValueError as exc:
        raise ValueError(f"Invalid hex in PID file {pid_path}: {exc}") from exc
    if len(payload) != 0x38:
        raise ValueError(f"Decoded PID payload must be 56 bytes, got {len(payload)}")
    block = SERCOMM_TAG + payload + SERCOMM_TAG
    if len(block) != PID_LEN:
        raise ValueError(f"PID block length mismatch: {len(block)} != {PID_LEN}")
    return block


def pack_factory_image(
    kernel_path: pathlib.Path,
    rootfs_path: pathlib.Path,
    redboot_path: pathlib.Path,
    pid_path: pathlib.Path,
    out_path: pathlib.Path,
) -> dict[str, object]:
    """Pack a byte-exact 8 MB Linksys/SerComm NAS200 firmware .bin image."""
    kernel = kernel_path.read_bytes()
    rootfs = rootfs_path.read_bytes()
    redboot = redboot_path.read_bytes()
    pid_block = build_pid_block(pid_path)

    if len(kernel) == 0 or len(kernel) > KERNEL_MAX:
        raise ValueError(
            f"Kernel size {len(kernel)} bytes out of range (1..{KERNEL_MAX} / 1792 KiB)"
        )
    if len(rootfs) == 0 or len(rootfs) > ROOTFS_MAX:
        raise ValueError(
            f"Rootfs size {len(rootfs)} bytes out of range (1..{ROOTFS_MAX} / 6143.9 KiB)"
        )
    if len(redboot) == 0 or len(redboot) > REDBOOT_MAX:
        raise ValueError(
            f"RedBoot size {len(redboot)} bytes out of range (1..{REDBOOT_MAX} / 128 KiB)"
        )

    buf = bytearray(FLASH_SIZE)
    buf[KERNEL_OFFSET : KERNEL_OFFSET + len(kernel)] = kernel
    buf[ROOTFS_OFFSET : ROOTFS_OFFSET + len(rootfs)] = rootfs
    buf[REDBOOT_OFFSET : REDBOOT_OFFSET + len(redboot)] = redboot

    # Place SerComm PID blocks at both required offsets
    buf[PID_OFFSET_1 : PID_OFFSET_1 + PID_LEN] = pid_block
    buf[PID_OFFSET_2 : PID_OFFSET_2 + PID_LEN] = pid_block

    # Zero MD5 slot, compute ASCII MD5 over full 8 MB image, write it back
    buf[MD5_OFFSET : MD5_OFFSET + MD5_LEN] = b"\x00" * MD5_LEN
    md5_hex = hashlib.md5(buf).hexdigest().encode("ascii")
    if len(md5_hex) != MD5_LEN:
        raise ValueError(f"MD5 hex length mismatch: {len(md5_hex)} != {MD5_LEN}")
    buf[MD5_OFFSET : MD5_OFFSET + MD5_LEN] = md5_hex

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(buf)

    sha256_hex = hashlib.sha256(buf).hexdigest()
    return {
        "output": str(out_path),
        "total_bytes": len(buf),
        "kernel_bytes": len(kernel),
        "kernel_free_bytes": KERNEL_MAX - len(kernel),
        "rootfs_bytes": len(rootfs),
        "rootfs_free_bytes": ROOTFS_MAX - len(rootfs),
        "image_md5_field": md5_hex.decode("ascii"),
        "sha256": sha256_hex,
    }


def verify_factory_image(image_path: pathlib.Path, pid_path: pathlib.Path | None = None) -> dict[str, object]:
    """Verify structure, SerComm PID markers, and embedded MD5 of an 8 MB .bin image."""
    data = bytearray(image_path.read_bytes())
    if len(data) != FLASH_SIZE:
        raise ValueError(f"Expected {FLASH_SIZE} bytes, got {len(data)}")

    pid1 = bytes(data[PID_OFFSET_1 : PID_OFFSET_1 + PID_LEN])
    pid2 = bytes(data[PID_OFFSET_2 : PID_OFFSET_2 + PID_LEN])
    if not (pid1.startswith(SERCOMM_TAG) and pid1.endswith(SERCOMM_TAG)):
        raise ValueError("Missing sErCoMm PID tags at 0x7bffba")
    if pid1 != pid2:
        raise ValueError("PID mismatch between 0x7bffba and 0x7ff9a0")
    if pid_path is not None:
        expected_pid = build_pid_block(pid_path)
        if pid1 != expected_pid:
            raise ValueError("Embedded PID does not match supplied PID file")

    embedded_md5 = bytes(data[MD5_OFFSET : MD5_OFFSET + MD5_LEN])
    data[MD5_OFFSET : MD5_OFFSET + MD5_LEN] = b"\x00" * MD5_LEN
    computed_md5 = hashlib.md5(data).hexdigest().encode("ascii")
    if embedded_md5 != computed_md5:
        raise ValueError(
            f"Embedded MD5 mismatch: embedded={embedded_md5!r} computed={computed_md5!r}"
        )

    return {
        "valid": True,
        "size": FLASH_SIZE,
        "md5_field": computed_md5.decode("ascii"),
        "pid_ok": True,
    }


def pack_flash_ota(
    kernel_path: pathlib.Path,
    rootfs_path: pathlib.Path,
    version: str,
    out_path: pathlib.Path,
) -> dict[str, object]:
    """Pack a safe runtime flash-rescue OTA bundle (updates ONLY mtd0 + mtd1, never mtd3)."""
    if not VERSION_RE.match(version):
        raise ValueError(f"Invalid firmware version string: {version!r}")
    kernel = kernel_path.read_bytes()
    rootfs = rootfs_path.read_bytes()
    if len(kernel) == 0 or len(kernel) > KERNEL_MAX:
        raise ValueError(f"Kernel exceeds mtd0 ({len(kernel)} > {KERNEL_MAX})")
    if len(rootfs) == 0 or len(rootfs) > FLASH_OTA_ROOTFS_MAX:
        raise ValueError(
            f"Rootfs exceeds safe flash OTA mtd1 limit ({len(rootfs)} > {FLASH_OTA_ROOTFS_MAX}, preserves final 128 KiB PID block)"
        )

    manifest = {
        "type": "nas200-flash-ota",
        "version": version,
        "kernel_size": len(kernel),
        "kernel_sha256": hashlib.sha256(kernel).hexdigest(),
        "rootfs_size": len(rootfs),
        "rootfs_sha256": hashlib.sha256(rootfs).hexdigest(),
    }
    manifest_bytes = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("wb") as raw_f, gzip.GzipFile(filename="", mode="wb", fileobj=raw_f, mtime=0) as gz_f:
        with tarfile.open(fileobj=gz_f, mode="w") as tf:
            for name, payload in [
                ("manifest.json", manifest_bytes),
                ("bzImage", kernel),
                ("rootfs.squashfs", rootfs),
            ]:
                info = tarfile.TarInfo(name=name)
                info.size = len(payload)
                info.mode = 0o644
                info.uid = 0
                info.gid = 0
                info.mtime = 0
                tf.addfile(info, io.BytesIO(payload))

    return {
        "output": str(out_path),
        "sha256": hashlib.sha256(out_path.read_bytes()).hexdigest(),
        "manifest": manifest,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="NAS200 native firmware image packer")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_pack = sub.add_parser("pack", help="Pack 8 MB Linksys/SerComm factory .bin image")
    p_pack.add_argument("--kernel", required=True, type=pathlib.Path)
    p_pack.add_argument("--rootfs", required=True, type=pathlib.Path)
    p_pack.add_argument("--redboot", required=True, type=pathlib.Path)
    p_pack.add_argument("--pid", required=True, type=pathlib.Path)
    p_pack.add_argument("--output", required=True, type=pathlib.Path)

    p_verify = sub.add_parser("verify", help="Verify an 8 MB NAS200 .bin image")
    p_verify.add_argument("image", type=pathlib.Path)
    p_verify.add_argument("--pid", type=pathlib.Path, default=None)

    p_ota = sub.add_parser("pack-ota", help="Pack safe mtd0+mtd1 flash rescue OTA tarball")
    p_ota.add_argument("--kernel", required=True, type=pathlib.Path)
    p_ota.add_argument("--rootfs", required=True, type=pathlib.Path)
    p_ota.add_argument("--version", required=True)
    p_ota.add_argument("--output", required=True, type=pathlib.Path)

    args = parser.parse_args(argv)
    if args.cmd == "pack":
        res = pack_factory_image(args.kernel, args.rootfs, args.redboot, args.pid, args.output)
    elif args.cmd == "verify":
        res = verify_factory_image(args.image, args.pid)
    elif args.cmd == "pack-ota":
        res = pack_flash_ota(args.kernel, args.rootfs, args.version, args.output)
    else:
        return 2

    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
