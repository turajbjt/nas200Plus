# NAS200+ CLI Command Reference & Operations Guide

This document covers the essential command-line tools, custom `nas200-*` utilities, init services, persistent `/cfg` management, and diagnostics available over SSH or the 38400 8N1 serial console.

---

## 1. Connecting via SSH, SCP, SFTP & rsync

Default credentials on first boot: **`root` / `nas200`** (change immediately).

```bash
# SSH shell (mDNS or IP)
ssh root@nas200.local
ssh root@192.168.1.200

# Copy files with SCP
scp backup.tar.gz root@nas200.local:/srv/data/

# Interactive SFTP (uses gesftpserver at /usr/libexec/sftp-server)
sftp root@nas200.local

# Incremental sync with rsync over SSH
rsync -avh --progress ./photos/ root@nas200.local:/srv/data/media/photos/
```

> **Performance Tip:** Dropbear is tuned for the 133 MHz FPU-less i486SX (`Curve25519` + `ChaCha20-Poly1305` + `Ed25519`). Use **Ed25519** keys (`ssh-keygen -t ed25519`) for fast logins. TCP/agent forwarding is disabled (`-j -k`) and idle sessions time out after 30 minutes (`-I 1800`).

---

## 2. NAS200+ Management Utilities (`nas200-*`)

### Hardware Control: `nas200-hw` & `nas200-ctl`
Controls RDC R3210 LEDs, cooling fan, buzzer, factory MAC address, and hardware power-off:

```bash
nas200-hw led ready          # Solid green/ready LED (also: boot, error, rescue, upgrading, off)
nas200-hw fan status         # Print current fan state (on / off)
nas200-hw fan off            # Turn cooling fan off (GPIO 57)
nas200-hw fan on             # Turn cooling fan on
nas200-hw beep 2             # Sound buzzer twice
nas200-hw mac eth0           # Re-apply unique factory MAC from mtd3@0x1f9f0
nas200-hw poweroff           # Unmount /srv/*, sync, and cut ATX power latch

# Direct /sys/class/leds/nas200:* control (when arch/x86/platform/nas200 is active)
nas200-ctl status            # Show brightness of every LED & fan
nas200-ctl disk1_on          # Toggle individual LEDs (disk1/disk2/usb1/usb2/backup/diskfull)
```

### Storage & RAID: `nas200-storage`
Manages internal SATA drives, MD RAID arrays, spindown, and integrity scrubs (automatically skips the Tier 3 USB OS drive):

```bash
nas200-storage status        # List SATA data disks, mounted /srv/* volumes, and /proc/mdstat
nas200-storage mount         # Assemble MD RAID arrays & mount volumes at /srv/data, /srv/disk2 (noatime,nodev,nosuid)
nas200-storage umount        # Cleanly unmount /srv/* and stop MD arrays
nas200-storage spindown all  # Put all internal SATA drives into standby (hdparm -y)
nas200-storage spindown /dev/sda
nas200-storage scrub         # Start online integrity scrub (check) on /dev/md0
nas200-storage md-detail     # Print full `mdadm --detail /dev/md0`
nas200-storage json          # Machine-readable disk/SMART/mount/mdstat JSON
```

### Atomic A/B & Flash Rescue Updates: `nas200-update`
Verifies SHA-256 **before** and **after** writing and never modifies `mtd3` (RedBoot):

```bash
# Stage USB OTA bundle on disk-backed /cfg/tmp (NEVER 32 MB RAM /tmp!)
mount -o remount,rw /cfg && mkdir -p /cfg/tmp
# (from workstation) scp nas200-usb-ota-v0.3.0.tar.gz root@nas200.local:/cfg/tmp/

# Apply to inactive USB slot (A <-> B) and arm next boot with 2-try auto-rollback
nas200-update usb /cfg/tmp/nas200-usb-ota-v0.3.0.tar.gz
mount -o remount,rw /cfg && rm -rf /cfg/tmp && sync && mount -o remount,ro /cfg
reboot

# Update internal Flash Rescue (mtd0 + mtd1 only; preserves RedBoot & SerComm PID)
nas200-update flash /cfg/tmp/nas200-flash-ota-v0.3.0.tar.gz
```

### Read-Only-Safe Password Utility: `nas200-passwd`
Updates `/run/shadow` (bind-mounted over read-only `/etc/shadow`) in-place so the bind-mount inode stays intact:

```bash
# Set a new root SSH password and persist it across reboots
printf '%s\n' 'MyNewStrongPass' | nas200-passwd set > /tmp/new.hash
mount -o remount,rw /cfg
cp /tmp/new.hash /cfg/config/root.passhash && chmod 600 /cfg/config/root.passhash
rm -f /tmp/new.hash && sync && mount -o remount,ro /cfg
```

