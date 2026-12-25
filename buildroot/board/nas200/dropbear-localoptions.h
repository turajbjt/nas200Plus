/* Dropbear options optimized for Linksys NAS200 (i486SX, 32 MiB RAM, no AES-NI) */
#define DROPBEAR_SFTPSERVER 1
#define SFTPSERVER_PATH "/usr/libexec/sftp-server"

/* Fast modern cryptography tuned for 32-bit i486SX:
 * - ChaCha20-Poly1305 is 2-3x faster than software AES without AES-NI
 * - Pure Curve25519 KEX avoids multi-second post-quantum hybrid KEX delays on i486SX
 * - AES-128 kept as compatibility fallback; slower AES-256 / 3DES / SHA1 disabled
 */
#define DROPBEAR_ED25519 1
#define DROPBEAR_CURVE25519 1
#define DROPBEAR_SNTRUP761 0
#define DROPBEAR_MLKEM768 0
#define DROPBEAR_CHACHA20POLY1305 1
#define DROPBEAR_AES128 1
#define DROPBEAR_AES256 0
#define DROPBEAR_RSA 1
#define DROPBEAR_DSS 0
#define DROPBEAR_ENABLE_CBC_MODE 0
#define DROPBEAR_3DES 0
#define DROPBEAR_SHA1_HMAC 0
#define DROPBEAR_SHA1_96_HMAC 0

/* Disable SSH zlib compression (CPU bottleneck on i486SX) */
#define DROPBEAR_ENABLE_ZLIB_COMPRESS 0

/* Enable SCP; disable TCP/stream/X11/agent forwarding (private-LAN-only NAS) */
#define DROPBEAR_X11FWD 0
#define DROPBEAR_SVR_AGENTFWD 0
#define DROPBEAR_SVR_LOCALTCPFWD 0
#define DROPBEAR_SVR_REMOTETCPFWD 0
#define DROPBEAR_SVR_LOCALSTREAMFWD 0
#define DROPBEAR_SVR_REMOTESTREAMFWD 0

/* Keep RAM usage lean */
#define MAX_UNAUTH_PER_IP 4
#define MAX_UNAUTH_CLIENTS 12
