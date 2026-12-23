# SATA Storage & RAID Setup Guide (500 GB & 2 TB+ Drives)

The Linksys NAS200 uses a **Silicon Image SiL3512** 2-port SATA-150 controller (`CONFIG_SATA_SIL=y`). Unlike the stock 2006 firmware (which was limited to 2 TB by MBR `sfdisk` and 32-bit block limits), NAS200+ runs **Linux 6.12 LTS** with **GPT (`CONFIG_EFI_PARTITION=y`)** and 64-bit block addressing, supporting modern **2 TB, 4 TB, 8 TB+** SATA drives cleanly.

---

## 1. Identify Your Drives Safely

SSH into the NAS200 and run:
```bash
nas200-storage status
lsblk -o NAME,SIZE,MODEL,TRAN,PARTLABEL,MOUNTPOINT
```

> **Never format the USB OS drive!** Look for the disk whose partitions are labeled `NAS200_CFG`, `NAS200_SWAP`, `NAS200_ROOTA`, `NAS200_ROOTB`. Your two internal SATA bays will be the remaining two `/dev/sdX` disks (typically `/dev/sda` and `/dev/sdb`, while the USB stick is `/dev/sdc`).
>
> Confirm swap is active (`free -m` shows ~256 MB Swap) before formatting or running `fsck` on large drives.

---

## 2. Option A: RAID-1 Mirror (Recommended for Production)

Gives full single-drive failure redundancy across both internal SATA bays. Replace `/dev/sda` and `/dev/sdb` with your verified SATA device names:

```bash
# 1. Create a single aligned GPT partition on each drive (supports >2 TB!)
for d in /dev/sda /dev/sdb; do
  sfdisk "$d" <<'EOF'
label: gpt
start=2048, type=A19D880F-05FC-4D3B-A006-743F0F84911E
EOF
done

# 2. Create RAID-1 array (metadata 1.2)
mdadm --create /dev/md0 --level=1 --raid-devices=2 --metadata=1.2 /dev/sda1 /dev/sdb1

# 3. Format with ext4 (disable reserved blocks for pure data storage, tune inode ratio for large files if desired)
mkfs.ext4 -L NAS200_DATA -m 1 /dev/md0

# 4. Mount via NAS200+ storage manager (auto-mounts at /srv/data on every boot!)
nas200-storage mount
df -h /srv/data
```

Monitor initial RAID-1 sync progress with:
```bash
cat /proc/mdstat
```
*(Note: RAID-1 initial resync on two 2 TB+ drives over SATA-150 + 133 MHz CPU can take several hours; the volume is immediately usable while syncing.)*

---

## 3. Option B: Two Independent Drives (Maximum Capacity)

If you prefer two separate volumes (mounted automatically at `/srv/data` and `/srv/disk2`):

```bash
for d in /dev/sda /dev/sdb; do
  sfdisk "$d" <<'EOF'
label: gpt
start=2048, type=0FC63DAF-8483-4772-8E79-3D69D8477DE4
EOF
done

mkfs.ext4 -L NAS200_DISK1 -m 1 /dev/sda1
mkfs.ext4 -L NAS200_DISK2 -m 1 /dev/sdb1
nas200-storage mount
```

*(XFS is also compiled and supported: `mkfs.xfs -L NAS200_DATA /dev/md0`, though **ext4** is generally safer and uses less RAM during `e2fsck` on a 32 MB RAM device.)*

---

## 4. Health Monitoring, Spindown & Maintenance

* **Check SMART health & drive temperatures** (without waking standby drives):
  ```bash
  smartctl -n standby -H -A /dev/sda
  smartctl -n standby -H -A /dev/sdb
  ```
* **Configure drive spindown** (e.g., spin down after 20 minutes idle = `240` * 5s):
  ```bash
  hdparm -S 240 /dev/sda /dev/sdb
  ```
* **Verify `fsck` with swap active** (unmount first):
  ```bash
  nas200-storage umount
  e2fsck -f -y /dev/md0
  nas200-storage mount
  ```
* **SFTP Root Path:** Point your SFTP/SCP/rsync clients directly at `/srv/data` (or `/srv/disk2`).