#### Resetting Web UI or Root Passwords
```bash
# Reset Web UI admin password to a new value
mount -o remount,rw /cfg
printf '/:admin:%s\n' "$(httpd -m 'NewWebPass')" > /cfg/config/httpd.conf
chmod 600 /cfg/config/httpd.conf && sync && mount -o remount,ro /cfg
/etc/init.d/S60webui restart
```

### Health Monitoring & Alerts: `nas200-health`
```bash
nas200-health                # Run RAID, SMART (non-waking), temperature & /srv/ capacity check
cat /run/nas200-health.status
cat /run/nas200-health.log
nas200-health test-email     # Send test alert via LAN SMTP configured in /cfg/config/health.conf
```

### NTP & Hardware RTC: `nas200-ntp`
```bash
nas200-ntp status            # Show SYNCED/WAITING status
nas200-ntp sync              # Force immediate step-sync and write Seiko S-35390A RTC (/dev/rtc0)
nas200-ntp ensure            # Watchdog check (runs every 15 min via cron)

# Manual UTC clock set (air-gapped LAN) + write to hardware RTC
date -u -s "2026-12-24 18:00:00"
hwclock -w -u
```

### Optional Features & Web Media: `nas200-features` & `nas200-media`
All advanced features default to **OFF** (`0`) in `/cfg/config/features.conf` for minimal idle overhead:

```bash
nas200-features status       # Show enabled/disabled status of all optional features
nas200-features json         # Machine-readable enabled + build-installed status
nas200-features apply        # Apply /cfg/config/features.conf (starts/stops services & cron)

# Inspect or manage Web Photo Viewer & Audio Streamer libraries
nas200-media list photo ""   # List root photo folder as JSON
nas200-media list audio "Jazz"
nas200-media mkdir photo "" "Vacation2026"
```

### Headless Download Manager: `nas200-dl`
```bash
# Start background overnight download into /srv/data/downloads/
nas200-dl add "https://example.com/file.iso"
nas200-dl add "https://example.com/file.iso" custom-name.iso 2000   # cap at 2000 KB/s

nas200-dl json               # Inspect active/finished jobs and downloaded sizes
nas200-dl cancel <job-id>    # Stop an active download
nas200-dl clear              # Clear completed/failed history (keeps downloaded files)
```

### System Telemetry: `nas200-telemetry`
```bash
nas200-telemetry sample      # Append one CPU/RAM/Swap/eth0 sample to /run/nas200-telemetry.csv
nas200-telemetry json        # Dump up to 120 recent samples as JSON
```

### USB Expansion & Character LCD: `nas200-usb-hook` & `S54lcd`
```bash
nas200-usb-hook status       # Show `lsusb` and attached /dev/ttyUSB* / /dev/ttyACM* devices
nas200-usb-hook json         # Machine-readable USB & serial device inventory

# Load USB-serial kernel modules manually if needed
modprobe ftdi_sio; modprobe cp210x; modprobe ch341; modprobe pl2303; modprobe cdc-acm

# Start / stop / check LCD display service (configured in /cfg/config/lcd.conf)
/etc/init.d/S54lcd status
/etc/init.d/S54lcd restart
```

---

## 3. Init Services (`/etc/init.d/`) & Opt-In Daemons

All services accept `start`, `stop`, and `restart`:

| Script | Purpose | Notes |
| :--- | :--- | :--- |
| `/etc/init.d/S10nas200-hw` | Drivers, `sysctl`, 16 MiB ZRAM, watchdog, MAC | Boot-time init |
| `/etc/init.d/S20network` | `eth0` DHCP (with static fallback) or static IP | Config: `/cfg/config/network.conf` |
| `/etc/init.d/S25ntp` | Boot NTP step-sync & RTC writeback | Runs `nas200-ntp boot` |
| `/etc/init.d/S40dropbear` | SSH / SCP / SFTP server | Keys: `/cfg/ssh/` |
| `/etc/init.d/S50storage` | Auto-mount SATA RAID/volumes | Skipped in Flash Rescue |
| `/etc/init.d/S51nfsd` | **Opt-in** kernel NFSv3 server (32 KiB RPC cap) | Enable in `/cfg/config/services.conf` |
| `/etc/init.d/S52rsyncd` | **Opt-in** `rsync --daemon` | Enable in `/cfg/config/services.conf` |
| `/etc/init.d/S53minidlna` | **Opt-in** MiniDLNA / ReadyMedia (`rescan` supported) | Config: `/cfg/config/minidlna.conf` |
| `/etc/init.d/S54lcd` | **Opt-in** USB-serial / `LCDproc` display | Config: `/cfg/config/lcd.conf` |
| `/etc/init.d/S55nas200-daemons` | `nas200-buttond`, `nas200-fand`, `nas200-mdnsd`, `crond`, `mdev -d` | Runs background daemons |
| `/etc/init.d/S60webui` | BusyBox `httpd` admin UI (RFC1918 ACL) | Auth: `/cfg/config/httpd.conf` |
| `/etc/init.d/S99bootconfirm` | Promotes pending A/B slot after healthy boot | Sets Ready LED + 1 beep |

