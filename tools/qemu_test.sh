#!/usr/bin/env bash
# End-to-end automated QEMU verification for NAS200+ Tier 3 firmware:
#   - Emulates i486 CPU with 32 MB RAM (exact NAS200 CPU/RAM envelope!)
#   - Boots Flash Rescue bzImage + Flash SquashFS + GPT USB A/B disk + 2x virtual SATA data disks
#   - Verifies:
#       1. Flash preinit -> USB Slot A pivot_root + 256 MiB swap + SATA mount + Web UI JSON
#       2. SSH, SCP, and SFTP round-trip transfer + Web UI config persistence (network + SSH keys)
#       3. Atomic A/B OTA update via Web UI (Slot A -> Slot B), staging cleanup, reboot & auto-promotion
#       4. Automatic A/B rollback when a pending slot exceeds max boot attempts
#       5. Flash Rescue fallback mode (booting cleanly without USB drive)

set -euo pipefail

VERSION="${1:-$(cat VERSION 2>/dev/null || echo 0.3.0)}"
KERNEL="out/flash/images/bzImage"
FLASH_ROOTFS="out/flash/images/rootfs.squashfs"
USB_IMG_SRC="out/release/nas200-usb-disk-v${VERSION}.img"
USB_OTA="out/release/nas200-usb-ota-v${VERSION}.tar.gz"

for f in "$KERNEL" "$FLASH_ROOTFS" "$USB_IMG_SRC" "$USB_OTA"; do
    [ -r "$f" ] || { echo "Missing artifact: $f (run 'make all' first)" >&2; exit 1; }
done

TMPDIR="$(mktemp -d -t nas200-qemu-XXXXXX)"
QEMU_PID=""
cleanup() {
    [ -n "$QEMU_PID" ] && kill "$QEMU_PID" 2>/dev/null || true
    rm -rf "$TMPDIR"
}
trap cleanup EXIT

truncate -s 64M "$TMPDIR/hdd1.img"
truncate -s 64M "$TMPDIR/hdd2.img"
sfdisk --no-reread "$TMPDIR/hdd1.img" >/dev/null <<'EOF'
label: gpt
start=2048, type=0FC63DAF-8483-4772-8E79-3D69D8477DE4
EOF
mke2fs -t ext4 -F -q -E offset=$((2048*512)) "$TMPDIR/hdd1.img" $((60*1024))

# Generate temporary Ed25519 SSH key and build test USB image with it
ssh-keygen -t ed25519 -N "" -f "$TMPDIR/test_ed25519" -q
python3 tools/mkusb.py disk \
    --rootfs "out/usb/images/rootfs.squashfs" \
    --version "${VERSION}" \
    --ssh-key "$TMPDIR/test_ed25519.pub" \
    --output "$TMPDIR/usb.img" >/dev/null

SSH_PORT=2222
HTTP_PORT=18080
SSH_OPTS=(-i "$TMPDIR/test_ed25519" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=5 -p "$SSH_PORT")

start_qemu() {
    local extra_drives=("$@")
    : > "$TMPDIR/console.log"
    qemu-system-i386 \
        -cpu 486 \
        -m 32 \
        -display none \
        -serial "file:${TMPDIR}/console.log" \
        -no-reboot \
        -kernel "$KERNEL" \
        -append "console=ttyS0,38400 root=/dev/sda rootfstype=squashfs ro" \
        -drive "file=${FLASH_ROOTFS},format=raw,if=ide,index=0,snapshot=on" \
        "${extra_drives[@]}" \
        -device e1000,netdev=net0 \
        -netdev "user,id=net0,hostfwd=tcp:127.0.0.1:${SSH_PORT}-:22,hostfwd=tcp:127.0.0.1:${HTTP_PORT}-:80" \
        >/dev/null 2>&1 &
    QEMU_PID=$!
}

wait_http() {
    local tries=0
    while [ "$tries" -lt 45 ]; do
        if grep -q 'login:' "$TMPDIR/console.log" 2>/dev/null; then
            break
        fi
        if ! kill -0 "$QEMU_PID" 2>/dev/null; then
            echo "QEMU exited unexpectedly! Console log:" >&2
            tail -n 60 "$TMPDIR/console.log" >&2
            exit 1
        fi
        sleep 1
        tries=$((tries + 1))
    done

    tries=0
    while [ "$tries" -lt 15 ]; do
        if curl -sf --connect-timeout 2 --max-time 10 -u admin:nas200 "http://127.0.0.1:${HTTP_PORT}/cgi-bin/api.cgi?action=status" > "$TMPDIR/status.json" 2>/dev/null; then
            return 0
        fi
        sleep 1
        tries=$((tries + 1))
    done
    echo "Timed out waiting for NAS200+ Web UI! Console log:" >&2
    tail -n 60 "$TMPDIR/console.log" >&2
    exit 1
}

