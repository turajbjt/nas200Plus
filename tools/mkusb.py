#!/usr/bin/env python3
"""Generate Tier 3 NAS200 USB OS disk image (GPT A/B + Config + Swap) and OTA bundle.

USB GPT Partition Layout (899 MiB total, fits on any >=1 GB USB stick):
  Part 1: NAS200_CFG    (128 MiB, ext4)  - Persistent config (/etc/nas200, SSH keys, bootstate)
  Part 2: NAS200_SWAP   (256 MiB, swap)  - Swap space (prevents OOM in 32 MB RAM during fsck/mdadm)
  Part 3: NAS200_ROOTA  (256 MiB, raw SquashFS slot) - OS Slot A (active initially)
  Part 4: NAS200_ROOTB  (256 MiB, raw SquashFS slot) - OS Slot B (seeded for atomic updates/fallback)

Runs entirely unprivileged using sfdisk, mke2fs (-d), and mkswap!
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,31}$")


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()

SECTOR = 512
MIB = 1024 * 1024

# Partition geometry (in MiB, aligned to 1 MiB)
PART_CFG_START_MIB = 1
PART_CFG_SIZE_MIB = 128

PART_SWAP_START_MIB = PART_CFG_START_MIB + PART_CFG_SIZE_MIB       # 129
PART_SWAP_SIZE_MIB = 256

PART_ROOTA_START_MIB = PART_SWAP_START_MIB + PART_SWAP_SIZE_MIB    # 385
PART_ROOTA_SIZE_MIB = 256

PART_ROOTB_START_MIB = PART_ROOTA_START_MIB + PART_ROOTA_SIZE_MIB  # 641
PART_ROOTB_SIZE_MIB = 256

TOTAL_SIZE_MIB = PART_ROOTB_START_MIB + PART_ROOTB_SIZE_MIB + 2    # 899 MiB

# GPT type GUIDs
GUID_LINUX_FS = "0FC63DAF-8483-4772-8E79-3D69D8477DE4"
GUID_LINUX_SWAP = "0657FD6D-A4AB-43C4-84E5-0933C84B4F4F"


def run(cmd: list[str], input_text: str | None = None) -> None:
    subprocess.run(
        cmd,
        input=input_text,
        text=True,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


def find_tool(name: str) -> str:
    for candidate in [name, f"/sbin/{name}", f"/usr/sbin/{name}"]:
        path = shutil.which(candidate)
        if path:
            return path
    raise FileNotFoundError(f"Required tool not found in PATH or /sbin: {name}")


def build_usb_image(
    rootfs_path: pathlib.Path,
    version: str,
    out_path: pathlib.Path,
    seed_auth_key: pathlib.Path | None = None,
) -> dict[str, object]:
    """Create a complete GPT USB disk image ready to dd onto a USB flash drive."""
    if not VERSION_RE.match(version):
        raise ValueError(f"Invalid firmware version string: {version!r}")
    sfdisk = find_tool("sfdisk")
    mke2fs = find_tool("mke2fs")
    mkswap = find_tool("mkswap")

    rootfs_bytes = rootfs_path.read_bytes()
    slot_max = PART_ROOTA_SIZE_MIB * MIB
    if len(rootfs_bytes) == 0 or len(rootfs_bytes) > slot_max:
        raise ValueError(f"USB rootfs image size {len(rootfs_bytes)} exceeds slot size {slot_max}")

    out_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="nas200-usb-") as tmpdir:
        tmp = pathlib.Path(tmpdir)

        # 1. Build initial NAS200_CFG ext4 partition
        cfg_dir = tmp / "cfg"
        (cfg_dir / "ssh").mkdir(parents=True)
        os.chmod(cfg_dir / "ssh", 0o700)
        (cfg_dir / "config").mkdir(parents=True)

        (cfg_dir / "bootstate").write_text(
            f"ACTIVE_SLOT=A\n"
            f"PENDING_SLOT=\n"
            f"BOOT_TRIES=0\n"
            f"SLOT_A_VERSION={version}\n"
            f"SLOT_B_VERSION={version}\n",
            encoding="utf-8",
        )
        (cfg_dir / "config" / "network.conf").write_text(
            "MODE=dhcp\n"
            "HOSTNAME=nas200\n"
            "IPADDR=192.168.1.200\n"
            "NETMASK=255.255.255.0\n"
            "GATEWAY=192.168.1.1\n"
            "DNS=192.168.1.1\n"
            "NTP_SERVER=pool.ntp.org\n",
            encoding="utf-8",
        )
        if seed_auth_key and seed_auth_key.exists():
            shutil.copy2(seed_auth_key, cfg_dir / "ssh" / "authorized_keys")
            os.chmod(cfg_dir / "ssh" / "authorized_keys", 0o600)

        cfg_img = tmp / "cfg.ext4"
        with cfg_img.open("wb") as f:
            f.truncate(PART_CFG_SIZE_MIB * MIB)
        run([
            mke2fs, "-t", "ext4", "-F", "-q",
            "-L", "NAS200_CFG",
            "-d", str(cfg_dir),
            "-O", "^metadata_csum_seed",
            str(cfg_img),
        ])

        # 2. Build NAS200_SWAP partition image
        swap_img = tmp / "swap.img"
        with swap_img.open("wb") as f:
            f.truncate(PART_SWAP_SIZE_MIB * MIB)
        run([mkswap, "-L", "NAS200_SWAP", str(swap_img)])

        # 3. Create final GPT disk image & partition table
        with out_path.open("wb") as f:
            f.truncate(TOTAL_SIZE_MIB * MIB)

        sfdisk_script = (
            "label: gpt\n"
            "unit: sectors\n"
            f"start={PART_CFG_START_MIB * 2048}, size={PART_CFG_SIZE_MIB * 2048}, type={GUID_LINUX_FS}, name=\"NAS200_CFG\"\n"
            f"start={PART_SWAP_START_MIB * 2048}, size={PART_SWAP_SIZE_MIB * 2048}, type={GUID_LINUX_SWAP}, name=\"NAS200_SWAP\"\n"
            f"start={PART_ROOTA_START_MIB * 2048}, size={PART_ROOTA_SIZE_MIB * 2048}, type={GUID_LINUX_FS}, name=\"NAS200_ROOTA\"\n"
            f"start={PART_ROOTB_START_MIB * 2048}, size={PART_ROOTB_SIZE_MIB * 2048}, type={GUID_LINUX_FS}, name=\"NAS200_ROOTB\"\n"
        )
        run([sfdisk, "--no-reread", str(out_path)], input_text=sfdisk_script)

        # 4. Stream partition payloads directly into their offsets (avoids 384+ MiB RAM spikes)
        with out_path.open("r+b") as disk:
            disk.seek(PART_CFG_START_MIB * MIB)
            with cfg_img.open("rb") as src:
                shutil.copyfileobj(src, disk, 1024 * 1024)

            disk.seek(PART_SWAP_START_MIB * MIB)
            with swap_img.open("rb") as src:
                shutil.copyfileobj(src, disk, 1024 * 1024)

            disk.seek(PART_ROOTA_START_MIB * MIB)
            disk.write(rootfs_bytes)

            # Seed Slot B with the same initial known-good rootfs so fallback is immediately valid
            disk.seek(PART_ROOTB_START_MIB * MIB)
            disk.write(rootfs_bytes)

    return {
        "output": str(out_path),
        "total_mib": TOTAL_SIZE_MIB,
        "rootfs_bytes": len(rootfs_bytes),
        "version": version,
        "sha256": sha256_file(out_path),
    }


def build_usb_ota_bundle(
    rootfs_path: pathlib.Path,
    version: str,
    out_path: pathlib.Path,
) -> dict[str, object]:
    """Create a checksummed A/B OTA update tarball (.tar.gz) for live NAS200 updates."""
    if not VERSION_RE.match(version):
        raise ValueError(f"Invalid firmware version string: {version!r}")
    rootfs = rootfs_path.read_bytes()
    slot_max = PART_ROOTA_SIZE_MIB * MIB
    if len(rootfs) == 0 or len(rootfs) > slot_max:
        raise ValueError(f"Rootfs size {len(rootfs)} exceeds USB slot max {slot_max}")

    manifest = {
        "type": "nas200-usb-ab-ota",
        "version": version,
        "rootfs_size": len(rootfs),
        "rootfs_sha256": hashlib.sha256(rootfs).hexdigest(),
    }
    manifest_bytes = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("wb") as raw_f, gzip.GzipFile(filename="", mode="wb", fileobj=raw_f, mtime=0) as gz_f:
        with tarfile.open(fileobj=gz_f, mode="w") as tf:
            for name, payload in [
                ("manifest.json", manifest_bytes),
                ("rootfs.squashfs", rootfs),
            ]:
                info = tarfile.TarInfo(name=name)
                info.size = len(payload)
                info.mode = 0o644
                info.uid = 0
                info.gid = 0
                info.mtime = 0
                tf.addfile(info, io.BytesIO(payload))

    bundle_sha = sha256_file(out_path)
    out_path.with_suffix(out_path.suffix + ".sha256").write_text(
        f"{bundle_sha}  {out_path.name}\n", encoding="utf-8"
    )
    return {
        "output": str(out_path),
        "sha256": bundle_sha,
        "manifest": manifest,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="NAS200 Tier 3 USB image & OTA builder")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_img = sub.add_parser("disk", help="Create flashable GPT USB disk image (A/B + Config + Swap)")
    p_img.add_argument("--rootfs", required=True, type=pathlib.Path)
    p_img.add_argument("--version", required=True)
    p_img.add_argument("--output", required=True, type=pathlib.Path)
    p_img.add_argument("--ssh-key", type=pathlib.Path, default=None)

    p_ota = sub.add_parser("ota", help="Create A/B OTA update tarball (.tar.gz + .sha256)")
    p_ota.add_argument("--rootfs", required=True, type=pathlib.Path)
    p_ota.add_argument("--version", required=True)
    p_ota.add_argument("--output", required=True, type=pathlib.Path)

    args = parser.parse_args(argv)
    if args.cmd == "disk":
        res = build_usb_image(args.rootfs, args.version, args.output, args.ssh_key)
    elif args.cmd == "ota":
        res = build_usb_ota_bundle(args.rootfs, args.version, args.output)
    else:
        return 2

    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
