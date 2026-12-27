#!/usr/bin/env python3
"""Unit tests for tools/mkfw.py and tools/mkusb.py."""

import io
import json
import os
import pathlib
import subprocess
import sys
import tarfile
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import bump_release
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

            # Invalid hashes (missing crypt prefix, ':', newline, non-crypt chars, too short) must be rejected
            for invalid in ("bad:hash", "bad\nhash", "", "plainpassword123", "$6$short", "$6$bad!char$abcdefghijklmnop"):
                bad = subprocess.run(
                    [str(script), "set-hash", invalid],
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
                self.assertNotEqual(bad.returncode, 0, f"Expected rejection for hash {invalid!r}")
            self.assertEqual(shadow.read_text(encoding="utf-8").splitlines()[0], f"root:{test_hash}:0:0:99999:7:::")

    def test_api_cgi_input_filtering(self):
        cgi = REPO / "webui/cgi-bin/api.cgi"

        def run_cgi(action: str, body: str, method: str = "POST", extra_env: dict[str, str] | None = None) -> str:
            env = dict(
                os.environ,
                REQUEST_METHOD=method,
                QUERY_STRING=f"action={action}",
                CONTENT_LENGTH=str(len(body.encode("utf-8"))),
            )
            if extra_env:
                env.update(extra_env)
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

        # Reject GET on state-mutating actions (blocks <img>/link CSRF)
        for mut_act in ("ssh", "network", "features", "power", "wizard_complete"):
            out_get = run_cgi(mut_act, "", method="GET")
            self.assertIn('"ok":false', out_get, f"GET must be rejected for {mut_act}")

        # Reject cross-origin / cross-site browser POSTs (CSRF defense)
        out_csrf_origin = run_cgi(
            "power", "cmd=fan_toggle",
            extra_env={"HTTP_HOST": "nas200.local", "HTTP_ORIGIN": "https://evil.example"},
        )
        self.assertIn('"ok":false', out_csrf_origin)
        out_csrf_null = run_cgi(
            "power", "cmd=fan_toggle",
            extra_env={"HTTP_HOST": "nas200.local", "HTTP_ORIGIN": "null"},
        )
        self.assertIn('"ok":false', out_csrf_null)
        out_csrf_sfs = run_cgi(
            "power", "cmd=fan_toggle",
            extra_env={"HTTP_SEC_FETCH_SITE": "cross-site"},
        )
        self.assertIn('"ok":false', out_csrf_sfs)
        out_csrf_ref = run_cgi(
            "power", "cmd=fan_toggle",
            extra_env={"HTTP_HOST": "nas200.local", "HTTP_REFERER": "http://evil.example/page"},
        )
        self.assertIn('"ok":false', out_csrf_ref)
        out_csrf_ref_nohost = run_cgi(
            "power", "cmd=fan_toggle",
            extra_env={"HTTP_HOST": "", "HTTP_REFERER": "http://evil.example/page"},
        )
        self.assertIn('"ok":false', out_csrf_ref_nohost)

        # Reject invalid hostname, multiline/octal/0.0.0.0 IPv4, non-contiguous netmask, NTP option injection, SSH command=/bad base64, and leading '-' password
        out_host = run_cgi("network", "hostname=-badhost&mode=dhcp")
        self.assertIn("X-Content-Type-Options: nosniff", out_host)
        self.assertIn('"ok":false', out_host)

        out_ml_ip = run_cgi("network", "hostname=nas200&mode=static&ipaddr=192.168.1.10%0A192.168.1.11")
        self.assertIn('"ok":false', out_ml_ip)

        out_octal_ip = run_cgi("network", "hostname=nas200&mode=static&ipaddr=010.0.0.1")
        self.assertIn('"ok":false', out_octal_ip)

        out_zero_ip = run_cgi("network", "hostname=nas200&mode=static&ipaddr=0.0.0.0")
        self.assertIn('"ok":false', out_zero_ip)

        out_bad_mask = run_cgi("network", "hostname=nas200&mode=static&ipaddr=192.168.1.200&netmask=255.0.255.0")
        self.assertIn('"ok":false', out_bad_mask)

        out_bad_host_hdr = run_cgi(
            "power", "cmd=fan_toggle",
            extra_env={"HTTP_HOST": "nas200.local/evil"},
        )
        self.assertIn('"ok":false', out_bad_host_hdr)
        out_wild_host_hdr = run_cgi(
            "power", "cmd=fan_toggle",
            extra_env={"HTTP_HOST": "*"},
        )
        self.assertIn('"ok":false', out_wild_host_hdr)

        out_ntp = run_cgi("network", "hostname=nas200&mode=dhcp&ntp=-evil.flag")
        self.assertIn('"ok":false', out_ntp)
        out_ntp_lbl = run_cgi("network", "hostname=nas200&mode=dhcp&ntp=pool.-bad.org")
        self.assertIn('"ok":false', out_ntp_lbl)

        out_key = run_cgi("ssh", "keys=command%3D%22id%22%20ssh-ed25519%20AAAA")
        self.assertIn('"ok":false', out_key)

        out_key_bad = run_cgi("ssh", "keys=ssh-ed25519%20not!valid!base64")
        self.assertIn('"ok":false', out_key_bad)

        out_key_short = run_cgi("ssh", "keys=ssh-ed25519%20AAAA")
        self.assertIn('"ok":false', out_key_short)

        out_pw = run_cgi("ssh", "keys=&rootpass=-leadingdash")
        self.assertIn('"ok":false', out_pw)

        out_ts = run_cgi("clock", "cmd=set_utc&utc=not-a-date")
        self.assertIn('"ok":false', out_ts)

        out_ts_bad_cal = run_cgi("clock", "cmd=set_utc&utc=2026-19-40+29%3A00%3A00")
        self.assertIn('"ok":false', out_ts_bad_cal)

        out_ts_ml = run_cgi("clock", "cmd=set_utc&utc=2026-01-01+00%3A00%3A00%0Aevil")
        self.assertIn('"ok":false', out_ts_ml)

        out_mail = run_cgi("health", "cmd=save_alerts&smtp=-badrelay&email=admin@lan.local")
        self.assertIn('"ok":false', out_mail)

        out_mail_bad = run_cgi("health", "cmd=save_alerts&smtp=mail.lan&email=a..b@lan.local&from=nas200@local")
        self.assertIn('"ok":false', out_mail_bad)

        # Verify media.cgi blocks invalid paths (traversal, leading dash, shell metachars, dotfiles, NUL, trailing slash, non-GET/HEAD)
        media_cgi = REPO / "webui/cgi-bin/media.cgi"
        for bad_path in ("../etc/passwd", "-bad.mp3", "a;id.mp3", "/etc/passwd", ".hidden.mp3", "sub/.secret.mp3", "sub/", "a%00b.mp3"):
            p_m = subprocess.run(
                [str(media_cgi)],
                env=dict(os.environ, QUERY_STRING=f"kind=audio&path={bad_path}"),
                stdout=subprocess.PIPE,
                text=True,
                check=True,
            )
            self.assertIn("Status: 400", p_m.stdout, f"media.cgi must reject {bad_path}")
            self.assertIn("X-Content-Type-Options: nosniff", p_m.stdout)
            self.assertIn("X-Frame-Options: DENY", p_m.stdout)

        p_m_post = subprocess.run(
            [str(media_cgi)],
            env=dict(os.environ, REQUEST_METHOD="POST", QUERY_STRING="kind=audio&path=track.mp3"),
            stdout=subprocess.PIPE,
            text=True,
            check=True,
        )
        self.assertIn("Status: 405", p_m_post.stdout)

        # Verify diag includes CSP header
        out_diag = run_cgi("diag", "", method="GET")
        self.assertIn("Content-Security-Policy: default-src 'none'", out_diag)

        # Verify features rejects hidden dot-directories like /srv/data/.minidlna
        out_feat_dot = run_cgi("features", "photos=1&photos_dir=%2Fsrv%2Fdata%2F.minidlna&audio_dir=%2Fsrv%2Fdata%2Fmusic")
        self.assertIn('"ok":false', out_feat_dot)

        # Verify is_valid_email accepts private-LAN default nas200@local while rejecting malformed addresses
        email_check = subprocess.run(
            [
                "sh",
                "-c",
                f'eval "$(sed -n \'/^is_valid_email()/,/^}}/p\' {cgi})"; '
                'is_valid_email "nas200@local" && is_valid_email "admin@lan.local" && '
                '! is_valid_email "-bad@local" && ! is_valid_email "a..b@local" && ! is_valid_email "a@b@c"',
            ],
            check=False,
        )
        self.assertEqual(email_check.returncode, 0)

        # Reject invalid MiniDLNA dir, LCD device, Download URL, and features dirs (and confirm opt-in gating)
        out_feat_bad = run_cgi("features", "photos=1&photos_dir=%2Fetc%2Fpasswd&audio_dir=%2Fsrv%2Fdata%2Fmusic")
        self.assertIn('"ok":false', out_feat_bad)
        out_feat_trav = run_cgi("features", "audio=1&photos_dir=%2Fsrv%2Fdata%2Fphotos&audio_dir=%2Fsrv%2F..%2Fetc")
        self.assertIn('"ok":false', out_feat_trav)

        out_dlna = run_cgi("minidlna", "cmd=save&enable=1&name=NAS&dir=%2Fetc%2Fpasswd")
        self.assertIn('"ok":false', out_dlna)
        out_lcd = run_cgi("lcd", "cmd=save&mode=serial&dev=%2Fdev%2Fsda&baud=9600&driver=hd44780&size=16x2")
        self.assertIn('"ok":false', out_lcd)
        out_dl = run_cgi("downloads", "cmd=add&url=file%3A%2F%2F%2Fetc%2Fshadow")
        self.assertIn('"ok":false', out_dl)
        out_media = run_cgi("media", "kind=photo&cmd=delete&path=..%2Fetc%2Fshadow")
        self.assertIn('"ok":false', out_media)

    def test_nas200_stream_range_and_security(self):
        src_dir = REPO / "buildroot/package/nas200-tools/src"
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = pathlib.Path(tmpdir)
            bin_path = tmp / "nas200-stream"
            subprocess.run(
                ["gcc", "-Os", "-Wall", "-Wextra", "-Werror", "-o", str(bin_path), str(src_dir / "nas200-stream.c")],
                check=True,
            )
            media_root = tmp / "music"
            media_root.mkdir()
            mp3 = media_root / "track.mp3"
            payload = b"ID3" + bytes(range(61))
            mp3.write_bytes(payload)
            svg = media_root / "evil.svg"
            svg.write_text("<svg><script>alert(1)</script></svg>", encoding="utf-8")
            secret = tmp / "secret.mp3"
            secret.write_bytes(b"SECRET")
            escape_link = media_root / "escape.mp3"
            escape_link.symlink_to(secret)

            # 1. Full 200 stream + HEAD request
            p_full = subprocess.run(
                [str(bin_path), "audio", str(media_root), "track.mp3"],
                stdout=subprocess.PIPE,
                check=True,
            )
            hdr, body = p_full.stdout.split(b"\r\n\r\n", 1)
            self.assertIn(b"Content-Type: audio/mpeg", hdr)
            self.assertIn(b"Accept-Ranges: bytes", hdr)
            self.assertIn(b"X-Frame-Options: DENY", hdr)
            self.assertIn(b"Referrer-Policy: no-referrer", hdr)
            self.assertEqual(body, payload)

            p_head = subprocess.run(
                [str(bin_path), "audio", str(media_root), "track.mp3"],
                env=dict(os.environ, REQUEST_METHOD="HEAD"),
                stdout=subprocess.PIPE,
                check=True,
            )
            hdr_h, body_h = p_head.stdout.split(b"\r\n\r\n", 1)
            self.assertIn(b"Content-Length: 64", hdr_h)
            self.assertEqual(body_h, b"")

            # 2. HTTP 206 Partial Content range seek
            env_range = dict(os.environ, HTTP_RANGE="bytes=3-12")
            p_rng = subprocess.run(
                [str(bin_path), "audio", str(media_root), "track.mp3"],
                env=env_range,
                stdout=subprocess.PIPE,
                check=True,
            )
            hdr_r, body_r = p_rng.stdout.split(b"\r\n\r\n", 1)
            self.assertIn(b"Status: 206 Partial Content", hdr_r)
            self.assertIn(b"Content-Range: bytes 3-12/64", hdr_r)
            self.assertEqual(body_r, payload[3:13])

            # 3. Reject unsupported SVG, ../ traversal, leading /, dotfiles, symlink escape, malformed ranges, and FIFOs
            p_svg = subprocess.run([str(bin_path), "photo", str(media_root), "evil.svg"], stdout=subprocess.PIPE, check=True)
            self.assertIn(b"Status: 415", p_svg.stdout)
            for bad_rel in ("../secret.mp3", "/track.mp3", ".hidden.mp3", "sub/.secret.mp3", "-track.mp3"):
                p_bad_rel = subprocess.run([str(bin_path), "audio", str(media_root), bad_rel], stdout=subprocess.PIPE, check=True)
                self.assertIn(b"Status: 400", p_bad_rel.stdout, f"Expected 400 for {bad_rel}")
            p_sym = subprocess.run([str(bin_path), "audio", str(media_root), "escape.mp3"], stdout=subprocess.PIPE, check=True)
            self.assertIn(b"Status: 403", p_sym.stdout)

            for bad_range in ("bytes=+0-5", "bytes= 0-5", "bytes=999-1000", "bytes=-0"):
                p_bad = subprocess.run(
                    [str(bin_path), "audio", str(media_root), "track.mp3"],
                    env=dict(os.environ, HTTP_RANGE=bad_range),
                    stdout=subprocess.PIPE,
                    check=True,
                )
                self.assertIn(b"Status: 416", p_bad.stdout, f"Expected 416 for {bad_range}")
                self.assertIn(b"X-Content-Type-Options: nosniff", p_bad.stdout)

            fifo_path = media_root / "hang.mp3"
            os.mkfifo(fifo_path)
            p_fifo = subprocess.run(
                [str(bin_path), "audio", str(media_root), "hang.mp3"],
                stdout=subprocess.PIPE,
                timeout=3,
                check=True,
            )
            self.assertIn(b"Status: 404", p_fifo.stdout)

    def test_version_validation_and_ota_tarslip_rejection(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = pathlib.Path(tmpdir)
            rootfs = tmp / "rootfs.squashfs"
            rootfs.write_bytes(b"hsqs" + b"\x00" * 4092)
            kernel = tmp / "bzImage"
            kernel.write_bytes(b"K" * 4096)

            for bad_ver in ("1.0;id", "-0.5", "0.5\nEVIL", ""):
                with self.assertRaises(ValueError):
                    mkusb.build_usb_ota_bundle(rootfs, bad_ver, tmp / "bad.tar.gz")
                with self.assertRaises(ValueError):
                    mkfw.pack_flash_ota(kernel, rootfs, bad_ver, tmp / "badf.tar.gz")

            # Verify nas200-update verify_tar_members rejects Tar-Slip, symlink entries, and duplicate entries
            update_script = REPO / "buildroot/board/nas200/overlay-common/usr/sbin/nas200-update"

            def run_tar_check(tgz_path: pathlib.Path) -> subprocess.CompletedProcess:
                return subprocess.run(
                    [
                        "sh",
                        "-c",
                        f'eval "$(sed -n \'/^verify_tar_members()/,/^}}/p\' {update_script})"; verify_tar_members "{tgz_path}" manifest.json rootfs.squashfs',
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )

            slip_tgz = tmp / "tarslip.tar.gz"
            with tarfile.open(slip_tgz, "w:gz") as tf:
                for name, data in [("../pwn.txt", b"evil"), ("manifest.json", b"{}")]:
                    info = tarfile.TarInfo(name=name)
                    info.size = len(data)
                    tf.addfile(info, io.BytesIO(data))
            check = run_tar_check(slip_tgz)
            self.assertNotEqual(check.returncode, 0)
            self.assertIn("unsafe archive entry", check.stderr)

            sym_tgz = tmp / "symlink.tar.gz"
            with tarfile.open(sym_tgz, "w:gz") as tf:
                sinfo = tarfile.TarInfo(name="manifest.json")
                sinfo.type = tarfile.SYMTYPE
                sinfo.linkname = "/etc/shadow"
                tf.addfile(sinfo)
            check_sym = run_tar_check(sym_tgz)
            self.assertNotEqual(check_sym.returncode, 0)
            self.assertIn("non-regular archive entry", check_sym.stderr)

            dup_tgz = tmp / "dup.tar.gz"
            with tarfile.open(dup_tgz, "w:gz") as tf:
                for _ in range(2):
                    info = tarfile.TarInfo(name="manifest.json")
                    info.size = 2
                    tf.addfile(info, io.BytesIO(b"{}"))
            check_dup = run_tar_check(dup_tgz)
            self.assertNotEqual(check_dup.returncode, 0)
            self.assertIn("duplicate archive entry", check_dup.stderr)

    def test_webui_has_no_unsafe_dom_sinks(self):
        html = (REPO / "webui/index.html").read_text(encoding="utf-8")
        for forbidden in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function", "javascript:"):
            self.assertNotIn(forbidden, html, f"Forbidden unsafe DOM sink {forbidden!r} found in webui/index.html")

    def test_bump_release_increments_and_updates_docs(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = pathlib.Path(tmpdir)
            (tmp / "VERSION").write_text("0.5.2\n", encoding="utf-8")
            (tmp / "README.md").write_text("# Default version is read from VERSION (currently 0.5.2)\n", encoding="utf-8")
            (tmp / "CHANGELOG.md").write_text("# Changelog\n\n---\n\n## [0.5.2] (Beta) — 2026-12-25\n\n- Old\n", encoding="utf-8")

            self.assertEqual(bump_release.bump_release(tmp, dry_run=True), "0.5.3")
            self.assertEqual((tmp / "VERSION").read_text(encoding="utf-8").strip(), "0.5.2")

            new_v = bump_release.bump_release(tmp, notes=["Test change A", "Test change B"])
            self.assertEqual(new_v, "0.5.3")
            self.assertEqual((tmp / "VERSION").read_text(encoding="utf-8").strip(), "0.5.3")
            self.assertIn("(currently 0.5.3)", (tmp / "README.md").read_text(encoding="utf-8"))
            cl = (tmp / "CHANGELOG.md").read_text(encoding="utf-8")
            self.assertIn("## [0.5.3] (Beta)", cl)
            self.assertIn("- Test change A", cl)
            self.assertLess(cl.index("## [0.5.3]"), cl.index("## [0.5.2]"))

            minor_v = bump_release.bump_release(tmp, part="minor", notes=["Minor feature"])
            self.assertEqual(minor_v, "0.6.0")


if __name__ == "__main__":
    unittest.main()
