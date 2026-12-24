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

KIND="$(get_qs_raw kind | tr -cd 'a-z')"
REL="$(urldecode "$(get_qs_raw path)")"

case "$KIND" in
    photo)
        if [ "$FEATURE_PHOTOS" != "1" ]; then
            printf 'Status: 403 Forbidden\r\nContent-Type: text/plain\r\n\r\nWeb Photo Viewer is disabled.\n'
            exit 0
        fi
        ROOT_DIR="$PHOTOS_DIR"
        ;;
    audio)
        if [ "$FEATURE_AUDIO" != "1" ]; then
            printf 'Status: 403 Forbidden\r\nContent-Type: text/plain\r\n\r\nWeb Audio Streamer is disabled.\n'
            exit 0
        fi
        ROOT_DIR="$AUDIO_DIR"
        ;;
    *)
        printf 'Status: 400 Bad Request\r\nContent-Type: text/plain\r\n\r\nInvalid media kind.\n'
        exit 0
        ;;
esac

if [ ! -x /usr/sbin/nas200-stream ]; then
    printf 'Status: 503 Service Unavailable\r\nContent-Type: text/plain\r\n\r\nnas200-stream helper missing.\n'
    exit 0
fi

exec /usr/sbin/nas200-stream "$KIND" "$ROOT_DIR" "$REL"