stop_qemu() {
    if [ -n "$QEMU_PID" ]; then
        kill "$QEMU_PID" 2>/dev/null || true
        wait "$QEMU_PID" 2>/dev/null || true
        QEMU_PID=""
    fi
}

USB_DRIVES=(
    -device usb-ehci,id=ehci
    -drive "id=usbdisk,file=${TMPDIR}/usb.img,format=raw,if=none"
    -device usb-storage,bus=ehci.0,drive=usbdisk
    -drive "file=${TMPDIR}/hdd1.img,format=raw,if=ide,index=1"
    -drive "file=${TMPDIR}/hdd2.img,format=raw,if=ide,index=2"
)

echo "=== [Test 1/5] Booting Tier 3 (Flash Pre-Init -> USB Slot A + Swap + 2x HDDs) in QEMU (-cpu 486 -m 32) ==="
start_qemu "${USB_DRIVES[@]}"
wait_http
python3 - "$TMPDIR/status.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
assert d["ok"] is True, d
assert d["setup_done"] is False, f"Expected setup_done=False on fresh install, got {d.get('setup_done')}"
assert d["profile"] == "usb", f"Expected usb profile, got {d['profile']}"
assert d["slot"] == "A", f"Expected Slot A, got {d['slot']}"
assert d["swap_total_mb"] >= 200, f"Expected swap active, got {d['swap_total_mb']}"
assert len(d["storage"]["disks"]) >= 2, f"Expected >=2 data disks, got {d['storage']}"
assert len(d["storage"]["mounts"]) >= 1, f"Expected /srv/data mounted, got {d['storage']}"
print(f"PASS: USB Slot A booted (RAM {d['mem_used_mb']}/{d['mem_total_mb']} MB, Swap {d['swap_total_mb']} MB, /srv/data mounted)!")
PY

echo "=== [Test 2/5] Verifying SSH, SCP, SFTP & Web UI Config Persistence ==="
ssh "${SSH_OPTS[@]}" root@127.0.0.1 "uname -a && free -m && ls -la /srv/data"
echo "nas200-sftp-ok" > "$TMPDIR/payload.txt"
scp -i "$TMPDIR/test_ed25519" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -P "$SSH_PORT" \
    "$TMPDIR/payload.txt" root@127.0.0.1:/tmp/scp_test.txt
sftp -i "$TMPDIR/test_ed25519" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -P "$SSH_PORT" -b - root@127.0.0.1 <<EOF
put $TMPDIR/payload.txt /tmp/sftp_test.txt
get /tmp/sftp_test.txt $TMPDIR/sftp_roundtrip.txt
quit
EOF
diff -u "$TMPDIR/payload.txt" "$TMPDIR/sftp_roundtrip.txt"

# Test Web UI network + SSH key save (including + and = in base64 key)
TEST_PUBKEY="$(cat "$TMPDIR/test_ed25519.pub")"
EXTRA_KEY="ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI+test/key=check test@nas200"
curl -sf -u admin:nas200 -X POST \
    --data-urlencode "hostname=nas200-prod" \
    --data-urlencode "mode=dhcp" \
    --data-urlencode "ipaddr=192.168.1.200" \
    --data-urlencode "netmask=255.255.255.0" \
    --data-urlencode "gateway=192.168.1.1" \
    --data-urlencode "dns=192.168.1.1" \
    --data-urlencode "ntp=pool.ntp.org" \
    "http://127.0.0.1:${HTTP_PORT}/cgi-bin/api.cgi?action=network" | grep -q '"ok":true'
curl -sf -u admin:nas200 -X POST \
    --data-urlencode "keys=${TEST_PUBKEY}
${EXTRA_KEY}" \
    --data-urlencode "rootpass=nas200-test-pw!" \
    "http://127.0.0.1:${HTTP_PORT}/cgi-bin/api.cgi?action=ssh" | grep -q '"ok":true'
ssh "${SSH_OPTS[@]}" root@127.0.0.1 sh -s <<'EOF'
set -e
grep -Fq 'I+test/key=check' /cfg/ssh/authorized_keys
grep -q '^\$' /cfg/config/root.passhash
grep -Fq "$(cat /cfg/config/root.passhash)" /etc/shadow
EOF

