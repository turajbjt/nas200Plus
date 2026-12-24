#!/usr/bin/env python3
"""Unit tests for tools/mkfw.py and tools/mkusb.py."""

import os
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

            # Verify bootstate inside NAS200_CFG records both seeded slots and omits unused webui.conf
            with usb_img.open("rb") as f:
                f.seek(mkusb.PART_CFG_START_MIB * mkusb.MIB)
                cfg_blob = f.read(mkusb.PART_CFG_SIZE_MIB * mkusb.MIB)
            self.assertIn(b"SLOT_A_VERSION=0.1.0-test\n", cfg_blob)
            self.assertIn(b"SLOT_B_VERSION=0.1.0-test\n", cfg_blob)
            self.assertNotIn(b"webui.conf", cfg_blob)

    def test_flash_ota_preserves_pid_erase_block(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = pathlib.Path(tmpdir)
            kernel = tmp / "bzImage"
            rootfs_ok = tmp / "rootfs_ok.squashfs"
            rootfs_too_big = tmp / "rootfs_big.squashfs"
            out = tmp / "flash-ota.tar.gz"
            kernel.write_bytes(b"K" * 4096)
            rootfs_ok.write_bytes(b"R" * 4096)
            rootfs_too_big.write_bytes(b"R" * (mkfw.FLASH_OTA_ROOTFS_MAX + 1))

            res = mkfw.pack_flash_ota(kernel, rootfs_ok, "0.1.0-test", out)
            self.assertTrue(out.exists())
            self.assertEqual(res["manifest"]["type"], "nas200-flash-ota")

            with self.assertRaises(ValueError):
                mkfw.pack_flash_ota(kernel, rootfs_too_big, "0.1.0-test", out)

    def test_defconfig_overlays_exist(self):
        br_dir = REPO / "buildroot"
        for defcfg in (br_dir / "configs").glob("*_defconfig"):
            for line in defcfg.read_text(encoding="utf-8").splitlines():
                if line.startswith("BR2_ROOTFS_OVERLAY="):
                    val = line.split("=", 1)[1].strip().strip('"')
                    for entry in val.split():
                        rel = entry.replace("$(BR2_EXTERNAL_NAS200_PLUS_PATH)/", "")
                        self.assertTrue(
                            (br_dir / rel).is_dir(),
                            f"Missing overlay directory referenced in {defcfg.name}: {rel}",
                        )

    def test_nas200_passwd_preserves_shadow_inode(self):
        script = REPO / "buildroot/board/nas200/overlay-common/usr/sbin/nas200-passwd"
        with tempfile.TemporaryDirectory() as tmpdir:
            shadow = pathlib.Path(tmpdir) / "shadow"
            shadow.write_text(
                "root::0:0:99999:7:::\n"
                "daemon:*:0:0:99999:7:::\n",
                encoding="utf-8",
            )
            orig_ino = os.stat(shadow).st_ino
            env = dict(os.environ, NAS200_SHADOW_FILE=str(shadow))
            test_hash = "$6$testsalt$abcdefghijklmnop"

            subprocess.run([str(script), "set-hash", test_hash], env=env, check=True)
            self.assertEqual(os.stat(shadow).st_ino, orig_ino)
            lines = shadow.read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines[0], f"root:{test_hash}:0:0:99999:7:::")
            self.assertEqual(lines[1], "daemon:*:0:0:99999:7:::")

            # Invalid hashes containing ':' or newline must be rejected without modifying file
            for invalid in ("bad:hash", "bad\nhash", ""):
                bad = subprocess.run(
                    [str(script), "set-hash", invalid],
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
                self.assertNotEqual(bad.returncode, 0)
            self.assertEqual(shadow.read_text(encoding="utf-8").splitlines()[0], f"root:{test_hash}:0:0:99999:7:::")

    def test_api_cgi_input_filtering(self):
        cgi = REPO / "webui/cgi-bin/api.cgi"

        def run_cgi(action: str, body: str) -> str:
            env = dict(
                os.environ,
                REQUEST_METHOD="POST",
                QUERY_STRING=f"action={action}",
                CONTENT_LENGTH=str(len(body.encode("utf-8"))),
            )
            proc = subprocess.run(
                [str(cgi)],
                input=body,
                text=True,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=True,
            )
            return proc.stdout

        # Reject invalid hostname, NTP option injection, SSH command= injection, and leading '-' password
        out_host = run_cgi("network", "hostname=-badhost&mode=dhcp")
        self.assertIn("X-Content-Type-Options: nosniff", out_host)
        self.assertIn('"ok":false', out_host)

        out_ntp = run_cgi("network", "hostname=nas200&mode=dhcp&ntp=-evil.flag")
        self.assertIn('"ok":false', out_ntp)

        out_key = run_cgi("ssh", "keys=command%3D%22id%22%20ssh-ed25519%20AAAA")
        self.assertIn('"ok":false', out_key)

        out_pw = run_cgi("ssh", "keys=&rootpass=-leadingdash")
        self.assertIn('"ok":false', out_pw)

        out_ts = run_cgi("clock", "cmd=set_utc&utc=not-a-date")
        self.assertIn('"ok":false', out_ts)

        out_mail = run_cgi("health", "cmd=save_alerts&smtp=-badrelay&email=admin@lan.local")
        self.assertIn('"ok":false', out_mail)

        # Reject invalid MiniDLNA dir, LCD device, and Download Manager URL
        out_dlna = run_cgi("minidlna", "cmd=save&enable=1&name=NAS&dir=%2Fetc%2Fpasswd")
        self.assertIn('"ok":false', out_dlna)
        out_dlna_trav = run_cgi("minidlna", "cmd=save&enable=1&name=NAS&dir=%2Fsrv%2F..%2Fetc")
        self.assertIn('"ok":false', out_dlna_trav)

        out_lcd = run_cgi("lcd", "cmd=save&mode=serial&dev=%2Fdev%2Fsda&baud=9600&driver=hd44780&size=16x2")
        self.assertIn('"ok":false', out_lcd)

        out_dl = run_cgi("downloads", "cmd=add&url=file%3A%2F%2F%2Fetc%2Fshadow")
        self.assertIn('"ok":false', out_dl)


if __name__ == "__main__":
    unittest.main()
