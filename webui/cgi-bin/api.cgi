#!/bin/sh
# Minimal POSIX-sh CGI API for NAS200+ Web UI (BusyBox httpd)

set -u
export PATH=/usr/sbin:/usr/bin:/sbin:/bin

printf 'Content-Type: application/json\r\nCache-Control: no-store\r\n\r\n'

json_esc() {
    printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g; s/\r//g; s/\t/\\t/g' | awk '{printf "%s%s", (NR>1?"\\n":""), $0}'
}

urldecode() {
    # BusyBox httpd -d decodes application/x-www-form-urlencoded cleanly!
    httpd -d "$1" 2>/dev/null || printf '%s' "$1"
}

get_qs() {
    printf '%s' "${QUERY_STRING:-}" | tr '&' '\n' | sed -n "s/^$1=//p" | head -n 1
}

get_form() {
    raw="$(printf '%s' "$POST_DATA" | tr '&' '\n' | sed -n "s/^$1=//p" | head -n 1)"
    urldecode "$raw"
}

remount_cfg() {
    grep -q ' /cfg ' /proc/mounts && mount -o "remount,$1" /cfg 2>/dev/null || true
}

ACTION="$(get_qs action)"

case "$ACTION" in
    status)
        NAS200_VERSION="dev"
        NAS200_PROFILE="flash"
        [ -r /etc/nas200-release ] && . /etc/nas200-release
        ACTIVE_SLOT="A"; PENDING_SLOT=""; SLOT_A_VERSION="-"; SLOT_B_VERSION="-"
        [ -r /cfg/bootstate ] && . /cfg/bootstate
        BOOTED_SLOT="$(cat /run/booted_slot 2>/dev/null || echo "$ACTIVE_SLOT")"

        MODE="dhcp"; HOSTNAME="$(hostname)"; IPADDR=""; NETMASK=""; GATEWAY=""; DNS=""; NTP_SERVER=""
        [ -r /cfg/config/network.conf ] && . /cfg/config/network.conf

        PASSWORD_AUTH="yes"
        [ -r /cfg/config/ssh.conf ] && . /cfg/config/ssh.conf
        KEYS="$(cat /cfg/ssh/authorized_keys 2>/dev/null || true)"

        CUR_IP="$(ip -4 addr show eth0 2>/dev/null | awk '/inet / {print $2; exit}')"
        CUR_MAC="$(cat /sys/class/net/eth0/address 2>/dev/null || echo "n/a")"
        UPTIME="$(uptime | sed 's/^ *//')"
        MEM_TOT="$(awk '/MemTotal:/ {print int($2/1024)}' /proc/meminfo)"
        MEM_AVAIL="$(awk '/MemAvailable:/ {print int($2/1024)}' /proc/meminfo)"
        MEM_USED=$(( MEM_TOT - MEM_AVAIL ))
        SWP_TOT="$(awk '/SwapTotal:/ {print int($2/1024)}' /proc/meminfo)"
        SWP_FREE="$(awk '/SwapFree:/ {print int($2/1024)}' /proc/meminfo)"
        SWP_USED=$(( SWP_TOT - SWP_FREE ))
        FAN="$(nas200-hw fan status 2>/dev/null || echo "on")"
        STORAGE_JSON="$(nas200-storage json 2>/dev/null || echo '{"disks":[],"mounts":[],"mdstat":""}')"

        printf '{"ok":true,"version":"%s","profile":"%s","slot":"%s","kernel":"%s","hostname":"%s","ip":"%s","mac":"%s","uptime":"%s","mem_used_mb":%d,"mem_total_mb":%d,"swap_used_mb":%d,"swap_total_mb":%d,"fan":"%s","active_slot":"%s","pending_slot":"%s","slot_a_ver":"%s","slot_b_ver":"%s","net":{"mode":"%s","hostname":"%s","ipaddr":"%s","netmask":"%s","gateway":"%s","dns":"%s","ntp":"%s"},"ssh":{"password_auth":"%s","keys":"%s"},"storage":%s}\n' \
            "$(json_esc "$NAS200_VERSION")" \
            "$(json_esc "$NAS200_PROFILE")" \
            "$(json_esc "$BOOTED_SLOT")" \
            "$(json_esc "$(uname -r)")" \
            "$(json_esc "$(hostname)")" \
            "$(json_esc "${CUR_IP:-none}")" \
            "$(json_esc "$CUR_MAC")" \
            "$(json_esc "$UPTIME")" \
            "$MEM_USED" "$MEM_TOT" "$SWP_USED" "$SWP_TOT" \
            "$(json_esc "$FAN")" \
            "$(json_esc "$ACTIVE_SLOT")" \
            "$(json_esc "$PENDING_SLOT")" \
            "$(json_esc "$SLOT_A_VERSION")" \
            "$(json_esc "$SLOT_B_VERSION")" \
            "$(json_esc "$MODE")" \
            "$(json_esc "$HOSTNAME")" \
            "$(json_esc "$IPADDR")" \
            "$(json_esc "$NETMASK")" \
            "$(json_esc "$GATEWAY")" \
            "$(json_esc "$DNS")" \
            "$(json_esc "$NTP_SERVER")" \
            "$(json_esc "$PASSWORD_AUTH")" \
            "$(json_esc "$KEYS")" \
            "$STORAGE_JSON"
        ;;

    network)
        POST_DATA="$(cat)"
        host="$(get_form hostname | tr -cd 'A-Za-z0-9._-')"
        mode="$(get_form mode)"
        ipaddr="$(get_form ipaddr | tr -cd '0-9.')"
        netmask="$(get_form netmask | tr -cd '0-9.')"
        gw="$(get_form gateway | tr -cd '0-9.')"
        dns="$(get_form dns | tr -cd '0-9.')"
        ntp="$(get_form ntp | tr -cd 'A-Za-z0-9._-')"
        [ "$mode" = "static" ] || mode="dhcp"
        [ -n "$host" ] || host="nas200"

        remount_cfg rw
        mkdir -p /cfg/config
        cat > /cfg/config/network.conf <<EOF