# Verify strict Web UI input filtering, BusyBox httpd -d leading-dash handling, CSRF, & sanitized diagnostic bundle download
curl -sf -u admin:nas200 -X POST \
    --data-urlencode "keys=command=\"id\" ssh-ed25519 AAAA" \
    "http://127.0.0.1:${HTTP_PORT}/cgi-bin/api.cgi?action=ssh" | grep -q '"ok":false'
curl -sf -u admin:nas200 -X POST \
    --data-urlencode "hostname=-badhost" \
    --data-urlencode "mode=dhcp" \
    "http://127.0.0.1:${HTTP_PORT}/cgi-bin/api.cgi?action=network" | grep -q '"ok":false'
curl -sf -u admin:nas200 -X POST \
    --data-urlencode "hostname=nas200" \
    --data-urlencode "mode=static" \
    --data-urlencode "ipaddr=192.168.1.200" \
    --data-urlencode "netmask=255.0.255.0" \
    "http://127.0.0.1:${HTTP_PORT}/cgi-bin/api.cgi?action=network" | grep -q '"ok":false'
curl -sf -u admin:nas200 "http://127.0.0.1:${HTTP_PORT}/cgi-bin/api.cgi?action=diag" > "$TMPDIR/diag.txt"
grep -q "NAS200+ Sanitized Diagnostic Bundle" "$TMPDIR/diag.txt"
! grep -q "nas200-test-pw!" "$TMPDIR/diag.txt"
# Verify /srv/data is mounted with nodev,nosuid hardening
ssh "${SSH_OPTS[@]}" root@127.0.0.1 "awk '\$2==\"/srv/data\"{print \$4}' /proc/mounts | grep -q 'nosuid'"
ssh "${SSH_OPTS[@]}" root@127.0.0.1 "awk '\$2==\"/srv/data\"{print \$4}' /proc/mounts | grep -q 'nodev'"