### Enabling Opt-In NFSv3 Server via CLI
```bash
mount -o remount,rw /cfg
cat > /cfg/config/services.conf <<'EOF'
NFS_ENABLE=1
NFS_THREADS=2
EOF
cat > /cfg/config/exports <<'EOF'
/srv/data 192.168.1.0/24(rw,sync,no_subtree_check,no_root_squash)
EOF
sync && mount -o remount,ro /cfg
/etc/init.d/S51nfsd restart
```

### Enabling Opt-In `rsyncd` via CLI
```bash
mount -o remount,rw /cfg
printf 'RSYNCD_ENABLE=1\nRSYNCD_PORT=873\n' >> /cfg/config/services.conf
cat > /cfg/config/rsyncd.conf <<'EOF'
pid file = /run/rsyncd.pid
use chroot = yes
hosts allow = 192.168.1.0/24
hosts deny = *
[data]
    path = /srv/data
    read only = no
EOF
sync && mount -o remount,ro /cfg
/etc/init.d/S52rsyncd restart
```

---

## 4. Persistent Config (`/cfg`) & A/B Boot State

To protect the USB flash drive from power-loss corruption, `/cfg` (`NAS200_CFG`) is kept **mounted read-only** during normal operation. Always remount `rw` before editing and `ro` after syncing:

```bash
mount -o remount,rw /cfg
# ... edit files under /cfg/config/ or /cfg/ssh/ ...
sync
mount -o remount,ro /cfg
```

### Checking & Inspecting A/B Slots
```bash
cat /etc/nas200-release      # Running profile (usb/flash) & version
cat /run/booted_slot         # Currently booted slot (A, B, or FLASH)
cat /cfg/bootstate           # ACTIVE_SLOT, PENDING_SLOT, BOOT_TRIES, Slot A/B versions
```

---

## 5. Storage, RAID, SMART & Disk Commands

```bash
# Identify SATA bays vs USB OS stick (never format the disk holding NAS200_CFG!)
lsblk -o NAME,SIZE,MODEL,TRAN,PARTLABEL,MOUNTPOINT

# Check SMART health & temperature without waking standby drives
smartctl -n standby -H -A /dev/sda
smartctl -n standby -H -A /dev/sdb

# Run a short SMART self-test (~2 minutes)
smartctl -t short /dev/sda

# Configure automatic drive spindown (240 * 5s = 20 minutes idle)
hdparm -S 240 /dev/sda /dev/sdb
hdparm -C /dev/sda           # Check active/idle vs standby power state

# Inspect RAID sync / scrub status and details
cat /proc/mdstat
mdadm --detail /dev/md0

# Disk usage breakdown (interactive ncurses analyzer on USB OS)
df -h /srv/*
ncdu /srv/data

# Offline filesystem check (confirm swap is active via `free -m` first!)
nas200-storage umount
e2fsck -f -y /dev/md0
nas200-storage mount
```

*(See [docs/STORAGE.md](STORAGE.md) for full >2 TB GPT and RAID-1 setup walkthroughs.)*

---

## 6. Monitoring, Network & Diagnostics

```bash
# Memory, ZRAM, and USB swap usage
free -m
cat /proc/swaps

# Interactive system & network monitors (USB OS)
htop                         # CPU, RAM, swap, and processes
iftop -i eth0                # Live per-connection LAN bandwidth

# Benchmark 100 Mbps LAN throughput (run `iperf3 -c nas200.local` from workstation)
iperf3 -s

# Network interfaces, routes, active connections, and USB devices
ip -4 addr show eth0
ip route
netstat -tn
lsusb

# System logs & kernel messages
logread | tail -n 100        # Ring-buffer syslog
logread -f                   # Follow syslog live
dmesg | tail -n 60           # Kernel boot/driver messages
```

---

## 7. Custom Hooks & Persistent Cron Jobs

Because the root filesystem is read-only SquashFS, place all custom automation under `/cfg/config/`:

- **Persistent Cron Jobs (`/cfg/config/crontab`):** Appended automatically by `S55nas200-daemons` on every boot/restart (must be a regular root-owned file, not group/world-writable):
  ```bash
  mount -o remount,rw /cfg
  echo "0 3 * * 0 /usr/sbin/nas200-storage scrub" >> /cfg/config/crontab
  sync && mount -o remount,ro /cfg
  /etc/init.d/S55nas200-daemons restart
  ```
- **Front Backup Button Hook (`/cfg/config/backup-hook.sh`):** Make executable (`chmod 700`) and root-owned to run a custom backup script whenever the physical front **Backup** button is pressed (`nas200-buttond`, direct `exec`, 2s debounce).
- **USB Serial Hotplug Hook (`/cfg/config/usb-hook.sh`):** Make executable (`chmod 700`) and root-owned to react to `/dev/ttyUSB[0-9]` or `/dev/ttyACM[0-9]` plug/unplug events (receives `ACTION=add|remove` and `MDEV=ttyUSB0`).
