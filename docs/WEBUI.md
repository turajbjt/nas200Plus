# NAS200+ Web Management UI Guide

The NAS200+ Web UI is an ultra-lightweight, zero-framework admin dashboard served by BusyBox `httpd` on port **80**. It runs in both the **Tier 3 USB Production OS** and the **Flash Rescue** fallback OS.

> [!IMPORTANT]
> **Private LAN Only:** The Web UI uses plain HTTP with Basic Authentication (to avoid TLS overhead on the 133 MHz i486SX CPU) and enforces an **RFC1918 + loopback IP ACL** (`127.0.0.1`, `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`). Never expose port 80 directly to the public internet.

---

## 1. Accessing the Web UI & First-Boot Hardening

1. Open your browser and navigate to:
   - **`http://nas200.local/`** (automatic mDNS discovery on macOS, Linux/Avahi, and Windows 10/11), or
   - **`http://<nas-ip>/`** (DHCP lease IP from your router, or the static fallback **`192.168.1.200`** if no DHCP server was present at boot).
2. Sign in with the default credentials:
   - **Username:** `admin`
   - **Password:** `nas200`
3. **First-Time Setup Wizard:** On a fresh install, the **5-Step Setup Wizard** opens automatically to walk you through:
   1. **Security & Access:** Changing default `nas200` SSH & Web Admin passwords (Web Admin password applies on Finish so your session isn't interrupted mid-wizard) and adding Ed25519 SSH keys.
   2. **Network & Clock:** Setting hostname (`<name>.local`), DHCP vs Static IP, NTP server, and optional one-click **Sync Clock from Browser UTC**.
   3. **Storage:** Inspecting internal SATA drives & mounted `/srv/*` volumes and running **Scan & Mount Drives**.
   4. **Optional Apps:** Choosing which opt-in features to enable (everything unchecked stays OFF with zero idle overhead).
   5. **Finish:** Reviewing your settings and finishing (or rebooting immediately if IP settings changed).
   - You can skip the wizard anytime and re-launch it later via the **Setup Wizard** button in the top header bar.
4. Check the **top header bar**:
   - **Slot Badge:** Green **`USB SLOT A`** or **`USB SLOT B`** means the full Tier 3 USB OS is running. Amber **`FLASH RESCUE`** means the USB OS drive was absent or failed to boot.
   - **NTP Badge:** Shows `NTP: SYNCED` (green) or `NTP: WAITING` (amber).
   - **Health Badge & Banner:** Summarizes RAID, SMART, drive temperature, and volume capacity status (`OK`, `WARN`, or `CRIT`).
4. **Immediately harden access** in the **SSH / SFTP & Web Access** card:
   - Paste your **Ed25519** SSH public key (`~/.ssh/id_ed25519.pub`).
   - Set a strong **New Root SSH Password** and **New Web Admin Password** (4–128 printable ASCII characters; cannot start with `-`).
   - Optionally check **Disable SSH password auth (key-only)** after verifying key login works.

---

## 2. Dashboard Panels & Controls

### System
Displays uptime, current UTC clock, cooling fan state, active/pending A/B boot slots, and versions installed in Slot A and Slot B, along with live **RAM** and **Swap** usage bars (26 MB usable RAM + 16 MiB ZRAM + 256 MiB USB swap).

- **Toggle Fan:** Turns the rear cooling fan (GPIO 57) ON or OFF immediately.
- **Health Check:** Runs an immediate RAID/SMART/temperature/capacity check and updates the top health banner.
- **Reboot:** Gracefully unmounts `/srv/*` volumes, syncs disks, and reboots.
- **Power Off:** Gracefully unmounts `/srv/*`, syncs, and triggers the NAS200 hardware ATX power-off latch.

---

### Storage & RAID
Lists all detected internal SATA data drives (automatically excluding the USB OS drive) with device path, model, size, SMART status (`PASSED`, `FAILED`, `STANDBY`, or `N/A`), and temperature, followed by mounted `/srv/*` volumes, `/proc/mdstat`, and live `mdadm --detail /dev/md0` output when RAID is active.

- **Scan & Mount:** Assembles MD RAID arrays and mounts standalone ext4/XFS partitions under `/srv/data` and `/srv/disk2`.
- **Spin Down Drives:** Sends an immediate standby command (`hdparm -y`) to all internal SATA data drives without touching the USB OS drive.
- **RAID Scrub:** Starts an online data integrity check (`check`) on `/dev/md0` (monitor progress in the RAID status box).
- **Refresh:** Reloads all dashboard metrics and disk/SMART status.

*(For initial GPT partitioning, >2 TB formatting, and RAID-1 creation, see [docs/STORAGE.md](STORAGE.md).)*

---

### Network
Configures `eth0` and saves settings persistently to `/cfg/config/network.conf`:

- **Hostname:** RFC 1123 hostname (1–63 alphanumeric/hyphen characters). Also updates the `<hostname>.local` mDNS name.
- **Mode:**
  - **DHCP (with static fallback):** Requests a DHCP lease at boot (and receives DHCP Option 42 NTP servers if advertised); if DHCP fails, automatically falls back to the configured **IP Address / Netmask / Gateway** so the NAS stays reachable.
  - **Static IP:** Uses the configured IPv4 address, netmask, gateway, and DNS server directly.
- **NTP Server:** Primary NTP hostname or IPv4 address (e.g., `pool.ntp.org` or a local LAN NTP server).

Click **Save Network**, then **Reboot** to apply IP address changes.

---

### SSH / SFTP & Web Access
Manages SSH/SFTP keys and credentials cleanly on the read-only SquashFS rootfs (persisting under `/cfg`):

- **Root Authorized Keys:** Paste one public key per line (`ssh-ed25519`, `ssh-rsa`, `ecdsa-sha2-*`, or `sk-*`). OpenSSH key options such as `command=` are rejected by server-side validation.
- **New Root SSH Password:** Updates `/etc/shadow` immediately and persists the hash to `/cfg/config/root.passhash`. Leave blank to keep unchanged.
- **New Web Admin Password:** Hashes with BusyBox `httpd -m`, saves to `/cfg/config/httpd.conf`, and restarts `httpd` after 1 second (your browser will prompt for the new password).
- **Disable SSH password auth (key-only):** Enforces key-only Dropbear login (`-s`), applied only when at least one valid authorized key is present so you cannot lock yourself out.

---

### Clock & Health Alerts
- **Manual UTC Clock (air-gapped LAN):** Click **Use Browser UTC** to prefill your browser's current UTC timestamp (`YYYY-MM-DD HH:MM:SS`), then click **Set UTC Clock** to set the system clock and write it back to the Seiko S-35390A hardware RTC (`/dev/rtc0`).
- **NTP Sync Now:** Triggers an immediate step-sync via `nas200-ntp sync` and updates `/dev/rtc0`.
- **LAN SMTP Relay / Alert Recipient / From Address:** Optional email notifications when the 15-minute health monitor detects a `WARN` or `CRIT` condition (rate-limited to once per 6 hours). Click **Save Alerts** and use **Send Test Email** to verify delivery via your LAN mail relay.

---

### Firmware Update (Atomic A/B)
Performs SHA-256 verified over-the-air updates without touching `mtd3` (RedBoot):

- **USB OS Slot A/B (Recommended):** Upload `nas200-usb-ota-v<VER>.tar.gz`. The upload streams directly to disk-backed `/cfg/.ota_upload` (never 32 MB RAM `/tmp`), inspects archive members to block Tar-Slip, symlinks, and duplicate entries, verifies SHA-256 before and after writing to the **inactive** slot (`A` or `B`), and arms it for the next boot.
  - After clicking **Reboot**, if the new slot boots cleanly and both Dropbear SSH and the Web UI (`httpd`) come up, it auto-promotes to `ACTIVE_SLOT`.
  - If it fails twice, `nas200-preinit` automatically rolls back to the previous working slot.
  - *(Blocked while in Flash Rescue mode since `/cfg` is RAM-backed `tmpfs`.)*
- **Internal Flash Rescue (`mtd0` + `mtd1`):** Upload `nas200-flash-ota-v<VER>.tar.gz` only when updating the kernel or Flash Rescue bootstrapper. Enforces a `6,016 KiB` rootfs cap so the final 128 KiB erase block holding the SerComm PID is never touched.

---

### Optional Features & Apps (Opt-In)
To keep RAM and CPU overhead minimal on 32 MB hardware, **all advanced features start disabled (`off`) by default**:

- **Photo Manager & Viewer**, **Web Audio Streamer**, **Download Manager**, **MiniDLNA Streaming**, **System Telemetry**, **USB Serial & LCD**, **NFSv3 Server**, and **Rsync Daemon**.
- Each item shows a live status badge (`on`, `off`, or `not in build` if omitted at compile time via `make usb MINIMAL=1` / `WITH_*=0`).
- You can also configure custom root directories (must be under `/srv/`) for **Photos** (`/srv/data/photos`) and **Music / Audio** (`/srv/data/music`).
- Click **Save & Apply Features** to persist settings to `/cfg/config/features.conf`; enabled cards appear immediately and disabled services/cron samplers are stopped cleanly.

---

### Photo Manager & Viewer *(Opt-In)*
Zero-transcoding web photo gallery backed by `nas200-stream`:

- Browse subfolders using breadcrumb buttons, create new folders (**New Folder**), and upload one or more images (**Upload Photo(s)** — streamed directly to SATA, never 32 MB RAM `/tmp`).
- Supported raster formats: `.jpg`, `.jpeg`, `.png`, `.gif`, `.webp`, `.bmp` (SVG/HTML files are intentionally blocked to prevent XSS).
- Thumbnails use native lazy loading (`loading="lazy"`) so large folders load smoothly on the 486.
- Click any photo to open the native lightbox viewer with **Prev / Next**, **Download**, **Delete** (with confirmation), click-outside dismiss, and `Esc` to close.

---

### Web Audio Streamer *(Opt-In)*
Zero-transcoding browser music player backed by `nas200-stream` with **HTTP `206 Partial Content`** byte-range support (enabling instant track seeking/scrubbing):

- Browse artist/album folders under `/srv/data/music`, create folders, and upload audio files directly to SATA.
- Supported formats: `.mp3`, `.ogg`, `.oga`, `.flac`, `.wav`, `.m4a`, `.aac`, `.opus`.
- Click any track to stream immediately in the native HTML5 `<audio>` player, or use **Play Folder**, **Prev / Next**, **Shuffle**, and **Loop** controls.

---

### System Telemetry (Real-Time & History) *(Opt-In)*
Displays three client-side inline SVG charts sourced from a lightweight 120-sample ring buffer (`/run/nas200-telemetry.csv`, sampled every minute via `crond`):

- **CPU Load (%)**
- **Memory & Swap (%)**
- **Network (`eth0` RX / TX KB/s)**

Use **Sample Now** for an immediate data point or enable **Live 5s polling** to watch real-time transfer throughput and load without any server-side graphing overhead.

---

### Download Manager (Headless Overnight)
Queues background HTTP/HTTPS downloads (`curl` with `mbedTLS` + CA certificates and `-C -` resume) directly onto mounted SATA storage (`/srv/data/downloads`):

- **HTTP / HTTPS URL:** Paste any direct `http://` or `https://` file URL (up to 4 concurrent background jobs; embedded credentials are redacted from UI status output and symlink targets are rejected).
- **Save As (optional):** Override the output filename (sanitized automatically to `[A-Za-z0-9._-]`).
- **Rate Limit KB/s:** Set `0` for full speed or a cap (e.g., `2000` for ~2 MB/s) so overnight downloads don't saturate your LAN.
- Click **Start Background Download**. Jobs keep running after you close your browser; click **Cancel** to stop an active job or **Clear Finished** to clear completed/failed history (downloaded files remain in `/srv/data/downloads`).

---

### Media Streaming (MiniDLNA)
Opt-in UPnP-AV / DLNA media server (ReadyMedia) for streaming music, photos, and videos directly to smart TVs and media players with **zero transcoding**:

- **Enable MiniDLNA:** Disabled by default (0 MB RAM used at idle). Check and click **Save & Apply** to start `minidlnad` on port **`8200`**.
- **Friendly Name:** Name shown on TVs and DLNA clients (default `NAS200+ Media`).
- **Media Directory:** Must be under `/srv/` (default `/srv/data/media`). The SQLite index is stored on SATA at `/srv/data/.minidlna`.
- **Rescan Media Library:** Re-indexes files after adding new media (`inotify` is intentionally disabled to save RAM on 32 MB hardware).

---

### USB Hardware & Character LCD
Shows attached USB devices (bus, `VID:PID`, manufacturer/product) and detected USB-to-serial ports (`/dev/ttyUSB*`, `/dev/ttyACM*`):

- **Probe USB-Serial Drivers:** Loads modular `usbserial`, `ftdi_sio`, `cp210x`, `ch341`, `pl2303`, and `cdc-acm` kernel drivers on demand.
- **LCD Mode:**
  - **Disabled:** Zero background overhead.
  - **Direct USB-Serial:** Pushes live rotating pages (Hostname + Slot + IP, CPU + RAM, RAID status + Drive Temp) directly to a serial HD44780/TTL backpack on `/dev/ttyUSB0` or `/dev/ttyACM0`.
  - **LCDproc Daemon (`LCDd`):** Starts `LCDd` with the chosen driver (`hd44780`, `CFontz`, `CFontzPacket`, `MtxOrb`, or `text`) and pushes live status widgets over `127.0.0.1:13666`.
- Select **Serial Device**, **Baud** (`9600`–`115200`), and **Geometry** (`16x2`, `20x2`, or `20x4`), then click **Save & Apply LCD**.

---

### Logs, Active Clients & Diagnostics
- **Load / Refresh Logs:** Displays the latest health check report, active TCP connections (`netstat -tn`), and the last 80 lines of system `logread`.
- **Download Sanitized Diagnostic Bundle (`.txt`):** Downloads `nas200-diag.txt` containing release/slot metadata, `uname`, `uptime`, RAM/swap, `ip addr`/`ip route`, storage/RAID details, health report, active sockets, and recent syslog. **All secrets (`/etc/shadow`, `root.passhash`, `httpd.conf`, and SSH keys) are strictly excluded.**

---

## 3. Troubleshooting Web UI Access

- **403 Forbidden:** Your client IP is outside RFC1918 private LAN ranges (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `127.0.0.1`). Access the NAS from your local LAN or VPN subnet.
- **Forgot Web Admin Password:** SSH in as `root` and reset `/cfg/config/httpd.conf` (see [docs/CLI.md](CLI.md#resetting-web-ui-or-root-passwords)).
- **Stuck in `FLASH RESCUE` Badge:** Check that the Tier 3 USB OS drive is seated firmly in a rear USB port, inspect `dmesg` via SSH, or re-flash the USB image if the stick failed (see [docs/RECOVERY.md](RECOVERY.md)).
