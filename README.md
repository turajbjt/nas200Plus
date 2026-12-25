# NAS200+ — Modernized Firmware for the Linksys NAS200 **(BETA)**

> [!WARNING]
> **STATUS: BETA — USE AT YOUR OWN RISK**
>
> This project is currently in **BETA**. While the Linux 6.12 LTS kernel, Buildroot 2026.02 LTS images, SSH/SCP/SFTP stack, minimal Web UI, atomic USB A/B OTA updates, automatic rollback, and Flash Rescue fallback are all verified end-to-end under **`qemu-system-i386 -cpu 486 -m 32`**, **real physical Linksys NAS200 hardware bring-up and long-term soak testing are still in progress.**
>
> Before flashing any physical NAS200:
> - **Have a 3.3V USB-to-TTL serial adapter (`38400 8N1`) on hand** and test **RAM-booting `bzImage` via RedBoot TFTP first** ([docs/RECOVERY.md](docs/RECOVERY.md)) before writing anything to internal NOR flash.
> - **Back up all data** from your SATA drives first — never test beta firmware on drives holding your only copy of important data.
> - **Private trusted LAN/VLAN only:** the minimal Web UI runs over plain HTTP (Basic Auth) with no TLS and must **never** be exposed directly to the public internet.
> - **No warranty:** this software is provided **AS-IS** under the GPL-2.0 license; you are solely responsible for any hardware or data loss.

**NAS200+** is a clean, reproducible **Linux 6.12 LTS + Buildroot 2026.02 LTS** firmware and atomic A/B update system designed to bring legacy **Linksys NAS200** devices (RDC R3210 i486SX, 32 MB RAM, 8 MB NOR flash, dual SATA bays) back into reliable private-network production use.

All legacy 2006–2008 bloat and insecure daemons (Samba 3.0, bftpd, TwonkyMedia, UPnP, `lld2d`, `inetd`, proprietary Linksys CGI binaries) are stripped out and replaced with a minimal, modern **SSH / SCP / SFTP** storage appliance with an ultra-lightweight HTTP admin UI.

---

## Download Prebuilt Firmware (Ready to Flash)

