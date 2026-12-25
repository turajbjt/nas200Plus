# Downloading & Installing NAS200+ Firmware

Prebuilt, QEMU-verified firmware images are published automatically on **GitHub Releases**:

> **[Download the Latest NAS200+ Release](https://github.com/turajbjt/nas200Plus/releases/latest)**

Every published release has passed automated unit checks, hardened C compilation, and the full 5-stage `qemu-system-i386 -cpu 486 -m 32` verification suite before upload.

> [!WARNING]
> **BETA Software Notice:** Back up all important data from your SATA drives before flashing. For your first flash on physical hardware, keep a **3.3V USB-to-TTL serial adapter (`38400 8N1`)** on hand and review [docs/RECOVERY.md](RECOVERY.md). The NAS200+ Web UI uses plain HTTP (Basic Auth) and must **only** be used on a trusted private LAN/VLAN.

---

## 1. Which Files Do I Download?

From the **[Latest Release](https://github.com/turajbjt/nas200Plus/releases/latest)** assets list:

| File | Size | Who Needs It |
| :--- | :--- | :--- |
| `nas200-factory-v<VER>.bin` | 8.0 MiB | **First-time install** from stock Linksys NAS200 firmware (flashes internal NOR flash with verified SerComm PID + MD5). |
| `nas200-usb-disk-v<VER>.img.xz` | ~20–35 MiB *(899 MiB unpacked)* | **First-time install** (or replacing a USB stick) — write this to a `>= 1 GB` USB drive for the Tier 3 A/B OS, swap, and persistent config. |
| `nas200-usb-ota-v<VER>.tar.gz` | ~18 MiB | **Upgrading an existing NAS200+** — upload in the NAS200+ Web UI to atomically update the inactive USB OS slot (`A` ↔ `B`). |
| `nas200-flash-ota-v<VER>.tar.gz` | ~4.6 MiB | **Optional** — updates internal Flash Rescue (`mtd0` kernel + `mtd1` rescue rootfs) from an already-running NAS200+. Never touches RedBoot (`mtd3`). |
| `SHA256SUMS.txt` | <1 KiB | Checksums to verify your downloads before flashing. |

### Optional: Verify Your Downloads

- **Linux:**
  ```bash
  sha256sum -c --ignore-missing SHA256SUMS.txt
  ```
- **macOS:**
  ```bash
  shasum -a 256 -c --ignore-missing SHA256SUMS.txt
  ```
- **Windows (PowerShell):**
  ```powershell
  Get-FileHash .\nas200-factory-v*.bin -Algorithm SHA256
  # Compare against the matching line in SHA256SUMS.txt
  ```

---

## 2. First-Time Installation (From Stock Linksys NAS200 Firmware)

You will need:
1. A reliable USB 2.0/3.0 flash drive (**`>= 1 GB`**, high-endurance / industrial SLC or MLC recommended). All existing data on this USB stick will be erased.
2. Both `nas200-factory-v<VER>.bin` and `nas200-usb-disk-v<VER>.img.xz` from the **[Latest Release](https://github.com/turajbjt/nas200Plus/releases/latest)**.

### Step 1 — Write the Tier 3 USB OS Drive

#### Option A: Graphical Tool (Windows / macOS / Linux — Easiest)
1. Download **[Raspberry Pi Imager](https://www.raspberrypi.com/software/)** or **[Balena Etcher](https://etcher.balena.io/)**.
2. Select **`nas200-usb-disk-v<VER>.img.xz`** directly (both tools decompress `.img.xz` automatically — no need to unzip first).
3. Choose your `>= 1 GB` USB flash drive and click **Flash / Write**.
4. Safely eject the USB drive when verification completes.

#### Option B: Linux Command Line
```bash
# Identify your USB stick carefully first (e.g., /dev/sdX)
lsblk

# Stream-decompress and write directly to the USB drive
xzcat nas200-usb-disk-v<VER>.img.xz | sudo dd of=/dev/sdX bs=4M status=progress conv=fsync
sync
```

### Step 2 — Upload `nas200-factory-v<VER>.bin` to Your NAS200

> **Bench Tip:** If this is your first time flashing physical hardware, we strongly recommend testing a RAM boot over serial/RedBoot first (see [docs/RECOVERY.md](RECOVERY.md)) before writing to internal NOR flash.

#### Option A: Stock Linksys NAS200 Web Interface
1. Power on your NAS200 on your private LAN and log into the stock Linksys Web UI (default `http://192.168.1.200` or your router's assigned IP).
2. Navigate to **Administration → Firmware Upgrade** (or **Setup → Firmware Upgrade** depending on stock revision).
3. Click **Browse / Choose File** and select **`nas200-factory-v<VER>.bin`**.
4. Click **Start Upgrade** and **do not unplug power** while the NAS writes internal flash and reboots (typically 1–3 minutes).

#### Option B: RedBoot Serial / TFTP
If your NAS200 is already at a `RedBoot>` prompt (`38400 8N1`), follow the exact TFTP flash instructions in [docs/RECOVERY.md](RECOVERY.md). Never erase or overwrite `mtd3` (`RedBoot` at `0xfffe0000`).

### Step 3 — Boot Into Tier 3 NAS200+ & Run the Setup Wizard
1. Plug your newly written USB flash drive into either rear USB port on the NAS200.
2. Power on (or reboot) the NAS200.
   - Internal Flash Rescue probes the USB drive (`NAS200_CFG`), activates the 256 MiB USB swap partition, and pivots cleanly into **USB Slot A**.
   - Wait ~30–45 seconds until the green Power LED is solid and the unit beeps once.
   - *(If the USB stick is unplugged, the NAS boots into Flash Rescue mode with an amber status LED and 2 beeps.)*
3. Open your browser to **`http://nas200.local/`** (or the IP assigned by your router; static fallback is **`http://192.168.1.200/`**).
4. Sign in with the default Web UI credentials:
   - **Username:** `admin`
   - **Password:** `nas200`
5. The **5-Step First-Time Setup Wizard** opens automatically:
   - **Step 1 (Security):** Change the default Root SSH and Web Admin passwords, and paste your Ed25519 SSH public key.
   - **Step 2 (Network & Clock):** Set hostname, DHCP/static IP, NTP server, or sync clock from your browser.
   - **Step 3 (Storage):** Scan and verify your internal SATA drives (see [docs/STORAGE.md](STORAGE.md) for formatting new drives or building RAID-1).
   - **Step 4 (Optional Apps):** Enable only what you need (Photo Viewer, Audio Streamer, Download Manager, MiniDLNA, Telemetry, USB LCD, NFSv3, Rsyncd — all default to OFF).
   - **Step 5 (Finish):** Save and optionally reboot.

---

## 3. Upgrading an Existing NAS200+ (Atomic A/B Update)

Once NAS200+ is installed, you **do not** need to touch internal NOR flash or unplug your USB stick for routine upgrades:

### Via Web UI (Recommended)
1. Download **`nas200-usb-ota-v<VER>.tar.gz`** from the **[Latest Release](https://github.com/turajbjt/nas200Plus/releases/latest)**.
2. Open the NAS200+ Web UI (`http://nas200.local/`).
3. Scroll to **Firmware Update (Atomic A/B)**.
4. Set **Update Target** to **`USB OS Slot A/B (Recommended)`**.
5. Select `nas200-usb-ota-v<VER>.tar.gz` and click **Upload & Stage Update**.
   - The updater checks archive integrity (rejecting unsafe paths), verifies SHA-256 before writing, writes to the inactive slot (`A` or `B`), and reads back SHA-256 after writing.
6. Click **Reboot** in the System card.
   - On reboot, your settings, SSH keys, and `/srv/data` are preserved automatically. If the new slot fails to confirm within 2 boots, `nas200-preinit` rolls back to the previous working slot automatically.

### Via SSH / CLI
```bash
ssh root@nas200.local "mount -o remount,rw /cfg && mkdir -p /cfg/tmp"
scp nas200-usb-ota-v<VER>.tar.gz root@nas200.local:/cfg/tmp/
ssh root@nas200.local "nas200-update usb /cfg/tmp/nas200-usb-ota-v<VER>.tar.gz && rm -rf /cfg/tmp && reboot"
```

---

## 4. Updating Internal Flash Rescue (Optional)

Only needed when release notes mention a Linux kernel or `nas200-preinit` update:
1. Download **`nas200-flash-ota-v<VER>.tar.gz`** from the **[Latest Release](https://github.com/turajbjt/nas200Plus/releases/latest)**.
2. In the NAS200+ Web UI under **Firmware Update (Atomic A/B)**, choose **`Internal Flash Rescue (mtd0+mtd1)`**.
3. Upload `nas200-flash-ota-v<VER>.tar.gz` and reboot once finished.
   - `nas200-update` verifies kernel and rootfs SHA-256 and enforces strict size limits to preserve both the SerComm PID block (`0x7bffba`) and read-only RedBoot (`mtd3`).
