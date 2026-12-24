#!/bin/sh
set -eu

TARGET_DIR="$1"
PROFILE="${2:-flash}"
VERSION="${NAS200_VERSION:-$(cat /work/VERSION 2>/dev/null || echo 0.3.0)}"
BUILD_DATE="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

# Ensure mountpoints exist inside read-only SquashFS rootfs
mkdir -p \
    "${TARGET_DIR}/cfg" \
    "${TARGET_DIR}/srv/data" \
    "${TARGET_DIR}/mnt/cfg" \
    "${TARGET_DIR}/mnt/newroot" \
    "${TARGET_DIR}/oldroot" \
    "${TARGET_DIR}/root/.ssh"

# Remove conflicting stock Buildroot init scripts (we manage network, dropbear, seedrng, and opt-in minidlna cleanly)
rm -f "${TARGET_DIR}/etc/init.d/S50dropbear" \
      "${TARGET_DIR}/etc/init.d/S40network" \
      "${TARGET_DIR}/etc/init.d/S01seedrng" \
      "${TARGET_DIR}/etc/init.d/S20seedrng" \
      "${TARGET_DIR}/etc/init.d/S50crond" \
      "${TARGET_DIR}/etc/init.d/S60minidlnad"

# Make Dropbear keys, root authorized_keys, and /etc/resolv.conf work cleanly on RO SquashFS
# (/etc/shadow stays a real file for Buildroot makedevs and is bind-mounted over /run/shadow at boot)
rm -rf "${TARGET_DIR}/etc/dropbear"
ln -s /run/dropbear "${TARGET_DIR}/etc/dropbear"
ln -sf /run/root_authorized_keys "${TARGET_DIR}/root/.ssh/authorized_keys"

if [ -L "${TARGET_DIR}/etc/shadow" ] && [ -f "${TARGET_DIR}/etc/shadow.default" ]; then
    rm -f "${TARGET_DIR}/etc/shadow"
    mv "${TARGET_DIR}/etc/shadow.default" "${TARGET_DIR}/etc/shadow"
fi
rm -f "${TARGET_DIR}/etc/resolv.conf"
ln -s /tmp/resolv.conf "${TARGET_DIR}/etc/resolv.conf"

# In Flash Rescue profile, make /sbin/nas200-preinit PID 1 so it can cleanly pivot_root to USB A/B
if [ "${PROFILE}" = "flash" ] && [ -x "${TARGET_DIR}/sbin/nas200-preinit" ]; then
    ln -sf nas200-preinit "${TARGET_DIR}/sbin/init"
fi

# Stamp version metadata and build epoch (used by nas200-ntp dead-RTC sanity floor)
cat > "${TARGET_DIR}/etc/nas200-release" <<EOF
NAS200_VERSION=${VERSION}
NAS200_PROFILE=${PROFILE}
NAS200_BUILD_DATE=${BUILD_DATE}
EOF
date -u +%s > "${TARGET_DIR}/etc/nas200-build-epoch"

# Symlink /etc/exports -> /run/exports for optional NFSv3 on RO SquashFS
rm -f "${TARGET_DIR}/etc/exports"
ln -s /run/exports "${TARGET_DIR}/etc/exports"

# Sync minimal Web UI into /www
if [ -d "/work/webui" ]; then
    rm -rf "${TARGET_DIR}/www"
    mkdir -p "${TARGET_DIR}/www"
    cp -a /work/webui/. "${TARGET_DIR}/www/"
    chmod 755 "${TARGET_DIR}/www/cgi-bin/"*.cgi 2>/dev/null || true
fi

# Ensure scripts are executable
chmod 755 "${TARGET_DIR}/etc/init.d/"* 2>/dev/null || true
chmod 755 "${TARGET_DIR}/usr/sbin/nas200-"* 2>/dev/null || true
chmod 755 "${TARGET_DIR}/usr/share/udhcpc/default.script.d/"* 2>/dev/null || true
chmod 755 "${TARGET_DIR}/sbin/nas200-preinit" 2>/dev/null || true
chmod 700 "${TARGET_DIR}/root/.ssh"