> **[Download Latest Release (GitHub Releases)](https://github.com/turajbjt/nas200Plus/releases/latest)** — Prebuilt, SHA-256 checksummed, and QEMU i486/32 MB verified images are published automatically for every release.

| File | What It's For |
| :--- | :--- |
| **`nas200-factory-v<VER>.bin`** (8.0 MiB) | **First-time install** from stock Linksys NAS200 firmware (upload via stock Web UI *Administration → Firmware Upgrade* or RedBoot). |
| **`nas200-usb-disk-v<VER>.img.xz`** (~20–35 MiB) | **First-time install** — flash to a `>= 1 GB` USB drive with Raspberry Pi Imager, Balena Etcher, or `xzcat ... \| sudo dd`. |
| **`nas200-usb-ota-v<VER>.tar.gz`** (~18 MiB) | **Upgrade existing NAS200+** — upload in the NAS200+ Web UI under **Firmware Update (Atomic A/B)** and reboot. |
| **`nas200-flash-ota-v<VER>.tar.gz`** (~4.6 MiB) | **Optional** — updates internal Flash Rescue (`mtd0` + `mtd1` only; never touches RedBoot `mtd3`). |
| **`SHA256SUMS.txt`** | Verify download integrity before flashing (`sha256sum -c --ignore-missing SHA256SUMS.txt`). |

### Quick Install Summary
1. **Write the USB drive:** Flash `nas200-usb-disk-v<VER>.img.xz` to a `>= 1 GB` USB drive using **Raspberry Pi Imager** / **Balena Etcher** (Windows/macOS/Linux) or `xzcat nas200-usb-disk-v<VER>.img.xz | sudo dd of=/dev/sdX bs=4M status=progress conv=fsync`.
2. **Flash internal rescue image (once):** Upload `nas200-factory-v<VER>.bin` via the stock Linksys NAS200 Web UI (**Administration → Firmware Upgrade**) — or test RAM-boot via RedBoot first ([docs/RECOVERY.md](docs/RECOVERY.md)).
3. **Boot & set up:** Plug the USB drive into a rear USB port, power on, open **`http://nas200.local/`** (fallback `http://192.168.1.200/`), sign in with **`admin` / `nas200`**, and complete the built-in **5-Step Setup Wizard**.

For full step-by-step instructions (Windows, macOS, Linux, checksum verification, and Atomic A/B upgrades), see **[docs/INSTALL.md](docs/INSTALL.md)**.

---

## Key Features

* **Modern LTS Kernel & Platform Support on 486SX Silicon:** **Linux 6.12 LTS** with native `CONFIG_M486SX`, `CONFIG_MATH_EMULATION`, `CONFIG_X86_RDC321X`, RedBoot `0x0201` legacy boot-protocol fixup (`head_32.S`), `arch/x86/platform/nas200` (PCI IRQ routing, 4-partition NOR flash with read-only RedBoot, `leds-gpio` front-panel LEDs/fan/buzzer, IRQ button inputs, Seiko S-35390A I²C RTC, hardware `pm_power_off`), `CONFIG_R6040`, `CONFIG_RDC321X_WDT`, and 16 MiB ZRAM swap.
* **Tier 3 Architecture (Immutable Flash Rescue + USB A/B OS):**
  * **Internal 8 MB NOR Flash** holds a read-only **Flash Rescue / Bootstrap OS** (SquashFS-XZ). Once flashed, internal NOR flash rarely needs writing again. **`mtd3` (RedBoot) is mounted read-only in the kernel and never touched by runtime updates.**
  * **External USB Drive (`>= 1 GB`):** Provides **128 MiB persistent Config (`NAS200_CFG`, mounted read-only except during saves)**, **256 MiB Swap (`NAS200_SWAP`)** + **16 MiB ZRAM** to eliminate 32 MB RAM OOMs during `fsck`/`mdadm`, and **dual 256 MiB OS slots (`NAS200_ROOTA` / `NAS200_ROOTB`)** for atomic updates with automatic 2-attempt rollback and hardware watchdog protection.
  * **Automatic Fallback:** If the USB stick is missing or fails to boot, the unit falls back seamlessly to Flash Rescue with SSH/SFTP and the recovery Web UI.
* **2 TB+ SATA Drive, RAID & CLI Diagnostics:** Full GPT (`CONFIG_EFI_PARTITION`, `sgdisk`) + 48-bit LBA via `sata_sil` (SiL3512), `mdadm` (RAID-1 / RAID-0, live `mdadm --detail`, scrub), `ext4`, `XFS`, `FAT32`/`exFAT`, `smartmontools`, `hdparm` spindown, opt-in kernel **NFSv3** & `rsyncd`, plus `htop`, `iftop`, `ncdu`, and `iperf3` on the USB OS.
* **Minimal Attack Surface (Private Network):**
  * **Dropbear** tuned for i486SX (`Ed25519`, `Curve25519`, `ChaCha20-Poly1305`, TCP/agent forwarding disabled `-j -k`, 30-min idle timeout) + **`gesftpserver`** (`/usr/libexec/sftp-server`) + **`rsync`**.
  * **Zero-dependency C hardware daemons (`nas200-tools`):** `nas200-ctl`, `nas200-buttond`, `nas200-fand` (smart fan & disk LEDs), and `nas200-mdnsd` (`<hostname>.local` mDNS responder).
  * **Reliable NTP & Health Monitoring:** Boot-order NTP step-sync with DHCP option 42, build-epoch floor, Seiko RTC writeback, 15-min cron watchdog, periodic RAID/SMART/temperature/capacity health monitor with optional LAN SMTP alerts, and hardened `sysctl.conf` tuning.
  * **Zero-framework HTTP Web UI** (BusyBox `httpd`, RFC1918 private-LAN IP ACL, Basic Auth, strict server-side input validation, DOM-safe rendering) for system/RAM/swap/slot status, SMART/RAID detail & scrub/spindown, network & SSH key/password management, manual UTC clock & NTP sync, SMTP health alerts, live logs & sanitized diagnostic bundle downloads, and SHA-256 verified OTA uploads.
* **Optional Tier 3 USB OS Features (All Runtime Opt-In — OFF by Default, plus Build-Time `MINIMAL=1` / `WITH_*=0`):**
  * **Photo Manager & Viewer (`nas200-media` + `nas200-stream`):** Browse `/srv/data/photos`, create folders, upload/delete photos, lazy-loaded thumbnails, and native `<dialog>` lightbox modal (zero server-side transcoding).
  * **Web Audio Streamer (`nas200-stream`):** Browse `/srv/data/music` and stream MP3/OGG/FLAC/WAV/M4A/Opus directly in your browser with HTML5 `<audio>` seeking (`HTTP 206 Partial Content`), playlist auto-advance, shuffle, and loop.
  * **Headless Download Manager (`nas200-dl`):** Web-UI-invoked overnight background downloader (`curl` + `mbedTLS` + CA certs, resume-capable, optional rate limit) streaming directly to `/srv/data/downloads`.
  * **Lightweight Media Streaming (`MiniDLNA` / ReadyMedia):** Opt-in UPnP-AV/DLNA server on port `8200` (zero transcoding; SQLite cache stored on SATA `/srv/data/.minidlna`, rescan triggered from Web UI).
  * **Real-Time & Historical Telemetry (`nas200-telemetry`):** Zero-bloat 120-sample CSV ring buffer (CPU, RAM, Swap, `eth0` RX/TX KB/s) rendered via pure client-side inline SVG charts with optional live 5s polling.
  * **USB Hardware Expansion & Character LCDs (`LCDproc` + `nas200-lcdd`):** Modular USB-to-serial drivers (`ftdi_sio`, `cp210x`, `ch341`, `pl2303`, `cdc-acm`), `lsusb`, `mdev` hotplug hooks (`/cfg/config/usb-hook.sh`), plus direct USB-serial or `LCDproc` (`hd44780`, `CFontz`, `MtxOrb`) display of live IP, slot, CPU/RAM, RAID sync, and drive temps.
* **Rock-Solid Build & Pre-Hardware CI:**
  * Pinned **Docker + Buildroot 2026.02.3 LTS** (`i486-linux-musl`, GCC 14) build container — zero host drift, no `sudo` hacks.
  * Native Python firmware packer ([tools/mkfw.py](tools/mkfw.py)) with unit tests, GitHub Actions CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)), and strict `mtd0`/`mtd1` bounds checks.
  * Automated **5-stage QEMU test harness** ([tools/qemu_test.sh](tools/qemu_test.sh)) emulating `-cpu 486 -m 32` to verify boot, swap, SATA mount, SSH/SCP/SFTP, Web UI config persistence & filtering, atomic A/B OTA promotion, automatic A/B rollback, and Flash Rescue fallback.

