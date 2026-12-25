#!/bin/sh
# media.cgi: HTTP Range-capable binary media streamer for Web Photo Viewer & Audio Streamer.
# Strictly enforces opt-in feature flags (/cfg/config/features.conf) and delegates to nas200-stream.

set -u
export PATH=/usr/sbin:/usr/bin:/sbin:/bin

urldecode() {
    if command -v httpd >/dev/null 2>&1 && dec="$(httpd -d "$1" 2>/dev/null)"; then
        printf '%s' "$dec" | tr -d '\000-\037\177'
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
        ' | tr -d '\000-\037\177'
    fi
}

get_qs_raw() {
    printf '%s' "${QUERY_STRING:-}" | tr '&' '\n' | sed -n "s/^$1=//p" | head -n 1
}

FEATURE_PHOTOS="0"
FEATURE_AUDIO="0"
PHOTOS_DIR="/srv/data/photos"
AUDIO_DIR="/srv/data/music"
[ -r /cfg/config/features.conf ] && . /cfg/config/features.conf

KIND="$(get_qs_raw kind | tr -cd 'a-z' | cut -c1-16)"
REL="$(urldecode "$(get_qs_raw path)" | cut -c1-256)"

send_err() {
    printf 'Status: %s\r\nContent-Type: text/plain; charset=utf-8\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\nContent-Security-Policy: default-src '\''none'\''\r\n\r\n%s\n' "$1" "$2"
    exit 0
}

case "$REL" in
    ""|/*|-*|*..*|*\\*|*//*|*[!A-Za-z0-9._\ /+-]*)
        send_err "400 Bad Request" "Invalid media path."
        ;;
esac

case "$KIND" in
    photo)
        [ "$FEATURE_PHOTOS" = "1" ] || send_err "403 Forbidden" "Web Photo Viewer is disabled."
        ROOT_DIR="$PHOTOS_DIR"
        ;;
    audio)
        [ "$FEATURE_AUDIO" = "1" ] || send_err "403 Forbidden" "Web Audio Streamer is disabled."
        ROOT_DIR="$AUDIO_DIR"
        ;;
    *)
        send_err "400 Bad Request" "Invalid media kind."
        ;;
esac

case "$ROOT_DIR" in
    /srv/?*)
        case "$ROOT_DIR" in
            */|*//*|*..*|/srv/.*|*[!A-Za-z0-9/_.-]*) send_err "400 Bad Request" "Invalid media root." ;;
        esac
        ;;
    *)
        send_err "400 Bad Request" "Invalid media root."
        ;;
esac

[ -x /usr/sbin/nas200-stream ] || send_err "503 Service Unavailable" "nas200-stream helper missing."

exec /usr/sbin/nas200-stream "$KIND" "$ROOT_DIR" "$REL"