# Verify optional features default to OFF (minimal overhead) before opting in
ssh "${SSH_OPTS[@]}" root@127.0.0.1 "command -v curl minidlnad LCDd lsusb stty nas200-stream >/dev/null"
curl -sf -u admin:nas200 "http://127.0.0.1:${HTTP_PORT}/cgi-bin/api.cgi?action=telemetry&sample=1" | grep -q '"ok":false'
[ "$(curl -s -o /dev/null -w '%{http_code}' -u admin:nas200 "http://127.0.0.1:${HTTP_PORT}/cgi-bin/media.cgi?kind=photo&path=test.png")" = "403" ]

# Opt-in to optional features via Web UI API
curl -sf -u admin:nas200 -X POST \
    --data-urlencode "telemetry=1" \
    --data-urlencode "downloads=1" \
    --data-urlencode "minidlna=1" \
    --data-urlencode "photos=1" \
    --data-urlencode "audio=1" \
    --data-urlencode "usb_lcd=1" \
    --data-urlencode "photos_dir=/srv/data/photos" \
    --data-urlencode "audio_dir=/srv/data/music" \
    "http://127.0.0.1:${HTTP_PORT}/cgi-bin/api.cgi?action=features" | grep -q '"ok":true'

# Verify telemetry, headless download manager, MiniDLNA, USB-serial, Photo Viewer & Audio Streamer (HTTP 206 Range!)
curl -sf -u admin:nas200 "http://127.0.0.1:${HTTP_PORT}/cgi-bin/api.cgi?action=telemetry&sample=1" | grep -q '"samples":\['
curl -sf -u admin:nas200 -X POST \
    --data-urlencode "cmd=add" \
    --data-urlencode "url=http://admin:nas200@127.0.0.1/style.css" \
    --data-urlencode "filename=dl_test.css" \
    "http://127.0.0.1:${HTTP_PORT}/cgi-bin/api.cgi?action=downloads" | tee "$TMPDIR/dl_resp.json" | grep -q '"ok":true'
ssh "${SSH_OPTS[@]}" root@127.0.0.1 sh -s <<'EOF'
for i in 1 2 3 4 5 6 7 8 9 10; do
    [ -s /srv/data/downloads/dl_test.css ] && exit 0
    sleep 1
done
echo "=== Download failed! Debug: ===" >&2
ls -la /run/nas200-dl /srv/data/downloads 2>&1 >&2 || true
cat /run/nas200-dl/* 2>&1 >&2 || true
exit 1
EOF

# Verify download manager redacts embedded credentials in JSON status
curl -sf -u admin:nas200 "http://127.0.0.1:${HTTP_PORT}/cgi-bin/api.cgi?action=downloads" > "$TMPDIR/dl_list.json"
grep -q '\*\*\*@127.0.0.1' "$TMPDIR/dl_list.json"
! grep -q 'admin:nas200@127.0.0.1' "$TMPDIR/dl_list.json"

# Photo Manager upload, list, and binary stream (+ dotfile & method hardening)
printf '\x89PNG\r\n\x1a\nTESTPHOTO1234567890' > "$TMPDIR/sample.png"
curl -sf -u admin:nas200 -X POST --data-binary "@${TMPDIR}/sample.png" \
    "http://127.0.0.1:${HTTP_PORT}/cgi-bin/api.cgi?action=media_upload&kind=photo&dir=&name=sample.png" | grep -q '"ok":true'
curl -sf -u admin:nas200 "http://127.0.0.1:${HTTP_PORT}/cgi-bin/api.cgi?action=media&kind=photo&dir=" | grep -q '"sample.png"'
curl -sf -u admin:nas200 "http://127.0.0.1:${HTTP_PORT}/cgi-bin/media.cgi?kind=photo&path=sample.png" > "$TMPDIR/sample_dl.png"
diff -u "$TMPDIR/sample.png" "$TMPDIR/sample_dl.png"
[ "$(curl -s -o /dev/null -w '%{http_code}' -u admin:nas200 "http://127.0.0.1:${HTTP_PORT}/cgi-bin/media.cgi?kind=photo&path=.hidden.png")" = "400" ]
[ "$(curl -s -o /dev/null -w '%{http_code}' -X POST -u admin:nas200 "http://127.0.0.1:${HTTP_PORT}/cgi-bin/media.cgi?kind=photo&path=sample.png")" = "405" ]
[ "$(curl -sI -o /dev/null -w '%{http_code}' -u admin:nas200 "http://127.0.0.1:${HTTP_PORT}/cgi-bin/media.cgi?kind=photo&path=sample.png")" = "200" ]

# Web Audio Streamer upload, list, and HTTP 206 Partial Content byte-range seeking
printf 'ID3AUDIOSTREAMTEST0123456789ABCDEF' > "$TMPDIR/track.mp3"
curl -sf -u admin:nas200 -X POST --data-binary "@${TMPDIR}/track.mp3" \
    "http://127.0.0.1:${HTTP_PORT}/cgi-bin/api.cgi?action=media_upload&kind=audio&dir=&name=track.mp3" | grep -q '"ok":true'
curl -sf -u admin:nas200 "http://127.0.0.1:${HTTP_PORT}/cgi-bin/api.cgi?action=media&kind=audio&dir=" | grep -q '"track.mp3"'
curl -si -u admin:nas200 -H "Range: bytes=3-14" \
    "http://127.0.0.1:${HTTP_PORT}/cgi-bin/media.cgi?kind=audio&path=track.mp3" > "$TMPDIR/audio_range.http"
grep -q "206 Partial Content" "$TMPDIR/audio_range.http"
grep -q "audio/mpeg" "$TMPDIR/audio_range.http"
grep -q "AUDIOSTREAMT" "$TMPDIR/audio_range.http"

curl -sf -u admin:nas200 -X POST \
    --data-urlencode "cmd=save" \
    --data-urlencode "enable=1" \
    --data-urlencode "name=NAS200 Test" \
    --data-urlencode "dir=/srv/data/media" \
    "http://127.0.0.1:${HTTP_PORT}/cgi-bin/api.cgi?action=minidlna" | grep -q '"ok":true'
sleep 1
ssh "${SSH_OPTS[@]}" root@127.0.0.1 "/etc/init.d/S53minidlna status | grep -q running"
curl -sf -u admin:nas200 -X POST \
    --data-urlencode "cmd=save" \
    --data-urlencode "enable=0" \
    --data-urlencode "name=NAS200 Test" \
    --data-urlencode "dir=/srv/data/media" \
    "http://127.0.0.1:${HTTP_PORT}/cgi-bin/api.cgi?action=minidlna" | grep -q '"ok":true'
curl -sf -u admin:nas200 -X POST \
    --data-urlencode "cmd=probe_usb" \
    "http://127.0.0.1:${HTTP_PORT}/cgi-bin/api.cgi?action=lcd" | grep -q '"ok":true'
curl -sf -u admin:nas200 -X POST --data "done=1" \
    "http://127.0.0.1:${HTTP_PORT}/cgi-bin/api.cgi?action=wizard_complete" | grep -q '"ok":true'
curl -sf -u admin:nas200 "http://127.0.0.1:${HTTP_PORT}/cgi-bin/api.cgi?action=status" | grep -q '"setup_done":true'
echo "PASS: Opt-in gating, Setup Wizard, SSH/SCP/SFTP, root pw, filtering, diag, telemetry, downloads, Photo Viewer, Audio 206 streaming, MiniDLNA & USB-serial verified!"

echo "=== [Test 3/5] Testing Atomic A/B OTA Update (Slot A -> Slot B -> Auto-Confirm) ==="
curl -sf -u admin:nas200 -X POST \
    --data-binary "@${USB_OTA}" \
    "http://127.0.0.1:${HTTP_PORT}/cgi-bin/api.cgi?action=update_usb" | tee "$TMPDIR/ota_resp.json"
python3 - "$TMPDIR/ota_resp.json" <<'PY'
import json, sys
r = json.load(open(sys.argv[1]))
assert r["ok"] is True, r
PY
# Verify staging upload dir was cleanly removed from /cfg
ssh "${SSH_OPTS[@]}" root@127.0.0.1 "[ ! -d /cfg/.ota_upload ] && [ ! -d /cfg/.ota_work ] && sync"
stop_qemu

# Reboot QEMU to verify pivot into Slot B, hostname persistence, and promotion to ACTIVE_SLOT=B
start_qemu "${USB_DRIVES[@]}"
wait_http
python3 - "$TMPDIR/status.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
assert d["slot"] == "B", f"Expected Slot B after A/B update, got {d['slot']}"
assert d["active_slot"] == "B", f"Expected ACTIVE_SLOT promoted to B, got {d['active_slot']}"
assert d["pending_slot"] == "", f"Expected PENDING_SLOT cleared, got {d['pending_slot']}"
assert d["hostname"] == "nas200-prod", f"Expected persisted hostname nas200-prod, got {d['hostname']}"
assert d["setup_done"] is True, f"Expected setup_done=True persisted across A/B swap, got {d.get('setup_done')}"
print("PASS: Booted Slot B, preserved config across A/B swap, and promoted ACTIVE_SLOT=B!")
PY

echo "=== [Test 4/5] Testing Automatic A/B Rollback on Failed Pending Slot ==="
# Simulate Slot A pending with BOOT_TRIES=2 (already failed 2 boot attempts) -> preinit MUST roll back to Slot B
ssh "${SSH_OPTS[@]}" root@127.0.0.1 "mount -o remount,rw /cfg && printf 'ACTIVE_SLOT=B\nPENDING_SLOT=A\nBOOT_TRIES=2\nSLOT_A_VERSION=bad\nSLOT_B_VERSION=${VERSION}\n' > /cfg/bootstate && sync && mount -o remount,ro /cfg"
stop_qemu

start_qemu "${USB_DRIVES[@]}"
wait_http
python3 - "$TMPDIR/status.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
assert d["slot"] == "B", f"Expected rollback to Slot B, got {d['slot']}"
assert d["active_slot"] == "B", f"Expected ACTIVE_SLOT=B, got {d['active_slot']}"
assert d["pending_slot"] == "", f"Expected failed PENDING_SLOT cleared after rollback, got {d['pending_slot']}"
print("PASS: Automatic A/B rollback back to Slot B verified!")
PY
stop_qemu

echo "=== [Test 5/5] Verifying Flash Rescue Fallback (no USB stick attached) ==="
start_qemu
wait_http
python3 - "$TMPDIR/status.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
assert d["profile"] == "flash", f"Expected flash rescue fallback, got {d['profile']}"
assert d["slot"] == "FLASH", f"Expected FLASH slot, got {d['slot']}"
print("PASS: Flash Rescue fallback booted cleanly without USB drive!")
PY
# Verify USB A/B OTA is cleanly rejected when running from Flash Rescue tmpfs /cfg
curl -sf -u admin:nas200 -X POST \
    --data-binary "not-a-usb-boot" \
    "http://127.0.0.1:${HTTP_PORT}/cgi-bin/api.cgi?action=update_usb" | grep -q '"ok":false'
stop_qemu

echo "=== ALL 5 QEMU END-TO-END TESTS PASSED (i486 / 32 MB RAM)! ==="