---

## System Architecture

```text
+-----------------------------------------------------------------------+
| Linksys NAS200 (RDC R3210 ~133MHz i486SX, 32 MB RAM, 100Mbps R6040)   |
+-----------------------------------------------------------------------+
| Internal 8 MB NOR Flash (0xff800000)                                  |
|  mtd0 (1.75 MiB): Linux 6.12 LTS bzImage (XZ, 1.62 MiB)               |
|  mtd1 (6.00 MiB): Flash Rescue SquashFS-XZ (2.62 MiB, PID-1 preinit)  |
|  mtd2 ( 128 KiB): Reserved Config                                     |
|  mtd3 ( 128 KiB): Stock RedBoot [READ-ONLY] + Factory MAC @ 0x1f9f0   |
+----------------------------+------------------------------------------+
                             | pivot_root (or fallback to Flash Rescue)
                             v
+-----------------------------------------------------------------------+
| External USB 2.0 OS Drive (GPT, >= 1 GB)                              |
|  p1 NAS200_CFG   (128 MiB ext4, RO idle): bootstate, SSH keys, net    |
|  p2 NAS200_SWAP  (256 MiB swap): prevents OOM on 32 MB RAM            |
|  p3 NAS200_ROOTA (256 MiB SquashFS-XZ): Production OS Slot A          |
|  p4 NAS200_ROOTB (256 MiB SquashFS-XZ): Production OS Slot B          |
+-----------------------------------------------------------------------+
| Internal 2x SATA Bays (SiL3512, GPT >2 TB)                            |
|  /dev/sda + /dev/sdb -> MD RAID-1 (/dev/md0) or JBOD -> /srv/data     |
+-----------------------------------------------------------------------+
```

### Realistic Hardware Expectations
* **RAM Footprint:** ~7–10 MB used at idle out of 26 MB usable RAM (~16 MB free) plus 256 MiB USB swap.
* **Encrypted Transfer Speed:** The ~133 MHz FPU-less 486 CPU limits SSH/SFTP throughput to roughly **0.5–2 MB/s** (use Ed25519 keys; avoid RSA-4096 handshakes). Ideal for backups, archive syncs, and private-LAN file drops.
* **Network Exposure:** Intended strictly for a **trusted private LAN/VLAN** (the minimal Web UI uses plain HTTP with Basic Auth to avoid TLS overhead on the 486).

