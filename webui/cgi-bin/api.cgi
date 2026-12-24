#!/bin/sh
# Hardened POSIX-sh CGI API for NAS200+ Web UI (BusyBox httpd, private LAN only)

set -u
export PATH=/usr/sbin:/usr/bin:/sbin:/bin

MAX_FORM_BYTES=65536

send_json_headers() {
    printf 'Content-Type: application/json\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\nX-Frame-Options: DENY\r\nReferrer-Policy: no-referrer\r\nContent-Security-Policy: default-src '\''none'\''\r\n\r\n'
}

json_esc() {
    printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g; s/\r//g; s/\t/\\t/g' | awk '{printf "%s%s", (NR>1?"\\n":""), $0}'
}

urldecode() {
    # BusyBox httpd -d decodes application/x-www-form-urlencoded cleanly; strip NUL/control chars except LF
    if command -v httpd >/dev/null 2>&1 && dec="$(httpd -d "$1" 2>/dev/null)"; then
        printf '%s' "$dec" | tr -d '\000-\010\013-\037\177'
    else
        printf '%s' "$1" | awk '
            BEGIN { for (i = 0; i < 256; i++) hex[sprintf("%02X", i)] = hex[sprintf("%02x", i)] = sprintf("%c", i) }
            {
                gsub(/\+/, " ")
                out = ""
                while (match($0, /%[0-9A-Fa-f][0-9A-Fa-f]/)) {
                    out = out substr($0, 1, RSTART - 1) hex[substr($0, RSTART + 1, 2)]
                    $0 = substr($0, RSTART + 3)
                }
                printf "%s%s", out, $0
            }
        ' | tr -d '\000-\010\013-\037\177'
    fi
}

get_qs() {
    printf '%s' "${QUERY_STRING:-}" | tr '&' '\n' | sed -n "s/^$1=//p" | head -n 1 | tr -cd 'A-Za-z0-9_-'
}

read_post() {
    clen="${CONTENT_LENGTH:-0}"
    case "$clen" in
        ""|*[!0-9]*) clen=0 ;;
    esac
    if [ "$clen" -gt "$MAX_FORM_BYTES" ]; then
        printf '{"ok":false,"message":"Request body too large (max %d bytes)."}\n' "$MAX_FORM_BYTES"
        exit 0
    fi
    if [ "$clen" -gt 0 ]; then
        POST_DATA="$(dd bs=1 count="$clen" 2>/dev/null | tr -d '\000')"
    else
        POST_DATA="$(head -c "$MAX_FORM_BYTES" | tr -d '\000')"
    fi
}

get_form() {
    raw="$(printf '%s' "${POST_DATA:-}" | tr '&' '\n' | sed -n "s/^$1=//p" | head -n 1)"
    urldecode "$raw"
}

remount_cfg() {
    grep -q ' /cfg ' /proc/mounts && mount -o "remount,$1" /cfg 2>/dev/null || true
}

# --- Strict Server-Side Input Validators ---
is_valid_hostname() {
    v="$1"
    [ -n "$v" ] && [ "${#v}" -le 63 ] || return 1
    case "$v" in
        -*|*-|*[!A-Za-z0-9-]*) return 1 ;;
    esac
    return 0
}

is_valid_ipv4() {
    v="$1"
    [ -n "$v" ] || return 1
    echo "$v" | awk -F. '
        NF != 4 { exit 1 }
        {
            for (i = 1; i <= 4; i++) {
                if ($i !~ /^[0-9]+$/ || length($i) > 3) exit 1
                if ($i + 0 < 0 || $i + 0 > 255) exit 1
            }
        }
    '
}

is_valid_host() {
    v="$1"
    [ -n "$v" ] && [ "${#v}" -le 128 ] || return 1
    # Block leading '-' to prevent CLI option injection into ntpd/sendmail
    case "$v" in
        -*|*-|*..*|*[!A-Za-z0-9._-]*) return 1 ;;
    esac
    return 0
}

is_valid_email() {
    v="$1"
    [ -n "$v" ] && [ "${#v}" -le 128 ] || return 1
    case "$v" in
        -*|*@*@*|*[!A-Za-z0-9._%+@-]*) return 1 ;;
        ?*@?*.?*) return 0 ;;
        *) return 1 ;;
    esac
}

