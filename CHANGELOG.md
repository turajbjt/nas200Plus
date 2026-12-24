# Changelog

All notable changes to **NAS200+** are documented in this file. The current release version is tracked in [`VERSION`](VERSION).

---

## [0.3.0] (Beta) — 2026-12-24

### Added
- **Headless Download Manager (`nas200-dl`)**: Overnight background HTTP/HTTPS downloader (`curl` + `mbedTLS` + CA certificates) with resume (`-C -`), optional KB/s rate limiting, and Web UI management, writing directly to `/srv/data/downloads`.
- **Lightweight Media Streaming (MiniDLNA / ReadyMedia)**: Opt-in UPnP-AV/DLNA media server on port `8200` with metadata-only slim FFmpeg (`--disable-asm`, zero transcoding), SATA-backed SQLite index (`/srv/data/.minidlna`), and Web UI enable/rescan controls.
- **System Telemetry (`nas200-telemetry`)**: Zero-daemon 120-sample CSV ring buffer (CPU %, RAM %, Swap %, `eth0` RX/TX KB/s) with pure-JS inline SVG charts and optional 5-second live polling in the Web UI.
- **USB Hardware Expansion**: Modular USB-to-serial kernel drivers (`usbserial`, `ftdi_sio`, `cp210x`, `ch341`, `pl2303`, `cdc-acm`), BusyBox `lsusb`/`stty`, `mdev.conf` hotplug dispatcher (`nas200-usb-hook`), and `/cfg/config/usb-hook.sh` user expansion hook.
- **Character LCD Support (`LCDproc` + `nas200-lcdd`, `S54lcd`)**: Opt-in direct USB-serial and `LCDproc` (`hd44780`, `CFontz`, `CFontzPacket`, `MtxOrb`, `text`) display of live IP, boot slot, CPU/RAM, RAID status, and drive temperatures.
- **Documentation**: Added comprehensive [docs/WEBUI.md](docs/WEBUI.md), [docs/CLI.md](docs/CLI.md), centralized `VERSION` file, and `CHANGELOG.md`.

### Fixed
- Fixed `Makefile` `rebuild-kernel` target to cleanly remove `linux-[0-9]*` build dirs instead of re-applying patches onto an already-patched tree.
- Removed duplicate stock BusyBox `S50crond` in `post-build.sh`.
- Fixed BusyBox `sed` literal `?` handling (`[?]`) in `nas200-dl` filename sanitization.

---

## [0.2.0] (Beta) — 2026-12-24

### Added
- **Physical NAS200 Kernel Platform Patch (`0001-x86-rdc321x-linksys-nas200-platform.patch`)**: RedBoot `0x0201` `boot_params` sanitization & `INIT_SIZE` fallback in `head_32.S`, `CONFIG_X86_RDC321X` -> `M486SX`, and `arch/x86/platform/nas200/nas200.c` (PCI IRQ routing, 4-partition NOR flash with read-only RedBoot, `leds-gpio`, bit-banged I²C Seiko S-35390A RTC, IRQ buttons, hardware `pm_power_off`).
- **Native C Hardware Daemons (`nas200-tools`)**: `nas200-ctl`, `nas200-buttond`, `nas200-fand` (smart fan & disk LEDs), and `nas200-mdnsd` (`<hostname>.local` mDNS responder).
- **Performance, Security & Operations**: i486SX-tuned `dropbear-localoptions.h` (`Curve25519` + `ChaCha20-Poly1305`), Dropbear `-j -k -I 1800`, 16 MiB ZRAM swap, hardened `sysctl.conf`, RFC1918 Web UI IP ACL, boot-order NTP step-sync (`nas200-ntp` + DHCP option 42 + RTC writeback), periodic RAID/SMART/temp health monitor (`nas200-health` + LAN SMTP alerts), opt-in kernel NFSv3 (`S51nfsd`) & `rsyncd` (`S52rsyncd`), plus `sgdisk`, `dosfstools`, `htop`, `iftop`, `ncdu`, and `iperf3` on the USB OS.
- **Hardened Web UI & CI**: Strict server-side input validation & security headers in `api.cgi`, DOM-safe rendering (zero `innerHTML`), modernized `@layer` dark CSS (`style.css`), RAID detail/scrub/spindown, manual UTC clock, live logs & sanitized diagnostic bundle download, Dockerized QEMU fallback in `Makefile`, and `.github/workflows/ci.yml`.

### Fixed
- Removed nonexistent `overlay-usb` entry from `nas200_usb_defconfig` (fixed clean-clone builds).
- Added `nas200-passwd` to update `/run/shadow` in-place on read-only SquashFS rootfs (fixing silent `chpasswd` `EROFS` failures).
- Fixed `nas200-storage mount` multi-disk remount indexing, `CONFIG_USB_OHCI_HCD_PCI=m` kernel symbol, `nas200-update` Flash Rescue tmpfs guard & `6,016 KiB` `mtd1` PID-preserving OTA ceiling, and `mkusb.py` seeded `SLOT_B_VERSION`.

---

## [0.1.0] (Beta) — 2026-12-23

### Added
- Initial Tier 3 NAS200+ firmware: Linux 6.12 LTS + Buildroot 2026.02.3 LTS (`i486-linux-musl`), Flash Rescue (`mtd0` + `mtd1`, read-only `mtd3` RedBoot) + USB A/B OS (`NAS200_CFG`, `NAS200_SWAP`, `NAS200_ROOTA`/`B`) with 2-try automatic rollback, Dropbear SSH/SFTP, minimal HTTP Web UI, native Python packers (`tools/mkfw.py`, `tools/mkusb.py`), unit tests, and 5-stage QEMU i486/32 MB verification harness.