---

## Quick Start: Build & Verify

### Prerequisites
* Linux host with **Docker**, **Python 3**, `sfdisk`, `mke2fs`, `mkswap`
* Optional (for automated pre-hardware testing): `qemu-system-i386`, `curl`, `openssh-client`

### 1. Build the Reproducible Container & Firmware Images
```bash
# Build the pinned Buildroot 2026.02.3 LTS Docker image (once)
make docker

# Build both Flash Rescue (.bin + flash OTA) and Tier 3 USB A/B OS (.img + USB OTA)
# Default version is read from VERSION (currently 0.5.3)
make all

# Optional: also compress USB image (.img.xz) and write SHA256SUMS.txt for publishing
make release-bundle

# Optional: build a lean USB OS omitting heavy optional packages at compile time
# make usb MINIMAL=1
# make usb WITH_MINIDLNA=0 WITH_LCDPROC=0 WITH_NFSD=0
```
*(First cold build compiles the `i486-musl` toolchain and Linux 6.12 LTS kernel; subsequent builds reuse `dl/` and `.ccache/` and finish in seconds to a few minutes.)*

### 2. Run Automated Unit & QEMU i486/32MB End-to-End Tests
```bash
make test-unit   # Verifies factory .bin PID/MD5 packing, bounds, and GPT USB image layout
make test-qemu   # Boots Linux 6.12 in QEMU (-cpu 486 -m 32) and tests all 5 Tier 3 stages
```

### Build Outputs (`out/release/`)
| File | Size | Description |
| :--- | :--- | :--- |
| `nas200-factory-v<VER>.bin` | 8.0 MiB | Byte-exact Linksys/SerComm image (verified PID + MD5) |
| `nas200-flash-ota-v<VER>.tar.gz` | ~4.2 MiB | Safe runtime Flash Rescue updater (`mtd0` + `mtd1` only) |
| `nas200-usb-disk-v<VER>.img` | 899 MiB | Ready-to-`dd` GPT USB OS disk image (Config + Swap + Slot A/B) |
| `nas200-usb-ota-v<VER>.tar.gz` | ~8.0 MiB | Atomic USB A/B OTA bundle (+ `.sha256`) |

---

## Deploying to Physical NAS200 Hardware

> **Safety First:** Before flashing a new kernel onto a physical NAS200 for the first time, attach a **3.3V USB-to-TTL serial adapter** (**38400 8N1**) to one bench unit and test RAM-booting `bzImage` via RedBoot TFTP first. See [docs/RECOVERY.md](docs/RECOVERY.md) for the exact step-by-step procedure.

### 1. Prepare the Tier 3 USB OS Drive
Use a reliable USB 2.0/3.0 flash drive (`>= 1 GB`, industrial/high-endurance recommended):
```bash
# If using the prebuilt .img.xz from GitHub Releases:
xzcat nas200-usb-disk-v<VER>.img.xz | sudo dd of=/dev/sdX bs=4M status=progress conv=fsync

# Or if using a locally built uncompressed .img from out/release/:
# Replace /dev/sdX with your USB drive (verify with lsblk first!)
sudo dd if=out/release/nas200-usb-disk-v<VER>.img of=/dev/sdX bs=4M status=progress conv=fsync
```
*(Optional: pre-seed your SSH public key directly when generating the USB image via `python3 tools/mkusb.py disk --rootfs out/usb/images/rootfs.squashfs --version <VER> --ssh-key ~/.ssh/id_ed25519.pub --output out/release/nas200-usb-disk.img`.)*

### 2. Flash Internal Rescue Firmware (Once per Device)
* After validating RAM-boot on your bench unit ([docs/RECOVERY.md](docs/RECOVERY.md)), flash `nas200-factory-v<VER>.bin` via stock firmware upgrade or RedBoot (never overwrite `mtd3` RedBoot).
* Plug the prepared USB drive into either rear USB port and power on.
* The NAS200 obtains an IP via DHCP (falling back to `192.168.1.200/24` if DHCP is unavailable) and automatically uses its unique factory MAC address read from `mtd3`.

