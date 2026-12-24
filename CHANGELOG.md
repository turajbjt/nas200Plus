# Changelog

All notable changes to **NAS200+** are documented in this file. The current release version is tracked in [`VERSION`](VERSION).

---

## [0.5.0] (Beta) — 2026-12-24

### Added
- **5-Step First-Time Setup Wizard**:
  - Native accessible `<dialog>` wizard in the Web UI that automatically opens on fresh installs (until `/cfg/config/setup.done` is written via `action=wizard_complete`) and can be re-opened anytime via the header **Setup Wizard** button.
  - Guides new users step-by-step through **1. Security & Access** (root SSH password, SSH Ed25519 keys, deferred Web Admin password change applied on Finish so mid-wizard auth isn't interrupted), **2. Network & Clock** (hostname, DHCP/Static IP, NTP, one-click Browser UTC sync), **3. Storage & SATA Drives** (live drive/mount inspection + Scan & Mount), **4. Optional Apps & Features** (all opt-in, OFF by default), and **5. Review & Finish** (with optional Reboot).

---

## [0.4.0] (Beta) — 2026-12-24

### Added
- **Unified Runtime & Build-Time Opt-In Architecture**:
  - Added `nas200-features` (`/cfg/config/features.conf`) and an **Optional Features & Apps** panel in the Web UI. All advanced features (`photos`, `audio`, `downloads`, `minidlna`, `telemetry`, `usb_lcd`, `nfsd`, `rsyncd`) now default to **OFF** (`0`) on boot so idle RAM/CPU usage stays minimal until explicitly enabled.
  - Added build-time `Makefile` feature toggles (`MINIMAL=1` or individual `WITH_DOWNLOADS=0`, `WITH_MINIDLNA=0`, `WITH_LCDPROC=0`, `WITH_NFSD=0`, `WITH_MONITORING=0`) to omit unused packages from the USB SquashFS image altogether.
- **Web Photo Manager & Viewer (`FEATURE_PHOTOS`)**:
  - Folder browsing with breadcrumbs, subfolder creation, multi-file photo uploads streamed directly to SATA (`/srv/data/photos`), lazy-loaded thumbnail grid, native `<dialog>` lightbox modal with Prev/Next/Download/Delete, and strict raster-only extension allowlisting (blocking `.svg`/HTML XSS).
- **Web Audio Streamer (`FEATURE_AUDIO`)**:
  - Folder browsing, uploads, and native HTML5 `<audio>` streaming directly from SATA (`/srv/data/music`) for MP3, OGG, FLAC, WAV, M4A, AAC, and Opus with Play Folder, Prev/Next, Shuffle, Loop, and full seek/scrub support.
- **High-Efficiency C Media Streamer (`nas200-stream`) + `media.cgi`**:
  - Zero-dependency C helper in `nas200-tools` with fixed 32 KiB streaming buffer, `realpath()` containment (blocking `../` traversal and symlink escapes), and HTTP **`206 Partial Content`** byte-range support.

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