is_valid_password() {
    v="$1"
    [ "${#v}" -ge 4 ] && [ "${#v}" -le 128 ] || return 1
    # Block leading '-' (protects httpd -m argv) and non-printable ASCII
    case "$v" in
        -*) return 1 ;;
    esac
    cleaned="$(printf '%s' "$v" | tr -cd '\040-\176')"
    [ "$cleaned" = "$v" ]
}

validate_ssh_keys() {
    # Every non-empty line must begin with a standard SSH public key algorithm (blocks command= option injection)
    printf '%s\n' "$1" | sed '/^[[:space:]]*$/d' | while IFS= read -r line; do
        case "$line" in
            "ssh-ed25519 "*|"ssh-rsa "*|"ecdsa-sha2-nistp256 "*|"ecdsa-sha2-nistp384 "*|"ecdsa-sha2-nistp521 "*|"sk-ssh-ed25519@openssh.com "*|"sk-ecdsa-sha2-nistp256@openssh.com "*)
                ;;
            *)
                exit 1
                ;;
        esac
    done
}

ACTION="$(get_qs action)"

# Sanitized Diagnostic Bundle download (plain text, excludes secrets/passwords/keys)
if [ "$ACTION" = "diag" ]; then
    printf 'Content-Type: text/plain; charset=utf-8\r\nContent-Disposition: attachment; filename="nas200-diag.txt"\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\nX-Frame-Options: DENY\r\nReferrer-Policy: no-referrer\r\n\r\n'
    echo "=== NAS200+ Sanitized Diagnostic Bundle ==="
    echo "Generated: $(date -u '+%Y-%m-%d %H:%M:%S UTC')"
    echo
    echo "--- Release & Boot Slot ---"
    cat /etc/nas200-release 2>/dev/null || true
    echo "BOOTED_SLOT=$(cat /run/booted_slot 2>/dev/null || echo unknown)"
    cat /cfg/bootstate 2>/dev/null || true
    echo
    echo "--- Kernel, Uptime & Memory ---"
    uname -a
    uptime
    free -m 2>/dev/null || head -n 16 /proc/meminfo
    cat /proc/swaps 2>/dev/null || true
    echo
    echo "--- Network & NTP ---"
    ip -4 addr show 2>/dev/null || ifconfig
    ip route 2>/dev/null || route -n
    echo "NTP: $(cat /run/nas200-ntp.status 2>/dev/null || echo unknown)"
    echo
    echo "--- Storage & RAID ---"
    nas200-storage status 2>/dev/null || true
    echo
    nas200-storage md-detail 2>/dev/null || true
    echo
    echo "--- Health Check ---"
    echo "STATUS: $(cat /run/nas200-health.status 2>/dev/null || echo unknown)"
    cat /run/nas200-health.log 2>/dev/null || true
    echo
    echo "--- Active Connections ---"
    netstat -tn 2>/dev/null | head -n 40 || true
    echo
    echo "--- Recent Syslog (last 100 lines) ---"
    logread 2>/dev/null | tail -n 100 || echo "(syslog buffer unavailable)"
    exit 0
fi