### 3. First Login & Hardening
* **Web UI:** `http://<nas-ip>/` (or `http://nas200.local/`) — default login: **`admin` / `nas200`**. On first boot, the built-in **5-Step Setup Wizard** opens automatically to guide you through passwords/SSH keys, network & clock, storage, and opt-in features.
* **SSH / SFTP:** `ssh root@<nas-ip>` — default password: **`nas200`**
* Immediately open the **SSH / SFTP Access** panel in the Web UI (or edit `/cfg`) to:
  1. Add your Ed25519 public key(s)
  2. Change both the Root SSH password and Web Admin password
  3. Optionally check **Disable SSH password auth (key-only)**

---

## Atomic A/B Fleet Updates

Once deployed, internal NOR flash does not need to be touched for routine OS or security updates:

* **Via Web UI:** Upload `nas200-usb-ota-v<VER>.tar.gz` under **Firmware Update (Atomic A/B)** and click **Reboot**.
* **Via CLI / Automation (across multiple NAS200 units):**
  ```bash
  # Stage directly on the 128 MiB USB /cfg partition (never 32 MB RAM /tmp)
  ssh root@<nas-ip> "mount -o remount,rw /cfg && mkdir -p /cfg/tmp"
  scp out/release/nas200-usb-ota-v<VER>.tar.gz root@<nas-ip>:/cfg/tmp/
  ssh root@<nas-ip> "nas200-update usb /cfg/tmp/nas200-usb-ota-v<VER>.tar.gz && rm -rf /cfg/tmp && reboot"
  ```
* `nas200-update` verifies SHA-256 **before** writing and reads back SHA-256 **after** writing to the inactive slot (`A` or `B`). On reboot, `S99bootconfirm` promotes the new slot once Dropbear and services are healthy; if the new slot fails to confirm within 2 attempts, `nas200-preinit` automatically rolls back to the previous working slot.

---

## Documentation

* [docs/INSTALL.md](docs/INSTALL.md) — **Download & step-by-step installation guide** (pre-built GitHub Releases, Windows/macOS/Linux USB flashing, stock Web UI upgrade, and Atomic A/B OTA updates).
* [CHANGELOG.md](CHANGELOG.md) — Version history and release notes.
* [docs/WEBUI.md](docs/WEBUI.md) — Complete Web Management UI guide (system/telemetry, storage/RAID, network, SSH/SFTP, clock & alerts, atomic A/B OTA, download manager, MiniDLNA, USB/LCD, diagnostics).
* [docs/CLI.md](docs/CLI.md) — Essential CLI command reference (`nas200-*` tools, init services, opt-in NFSv3/`rsyncd`, `/cfg` management, SMART/RAID, monitoring, and custom hooks).
* [docs/HARDWARE.md](docs/HARDWARE.md) — Verified NAS200 hardware specs, 8 MB flash map, factory MAC offset (`mtd3` `0x1f9f0`), GPIO table, and SerComm `.bin` format.
* [docs/STORAGE.md](docs/STORAGE.md) — Setting up 2x SATA HDDs (500 GB or **2 TB+ GPT**), RAID-1 mirroring, standalone disks, SMART monitoring, and spindown.
* [docs/RECOVERY.md](docs/RECOVERY.md) — 3.3V USB-to-TTL serial wiring (**38400 8N1**), RedBoot RAM-booting, TFTP recovery, and USB Rescue fallback.
* [assets/README.md](assets/README.md) — Provenance and licensing of `nd51.pid` and `redboot.bin`.

## Repository Layout

```text
.
├── Makefile                    # Top-level reproducible build, pack, and test commands
├── docker/Dockerfile           # Pinned Buildroot 2026.02.3 LTS build container
├── buildroot/                  # BR2_EXTERNAL tree (defconfigs, Linux 6.12 config, overlays, patches)
├── webui/                      # Ultra-minimal offline HTML/CSS + POSIX sh CGI Web UI
├── tools/                      # Native Python firmware/USB packers, unit tests, QEMU test suite
├── assets/                     # Stock SerComm PID (nd51.pid) & RedBoot image for factory packing
└── docs/                       # Hardware, storage/RAID, and serial recovery documentation
```

## License & Acknowledgments

Released under **GPL-2.0-only** (see [LICENSE](LICENSE)). Built on the shoulders of the Linksys `NAS200_V34R62_GPL` release, Jac Goudsmit's original **NASi200** project, **Buildroot**, the **Linux kernel**, **BusyBox**, **Dropbear**, and **Green End SFTP**.