MODE=${mode}
HOSTNAME=${host}
IPADDR=${ipaddr:-192.168.1.200}
NETMASK=${netmask:-255.255.255.0}
GATEWAY=${gw}
DNS=${dns}
NTP_SERVER=${ntp}
EOF
        sync
        remount_cfg ro
        hostname "$host" 2>/dev/null || true
        printf '{"ok":true,"message":"Network configuration saved. Reboot to apply IP changes."}\n'
        ;;

    ssh)
        POST_DATA="$(cat)"
        keys="$(get_form keys)"
        rpass="$(get_form rootpass)"
        wpass="$(get_form webpass)"
        keyonly="$(get_form keyonly)"

        remount_cfg rw
        mkdir -p /cfg/ssh /cfg/config
        printf '%s\n' "$keys" | sed '/^[[:space:]]*$/d' > /cfg/ssh/authorized_keys
        chmod 600 /cfg/ssh/authorized_keys
        cp -f /cfg/ssh/authorized_keys /run/root_authorized_keys
        chmod 600 /run/root_authorized_keys

        if [ "$keyonly" = "on" ] && [ -s /cfg/ssh/authorized_keys ]; then
            printf 'PASSWORD_AUTH=no\n' > /cfg/config/ssh.conf
        else
            printf 'PASSWORD_AUTH=yes\n' > /cfg/config/ssh.conf
        fi

        if [ -n "$rpass" ]; then
            printf 'root:%s\n' "$rpass" | chpasswd 2>/dev/null || true
            awk -F: '$1=="root"{print $2}' /run/shadow > /cfg/config/root.passhash
            chmod 600 /cfg/config/root.passhash
        fi

        if [ -n "$wpass" ]; then
            hash="$(httpd -m "$wpass" 2>/dev/null || printf '%s' "$wpass")"
            printf '/:admin:%s\n' "$hash" > /cfg/config/httpd.conf
            chmod 600 /cfg/config/httpd.conf
            cp -f /cfg/config/httpd.conf /run/httpd.conf
            chmod 600 /run/httpd.conf
            (sleep 1; /etc/init.d/S60webui restart) >/dev/null 2>&1 &
        fi
        sync
        remount_cfg ro
        /etc/init.d/S40dropbear restart >/dev/null 2>&1 || true
        printf '{"ok":true,"message":"SSH & Web access updated."}\n'
        ;;

    storage)
        POST_DATA="$(cat)"
        cmd="$(get_form cmd)"
        if [ "$cmd" = "mount" ]; then
            out="$(nas200-storage mount 2>&1)"
            printf '{"ok":true,"message":"%s"}\n' "$(json_esc "${out:-Storage scan complete}")"
        else
            printf '{"ok":false,"message":"Unknown storage action"}\n'
        fi
        ;;

    power)
        POST_DATA="$(cat)"
        cmd="$(get_form cmd)"
        case "$cmd" in
            fan_toggle)
                cur="$(nas200-hw fan status)"
                if [ "$cur" = "on" ]; then
                    nas200-hw fan off
                    printf '{"ok":true,"message":"Fan turned OFF"}\n'
                else
                    nas200-hw fan on
                    printf '{"ok":true,"message":"Fan turned ON"}\n'
                fi
                ;;
            reboot)
                printf '{"ok":true,"message":"Rebooting NAS200+..."}\n'
                (sleep 1; nas200-storage umount; sync; reboot) >/dev/null 2>&1 &
                ;;
            poweroff)
                printf '{"ok":true,"message":"Powering off NAS200+..."}\n'
                (sleep 1; nas200-hw poweroff) >/dev/null 2>&1 &
                ;;
            *)
                printf '{"ok":false,"message":"Unknown power command"}\n'
                ;;
        esac
        ;;

    update_usb|update_flash)
        target="${ACTION#update_}"
        remount_cfg rw
        mkdir -p /cfg/.ota_upload
        upload_file="/cfg/.ota_upload/bundle.tar.gz"
        # Stream POST body directly to disk-backed /cfg (never 32 MB RAM tmpfs!)
        cat > "$upload_file"
        sync
        if out="$(nas200-update "$target" "$upload_file" 2>&1)"; then
            remount_cfg rw
            rm -rf /cfg/.ota_upload
            sync
            remount_cfg ro
            printf '{"ok":true,"message":"%s"}\n' "$(json_esc "$out")"
        else
            remount_cfg rw
            rm -rf /cfg/.ota_upload
            sync
            remount_cfg ro
            printf '{"ok":false,"message":"%s"}\n' "$(json_esc "$out")"
        fi
        ;;

    *)
        printf '{"ok":false,"message":"Unknown action"}\n'
        ;;
esac
