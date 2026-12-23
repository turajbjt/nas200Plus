#!/usr/bin/env python3
"""Unit tests for tools/mkfw.py and tools/mkusb.py."""

import pathlib
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import mkfw
import mkusb

REPO = pathlib.Path(__file__).resolve().parent.parent


class TestFirmwarePacker(unittest.TestCase):
    def test_pack_and_verify_factory_image(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = pathlib.Path(tmpdir)
            kernel = tmp / "bzImage"
            rootfs = tmp / "rootfs.squashfs"
            out = tmp / "nas200-test.bin"
            kernel.write_bytes(b"\xeb\xfe" + b"K" * 65534)
            rootfs.write_bytes(b"hsqs" + b"R" * 131068)

            res = mkfw.pack_factory_image(
                kernel, rootfs, REPO / "assets/redboot.bin", REPO / "assets/nd51.pid", out
            )
            self.assertEqual(res["total_bytes"], 0x800000)

            ver = mkfw.verify_factory_image(out, REPO / "assets/nd51.pid")
            self.assertTrue(ver["valid"])
            self.assertEqual(ver["md5_field"], res["image_md5_field"])

            # Verify corruption detection
            bad = bytearray(out.read_bytes())
            bad[0x100] ^= 0xFF
            out.write_bytes(bad)
            with self.assertRaises(ValueError):
                mkfw.verify_factory_image(out)

    def test_bounds_enforced(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = pathlib.Path(tmpdir)
            big_k = tmp / "big_kernel"
            small_r = tmp / "small_rootfs"
            out = tmp / "out.bin"
            big_k.write_bytes(b"A" * (mkfw.KERNEL_MAX + 1))
            small_r.write_bytes(b"B" * 4096)
            with self.assertRaises(ValueError):
                mkfw.pack_factory_image(
                    big_k, small_r, REPO / "assets/redboot.bin", REPO / "assets/nd51.pid", out
                )

    def test_usb_image_and_ota(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = pathlib.Path(tmpdir)
            rootfs = tmp / "rootfs.squashfs"
            rootfs.write_bytes(b"hsqs" + b"\x00" * 65532)
            usb_img = tmp / "usb.img"
            ota_tgz = tmp / "ota.tar.gz"

            res_img = mkusb.build_usb_image(rootfs, "0.1.0-test", usb_img)
            self.assertTrue(usb_img.exists())
            self.assertEqual(res_img["version"], "0.1.0-test")

            # Verify GPT labels via sfdisk
            dump = subprocess.check_output(["sfdisk", "-d", str(usb_img)], text=True)
            for label in ["NAS200_CFG", "NAS200_SWAP", "NAS200_ROOTA", "NAS200_ROOTB"]:
                self.assertIn(label, dump)

            res_ota = mkusb.build_usb_ota_bundle(rootfs, "0.1.0-test", ota_tgz)
            self.assertTrue(ota_tgz.exists())
            self.assertTrue(ota_tgz.with_suffix(".gz.sha256").exists())
            self.assertEqual(res_ota["manifest"]["version"], "0.1.0-test")


if __name__ == "__main__":
    unittest.main()