send_json_headers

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

        ALERT_EMAIL=""; ALERT_SMTP=""; ALERT_FROM="nas200@local"
        [ -r /cfg/config/health.conf ] && . /cfg/config/health.conf

        HEALTH_RAW="$(cat /run/nas200-health.status 2>/dev/null || echo 'OK|Health check pending...')"
        HEALTH_LVL="${HEALTH_RAW%%|*}"
        HEALTH_MSG="${HEALTH_RAW#*|}"

        NTP_RAW="$(cat /run/nas200-ntp.status 2>/dev/null || echo 'WAITING|NTP status pending...')"
        NTP_STATE="${NTP_RAW%%|*}"
        NTP_MSG="${NTP_RAW#*|}"

        UTC_TIME="$(date -u '+%Y-%m-%d %H:%M:%S UTC')"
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
        MD_DETAIL="$(nas200-storage md-detail 2>/dev/null || true)"

        MINIDLNA_ENABLE="0"; MINIDLNA_NAME="NAS200+ Media"; MINIDLNA_DIR="/srv/data/media"; MINIDLNA_PORT="8200"
        [ -r /cfg/config/minidlna.conf ] && . /cfg/config/minidlna.conf
        MINIDLNA_INST="0"; command -v minidlnad >/dev/null 2>&1 && MINIDLNA_INST="1"
        MINIDLNA_ST="$(/etc/init.d/S53minidlna status 2>/dev/null || echo "stopped")"

        LCD_MODE="off"; LCD_DEV="/dev/ttyUSB0"; LCD_BAUD="9600"; LCD_DRIVER="hd44780"; LCD_SIZE="16x2"
        [ -r /cfg/config/lcd.conf ] && . /cfg/config/lcd.conf
        LCDPROC_INST="0"; command -v LCDd >/dev/null 2>&1 && LCDPROC_INST="1"
        LCD_ST="$(/etc/init.d/S54lcd status 2>/dev/null || echo "stopped")"

        USB_HW_JSON="$(nas200-usb-hook json 2>/dev/null || echo '{"usb":[],"serial":[]}')"
        DL_JSON="$(nas200-dl json 2>/dev/null || echo '[]')"

        printf '{"ok":true,"version":"%s","profile":"%s","slot":"%s","kernel":"%s","hostname":"%s","ip":"%s","mac":"%s","uptime":"%s","utc_time":"%s","mem_used_mb":%d,"mem_total_mb":%d,"swap_used_mb":%d,"swap_total_mb":%d,"fan":"%s","active_slot":"%s","pending_slot":"%s","slot_a_ver":"%s","slot_b_ver":"%s","health":{"level":"%s","message":"%s"},"ntp":{"state":"%s","message":"%s"},"alerts":{"email":"%s","smtp":"%s","from":"%s"},"md_detail":"%s","minidlna":{"installed":%s,"enabled":"%s","status":"%s","name":"%s","dir":"%s","port":"%s"},"lcd":{"lcdproc":%s,"mode":"%s","status":"%s","dev":"%s","baud":"%s","driver":"%s","size":"%s"},"usb_hw":%s,"downloads":%s,"net":{"mode":"%s","hostname":"%s","ipaddr":"%s","netmask":"%s","gateway":"%s","dns":"%s","ntp":"%s"},"ssh":{"password_auth":"%s","keys":"%s"},"storage":%s}\n' \
            "$(json_esc "$NAS200_VERSION")" \
            "$(json_esc "$NAS200_PROFILE")" \
            "$(json_esc "$BOOTED_SLOT")" \
            "$(json_esc "$(uname -r)")" \
            "$(json_esc "$(hostname)")" \
            "$(json_esc "${CUR_IP:-none}")" \
            "$(json_esc "$CUR_MAC")" \
            "$(json_esc "$UPTIME")" \
            "$(json_esc "$UTC_TIME")" \
            "$MEM_USED" "$MEM_TOT" "$SWP_USED" "$SWP_TOT" \
            "$(json_esc "$FAN")" \
            "$(json_esc "$ACTIVE_SLOT")" \
            "$(json_esc "$PENDING_SLOT")" \
            "$(json_esc "$SLOT_A_VERSION")" \
            "$(json_esc "$SLOT_B_VERSION")" \
            "$(json_esc "$HEALTH_LVL")" \
            "$(json_esc "$HEALTH_MSG")" \
            "$(json_esc "$NTP_STATE")" \
            "$(json_esc "$NTP_MSG")" \
            "$(json_esc "$ALERT_EMAIL")" \
            "$(json_esc "$ALERT_SMTP")" \
            "$(json_esc "$ALERT_FROM")" \
            "$(json_esc "$MD_DETAIL")" \
            "$MINIDLNA_INST" "$(json_esc "$MINIDLNA_ENABLE")" "$(json_esc "$MINIDLNA_ST")" "$(json_esc "$MINIDLNA_NAME")" "$(json_esc "$MINIDLNA_DIR")" "$(json_esc "$MINIDLNA_PORT")" \
            "$LCDPROC_INST" "$(json_esc "$LCD_MODE")" "$(json_esc "$LCD_ST")" "$(json_esc "$LCD_DEV")" "$(json_esc "$LCD_BAUD")" "$(json_esc "$LCD_DRIVER")" "$(json_esc "$LCD_SIZE")" \
            "$USB_HW_JSON" \
            "$DL_JSON" \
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

    telemetry)
        if [ "$(get_qs sample)" = "1" ]; then
            nas200-telemetry sample >/dev/null 2>&1 || true
        fi
        SAMPLES="$(nas200-telemetry json 2>/dev/null || echo '[]')"
        printf '{"ok":true,"samples":%s}\n' "$SAMPLES"
        ;;

    downloads)
        if [ "${REQUEST_METHOD:-GET}" = "GET" ]; then
            JOBS="$(nas200-dl json 2>/dev/null || echo '[]')"
            printf '{"ok":true,"jobs":%s}\n' "$JOBS"
            exit 0
        fi
        read_post
        cmd="$(get_form cmd)"
        case "$cmd" in
            add)
                url="$(get_form url)"
                fname="$(get_form filename)"
                limit="$(get_form limit)"
                case "$url" in
                    http://?*|https://?*) ;;
                    *)
                        printf '{"ok":false,"message":"Invalid URL (must start with http:// or https://)."}\n'
                        exit 0
                        ;;
                esac
                if out="$(nas200-dl add "$url" "$fname" "$limit" 2>&1)"; then
                    printf '{"ok":true,"message":"%s"}\n' "$(json_esc "$out")"
                else
                    printf '{"ok":false,"message":"%s"}\n' "$(json_esc "$out")"
                fi
                ;;
            cancel)
                id="$(get_form id)"
                if out="$(nas200-dl cancel "$id" 2>&1)"; then
                    printf '{"ok":true,"message":"%s"}\n' "$(json_esc "$out")"
                else
                    printf '{"ok":false,"message":"%s"}\n' "$(json_esc "$out")"
                fi
                ;;
            clear)
                out="$(nas200-dl clear 2>&1)"
                printf '{"ok":true,"message":"%s"}\n' "$(json_esc "$out")"
                ;;
            *)
                printf '{"ok":false,"message":"Unknown download command"}\n'
                ;;
        esac
        ;;

    minidlna)
        read_post
        cmd="$(get_form cmd)"
        case "$cmd" in
            save)
                en="$(get_form enable)"
                name="$(get_form name)"
                mdir="$(get_form dir)"
                [ "$en" = "on" ] || [ "$en" = "1" ] && en="1" || en="0"
                [ -n "$name" ] || name="NAS200+ Media"
                [ -n "$mdir" ] || mdir="/srv/data/media"
                case "$name" in
                    *[!A-Za-z0-9\ ._+-]*)
                        printf '{"ok":false,"message":"Invalid MiniDLNA friendly name."}\n'
                        exit 0
                        ;;
                esac
                case "$mdir" in
                    /srv/*)
                        case "$mdir" in
                            *..*|*[!A-Za-z0-9/_.-]*)
                                printf '{"ok":false,"message":"Invalid MiniDLNA media directory."}\n'
                                exit 0
                                ;;
                        esac
                        ;;
                    *)
                        printf '{"ok":false,"message":"Media directory must be under /srv/."}\n'
                        exit 0
                        ;;
                esac
                remount_cfg rw
                mkdir -p /cfg/config
                cat > /cfg/config/minidlna.conf <<EOF
MINIDLNA_ENABLE=${en}
MINIDLNA_NAME="${name}"
MINIDLNA_DIR="${mdir}"
MINIDLNA_PORT=8200
EOF
                sync
                remount_cfg ro
                if [ "$en" = "1" ]; then
                    /etc/init.d/S53minidlna restart >/dev/null 2>&1 || true
                    printf '{"ok":true,"message":"MiniDLNA enabled and started (%s)."}\n' "$(json_esc "$mdir")"
                else
                    /etc/init.d/S53minidlna stop >/dev/null 2>&1 || true
                    printf '{"ok":true,"message":"MiniDLNA disabled and stopped."}\n'
                fi
                ;;
            rescan)
                if out="$(/etc/init.d/S53minidlna rescan 2>&1)"; then
                    printf '{"ok":true,"message":"%s"}\n' "$(json_esc "$out")"
                else
                    printf '{"ok":false,"message":"%s"}\n' "$(json_esc "$out")"
                fi
                ;;
            *)
                printf '{"ok":false,"message":"Unknown MiniDLNA command"}\n'
                ;;
        esac
        ;;

    lcd)
        read_post
        cmd="$(get_form cmd)"
        case "$cmd" in
            probe_usb)
                for mod in usbserial ftdi_sio cp210x ch341 pl2303 cdc-acm; do
                    modprobe "$mod" 2>/dev/null || true
                done
                hw="$(nas200-usb-hook json 2>/dev/null || echo '{"usb":[],"serial":[]}')"
                printf '{"ok":true,"message":"USB-serial drivers probed.","usb_hw":%s}\n' "$hw"
                ;;
            save)
                mode="$(get_form mode)"
                dev="$(get_form dev)"
                baud="$(get_form baud)"
                drv="$(get_form driver)"
                sz="$(get_form size)"
                case "$mode" in off|serial|lcdproc) ;; *) printf '{"ok":false,"message":"Invalid LCD mode."}\n'; exit 0 ;; esac
                case "$dev" in /dev/ttyUSB[0-9]|/dev/ttyACM[0-9]) ;; *) printf '{"ok":false,"message":"Invalid serial device (expected /dev/ttyUSB0..9 or /dev/ttyACM0..9)."}\n'; exit 0 ;; esac
                case "$baud" in 9600|19200|38400|57600|115200) ;; *) printf '{"ok":false,"message":"Invalid baud rate."}\n'; exit 0 ;; esac
                case "$drv" in hd44780|CFontz|CFontzPacket|MtxOrb|text) ;; *) printf '{"ok":false,"message":"Invalid LCDproc driver."}\n'; exit 0 ;; esac
                case "$sz" in 16x2|20x2|20x4) ;; *) printf '{"ok":false,"message":"Invalid LCD size."}\n'; exit 0 ;; esac

                remount_cfg rw
                mkdir -p /cfg/config
                cat > /cfg/config/lcd.conf <<EOF
LCD_MODE=${mode}
LCD_DEV=${dev}
LCD_BAUD=${baud}
LCD_DRIVER=${drv}
LCD_SIZE=${sz}
EOF
                sync
                remount_cfg ro
                if [ "$mode" = "off" ]; then
                    /etc/init.d/S54lcd stop >/dev/null 2>&1 || true
                    printf '{"ok":true,"message":"LCD display disabled."}\n'
                else
                    /etc/init.d/S54lcd restart >/dev/null 2>&1 || true
                    printf '{"ok":true,"message":"LCD display saved (%s on %s @ %s)."}\n' "$mode" "$dev" "$baud"
                fi
                ;;
            *)
                printf '{"ok":false,"message":"Unknown LCD command"}\n'
                ;;
        esac
        ;;

    logs)
        SYSLOG="$(logread 2>/dev/null | tail -n 80 || echo '(syslog unavailable)')"
        CLIENTS="$(netstat -tn 2>/dev/null | head -n 30 || echo '(netstat unavailable)')"
        HLOG="$(cat /run/nas200-health.log 2>/dev/null || echo '(no health report yet)')"
        printf '{"ok":true,"syslog":"%s","clients":"%s","health_log":"%s"}\n' \
            "$(json_esc "$SYSLOG")" \
            "$(json_esc "$CLIENTS")" \
            "$(json_esc "$HLOG")"
        ;;

    network)
        read_post
        host="$(get_form hostname)"
        mode="$(get_form mode)"
        ipaddr="$(get_form ipaddr)"
        netmask="$(get_form netmask)"
        gw="$(get_form gateway)"
        dns="$(get_form dns)"
        ntp="$(get_form ntp)"
        [ "$mode" = "static" ] || mode="dhcp"
        [ -n "$host" ] || host="nas200"

        if ! is_valid_hostname "$host"; then
            printf '{"ok":false,"message":"Invalid hostname (use 1-63 alphanumeric/hyphen chars)."}\n'
            exit 0
        fi
        if [ -n "$ipaddr" ] && ! is_valid_ipv4 "$ipaddr"; then
            printf '{"ok":false,"message":"Invalid IPv4 address."}\n'
            exit 0
        fi
        if [ -n "$netmask" ] && ! is_valid_ipv4 "$netmask"; then
            printf '{"ok":false,"message":"Invalid IPv4 netmask."}\n'
            exit 0
        fi
        if [ -n "$gw" ] && ! is_valid_ipv4 "$gw"; then
            printf '{"ok":false,"message":"Invalid gateway IPv4 address."}\n'
            exit 0
        fi
        if [ -n "$dns" ] && ! is_valid_ipv4 "$dns"; then
            printf '{"ok":false,"message":"Invalid DNS IPv4 address."}\n'
            exit 0
        fi
        if [ -n "$ntp" ] && ! is_valid_host "$ntp"; then
            printf '{"ok":false,"message":"Invalid NTP server hostname or IP."}\n'
            exit 0
        fi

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
        read_post
        keys="$(get_form keys)"
        rpass="$(get_form rootpass)"
        wpass="$(get_form webpass)"
        keyonly="$(get_form keyonly)"

        if [ -n "$keys" ] && ! validate_ssh_keys "$keys"; then
            printf '{"ok":false,"message":"Invalid SSH public key line (must start with ssh-ed25519, ssh-rsa, ecdsa-sha2-*, or sk-*)."}\n'
            exit 0
        fi
        if [ -n "$rpass" ] && ! is_valid_password "$rpass"; then
            printf '{"ok":false,"message":"Root SSH password must be 4-128 printable ASCII chars and not start with '\''-'\''."}\n'
            exit 0
        fi
        if [ -n "$wpass" ] && ! is_valid_password "$wpass"; then
            printf '{"ok":false,"message":"Web admin password must be 4-128 printable ASCII chars and not start with '\''-'\''."}\n'
            exit 0
        fi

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
            if rhash="$(printf '%s\n' "$rpass" | nas200-passwd set 2>/dev/null)" && [ -n "$rhash" ]; then
                printf '%s\n' "$rhash" > /cfg/config/root.passhash
                chmod 600 /cfg/config/root.passhash
            else
                remount_cfg ro
                printf '{"ok":false,"message":"Failed to update root SSH password."}\n'
                exit 0
            fi
        fi

        if [ -n "$wpass" ]; then
            hash="$(httpd -m "$wpass" 2>/dev/null || true)"
            if [ -z "$hash" ]; then
                remount_cfg ro
                printf '{"ok":false,"message":"Failed to hash Web admin password."}\n'
                exit 0
            fi
            printf '/:admin:%s\n' "$hash" > /cfg/config/httpd.conf
            chmod 600 /cfg/config/httpd.conf
            (sleep 1; /etc/init.d/S60webui restart) </dev/null >/dev/null 2>&1 &
        fi
        sync
        remount_cfg ro
        /etc/init.d/S40dropbear restart >/dev/null 2>&1 || true
        printf '{"ok":true,"message":"SSH & Web access updated."}\n'
        ;;

    storage)
        read_post
        cmd="$(get_form cmd)"
        case "$cmd" in
            mount)
                out="$(nas200-storage mount 2>&1)"
                printf '{"ok":true,"message":"%s"}\n' "$(json_esc "${out:-Storage scan complete}")"
                ;;
            spindown)
                if out="$(nas200-storage spindown all 2>&1)"; then
                    printf '{"ok":true,"message":"%s"}\n' "$(json_esc "${out:-Drives spun down}")"
                else
                    printf '{"ok":false,"message":"%s"}\n' "$(json_esc "$out")"
                fi
                ;;
            scrub)
                if out="$(nas200-storage scrub 2>&1)"; then
                    printf '{"ok":true,"message":"%s"}\n' "$(json_esc "$out")"
                else
                    printf '{"ok":false,"message":"%s"}\n' "$(json_esc "$out")"
                fi
                ;;
            *)
                printf '{"ok":false,"message":"Unknown storage action"}\n'
                ;;
        esac
        ;;

    clock)
        read_post
        cmd="$(get_form cmd)"
        case "$cmd" in
            ntp_sync)
                if out="$(nas200-ntp sync 2>&1)"; then
                    printf '{"ok":true,"message":"%s"}\n' "$(json_esc "$out")"
                else
                    printf '{"ok":false,"message":"%s"}\n' "$(json_esc "$out")"
                fi
                ;;
            set_utc)
                ts="$(get_form utc)"
                if ! echo "$ts" | grep -qE '^20[2-9][0-9]-[0-1][0-9]-[0-3][0-9] [0-2][0-9]:[0-5][0-9]:[0-5][0-9]$'; then
                    printf '{"ok":false,"message":"Invalid UTC timestamp (expected YYYY-MM-DD HH:MM:SS)."}\n'
                    exit 0
                fi
                if date -u -s "$ts" >/dev/null 2>&1; then
                    [ -c /dev/rtc0 ] && hwclock -w -u 2>/dev/null || true
                    printf 'SYNCED|Set manually on %s\n' "$(date -u '+%Y-%m-%d %H:%M:%S UTC')" > /run/nas200-ntp.status
                    printf '{"ok":true,"message":"UTC clock set to %s"}\n' "$(json_esc "$(date -u '+%Y-%m-%d %H:%M:%S UTC')")"
                else
                    printf '{"ok":false,"message":"Failed to set system clock."}\n'
                fi
                ;;
            *)
                printf '{"ok":false,"message":"Unknown clock action"}\n'
                ;;
        esac
        ;;

    health)
        read_post
        cmd="$(get_form cmd)"
        case "$cmd" in
            check)
                nas200-health >/dev/null 2>&1 || true
                st="$(cat /run/nas200-health.status 2>/dev/null || echo 'OK|Health check complete')"
                printf '{"ok":true,"message":"%s"}\n' "$(json_esc "${st#*|}")"
                ;;
            save_alerts)
                email="$(get_form email)"
                smtp="$(get_form smtp)"
                from="$(get_form from)"
                [ -n "$from" ] || from="nas200@local"
                if [ -n "$email" ] && ! is_valid_email "$email"; then
                    printf '{"ok":false,"message":"Invalid alert recipient email."}\n'
                    exit 0
                fi
                if [ -n "$smtp" ] && ! is_valid_host "$smtp"; then
                    printf '{"ok":false,"message":"Invalid LAN SMTP relay host."}\n'
                    exit 0
                fi
                if ! is_valid_email "$from"; then
                    printf '{"ok":false,"message":"Invalid From email address."}\n'
                    exit 0
                fi
                remount_cfg rw
                mkdir -p /cfg/config
                cat > /cfg/config/health.conf <<EOF
ALERT_EMAIL=${email}
ALERT_SMTP=${smtp}
ALERT_FROM=${from}
EOF
                sync
                remount_cfg ro
                printf '{"ok":true,"message":"Alert settings saved."}\n'
                ;;
            test_email)
                if out="$(nas200-health test-email 2>&1)"; then
                    printf '{"ok":true,"message":"%s"}\n' "$(json_esc "$out")"
                else
                    printf '{"ok":false,"message":"%s"}\n' "$(json_esc "$out")"
                fi
                ;;
            *)
                printf '{"ok":false,"message":"Unknown health action"}\n'
                ;;
        esac
        ;;

    power)
        read_post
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
                (sleep 1; nas200-storage umount; sync; reboot) </dev/null >/dev/null 2>&1 &
                ;;
            poweroff)
                printf '{"ok":true,"message":"Powering off NAS200+..."}\n'
                (sleep 1; nas200-hw poweroff) </dev/null >/dev/null 2>&1 &
                ;;
            *)
                printf '{"ok":false,"message":"Unknown power command"}\n'
                ;;
        esac
        ;;

    update_usb|update_flash)
        target="${ACTION#update_}"
        if [ "$target" = "usb" ]; then
            cfg_fstype="$(awk '$2=="/cfg"{print $3; exit}' /proc/mounts 2>/dev/null || true)"
            if [ -z "$cfg_fstype" ] || [ "$cfg_fstype" = "tmpfs" ]; then
                # Drain POST body before responding so HTTP client doesn't see reset
                cat >/dev/null
                printf '{"ok":false,"message":"USB A/B update requires booting from the USB OS (persistent /cfg, not Flash Rescue tmpfs)."}\n'
                exit 0
            fi
        fi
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
