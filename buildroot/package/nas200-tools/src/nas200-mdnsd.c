/*
 * nas200-mdnsd: Lightweight RFC 6762 mDNS responder (<hostname>.local)
 * Zero external dependencies, ~10 KiB binary, ~150 KiB RSS.
 * Dynamically tracks current hostname and eth0 IPv4 address.
 */
#include <arpa/inet.h>
#include <ctype.h>
#include <errno.h>
#include <net/if.h>
#include <netinet/in.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

#define MDNS_ADDR "224.0.0.251"
#define MDNS_PORT 5353
#define TTL_HOST  120
#define MAX_QUESTIONS_PER_PKT 16
#define MAX_REPLIES_PER_SEC   20

static volatile sig_atomic_t g_stop = 0;

static void on_sig(int sig)
{
	(void)sig;
	g_stop = 1;
}

static uint32_t get_iface_ipv4(const char *ifname)
{
	int fd = socket(AF_INET, SOCK_DGRAM, 0);
	struct ifreq ifr;
	uint32_t ip = 0;

	if (fd < 0)
		return 0;
	memset(&ifr, 0, sizeof(ifr));
	strncpy(ifr.ifr_name, ifname, IFNAMSIZ - 1);
	if (ioctl(fd, SIOCGIFADDR, &ifr) == 0) {
		struct sockaddr_in *sin = (struct sockaddr_in *)&ifr.ifr_addr;
		ip = sin->sin_addr.s_addr;
	}
	close(fd);
	return ip;
}

static void get_short_hostname(char *out, size_t sz)
{
	char buf[128];
	char *dot;
	size_t i, j = 0;

	memset(buf, 0, sizeof(buf));
	if (gethostname(buf, sizeof(buf) - 1) != 0 || buf[0] == '\0')
		strcpy(buf, "nas200");
	dot = strchr(buf, '.');
	if (dot)
		*dot = '\0';
	for (i = 0; buf[i] && j + 1 < sz; i++) {
		unsigned char c = (unsigned char)buf[i];
		if (isalnum(c) || c == '-')
			out[j++] = (char)tolower(c);
	}
	if (j == 0)
		snprintf(out, sz, "nas200");
	else
		out[j] = '\0';
}

/* Parse a DNS name with optional compression pointers into lowercase dotted string */
static int parse_dns_name(const uint8_t *pkt, size_t pkt_len, size_t offset,
                          char *out, size_t out_sz, size_t *next_offset)
{
	size_t pos = offset, out_pos = 0;
	int jumped = 0, hops = 0;

	while (pos < pkt_len) {
		uint8_t len = pkt[pos];
		if (len == 0) {
			if (!jumped && next_offset)
				*next_offset = pos + 1;
			if (out_pos > 0 && out[out_pos - 1] == '.')
				out_pos--;
			out[out_pos] = '\0';
			return 0;
		}
		if ((len & 0xC0) == 0xC0) {
			if (pos + 1 >= pkt_len || ++hops > 16)
				return -1;
			if (!jumped && next_offset)
				*next_offset = pos + 2;
			pos = ((size_t)(len & 0x3F) << 8) | pkt[pos + 1];
			jumped = 1;
			continue;
		}
		if (len > 63 || pos + 1 + len > pkt_len)
			return -1;
		pos++;
		for (uint8_t i = 0; i < len; i++) {
			unsigned char c = pkt[pos + i];
			if (c < 0x20 || c > 0x7e || c == '.')
				return -1;
			if (out_pos + 2 >= out_sz)
				return -1;
			out[out_pos++] = (char)tolower(c);
		}
		out[out_pos++] = '.';
		pos += len;
	}
	return -1;
}

static size_t encode_dns_name(uint8_t *dst, size_t max_len, const char *dotted)
{
	size_t out = 0;
	const char *p = dotted;

	while (*p) {
		const char *dot = strchr(p, '.');
		size_t llen = dot ? (size_t)(dot - p) : strlen(p);
		if (llen == 0 || llen > 63 || out + 1 + llen + 1 > max_len)
			return 0;
		dst[out++] = (uint8_t)llen;
		memcpy(dst + out, p, llen);
		out += llen;
		if (!dot)
			break;
		p = dot + 1;
	}
	dst[out++] = 0;
	return out;
}

static void put_u16(uint8_t *p, uint16_t v)
{
	p[0] = (uint8_t)(v >> 8);
	p[1] = (uint8_t)(v & 0xFF);
}

static void put_u32(uint8_t *p, uint32_t v)
{
	p[0] = (uint8_t)(v >> 24);
	p[1] = (uint8_t)((v >> 16) & 0xFF);
	p[2] = (uint8_t)((v >> 8) & 0xFF);
	p[3] = (uint8_t)(v & 0xFF);
}

static size_t append_a_rr(uint8_t *buf, size_t max_len, const char *fqdn, uint32_t ip_be)
{
	size_t nlen = encode_dns_name(buf, max_len, fqdn);
	if (nlen == 0 || nlen + 14 > max_len)
		return 0;
	put_u16(buf + nlen, 1);            /* TYPE A */
	put_u16(buf + nlen + 2, 0x8001);   /* CLASS IN + cache-flush */
	put_u32(buf + nlen + 4, TTL_HOST);
	put_u16(buf + nlen + 8, 4);        /* RDLENGTH */
	memcpy(buf + nlen + 10, &ip_be, 4);
	return nlen + 14;
}

static size_t append_ptr_rr(uint8_t *buf, size_t max_len, const char *owner, const char *target)
{
	uint8_t rdata[256];
	size_t rlen = encode_dns_name(rdata, sizeof(rdata), target);
	size_t nlen = encode_dns_name(buf, max_len, owner);
	if (nlen == 0 || rlen == 0 || nlen + 10 + rlen > max_len)
		return 0;
	put_u16(buf + nlen, 12);           /* TYPE PTR */
	put_u16(buf + nlen + 2, 1);        /* CLASS IN */
	put_u32(buf + nlen + 4, TTL_HOST);
	put_u16(buf + nlen + 8, (uint16_t)rlen);
	memcpy(buf + nlen + 10, rdata, rlen);
	return nlen + 10 + rlen;
}

static size_t append_srv_rr(uint8_t *buf, size_t max_len, const char *owner,
                            uint16_t port, const char *target_host)
{
	uint8_t tbuf[256];
	size_t tlen = encode_dns_name(tbuf, sizeof(tbuf), target_host);
	size_t nlen = encode_dns_name(buf, max_len, owner);
	if (nlen == 0 || tlen == 0 || nlen + 16 + tlen > max_len)
		return 0;
	put_u16(buf + nlen, 33);           /* TYPE SRV */
	put_u16(buf + nlen + 2, 0x8001);   /* CLASS IN + cache-flush */
	put_u32(buf + nlen + 4, TTL_HOST);
	put_u16(buf + nlen + 8, (uint16_t)(6 + tlen));
	put_u16(buf + nlen + 10, 0);       /* priority */
	put_u16(buf + nlen + 12, 0);       /* weight */
	put_u16(buf + nlen + 14, port);
	memcpy(buf + nlen + 16, tbuf, tlen);
	return nlen + 16 + tlen;
}

static void send_host_a_reply(int fd, const struct sockaddr_in *dst, uint16_t txid,
                              const char *fqdn, uint32_t ip_be)
{
	uint8_t pkt[512];
	size_t pos = 12, added;

	memset(pkt, 0, sizeof(pkt));
	put_u16(pkt, txid);
	put_u16(pkt + 2, 0x8400); /* QR=1, AA=1 */
	put_u16(pkt + 6, 1);      /* ANCOUNT=1 */
	added = append_a_rr(pkt + pos, sizeof(pkt) - pos, fqdn, ip_be);
	if (added == 0)
		return;
	pos += added;
	sendto(fd, pkt, pos, 0, (const struct sockaddr *)dst, sizeof(*dst));
}

static void send_service_reply(int fd, const struct sockaddr_in *dst, uint16_t txid,
                               const char *svc, const char *host, const char *fqdn,
                               uint16_t port, uint32_t ip_be)
{
	uint8_t pkt[1024];
	char inst[192];
	size_t pos = 12, n;
	uint16_t an = 0;

	snprintf(inst, sizeof(inst), "%s.%s", host, svc);
	memset(pkt, 0, sizeof(pkt));
	put_u16(pkt, txid);
	put_u16(pkt + 2, 0x8400);

	if ((n = append_ptr_rr(pkt + pos, sizeof(pkt) - pos, svc, inst)) > 0) {
		pos += n; an++;
	}
	if ((n = append_srv_rr(pkt + pos, sizeof(pkt) - pos, inst, port, fqdn)) > 0) {
		pos += n; an++;
	}
	if ((n = append_a_rr(pkt + pos, sizeof(pkt) - pos, fqdn, ip_be)) > 0) {
		pos += n; an++;
	}
	if (an > 0) {
		put_u16(pkt + 6, an);
		sendto(fd, pkt, pos, 0, (const struct sockaddr *)dst, sizeof(*dst));
	}
}

static int is_valid_ifname(const char *s)
{
	size_t len;

	if (!s || *s == '\0' || *s == '-')
		return 0;
	len = strlen(s);
	if (len >= IFNAMSIZ)
		return 0;
	for (size_t i = 0; i < len; i++) {
		unsigned char c = (unsigned char)s[i];
		if (!isalnum(c) && c != '.' && c != '_' && c != '-')
			return 0;
	}
	return 1;
}

static int nfsd_is_active(void)
{
	FILE *f = fopen("/proc/fs/nfsd/threads", "r");
	int threads = 0;
	if (!f)
		return 0;
	if (fscanf(f, "%d", &threads) != 1)
		threads = 0;
	fclose(f);
	return threads > 0;
}

static time_t mono_sec(void)
{
	struct timespec ts;
	if (clock_gettime(CLOCK_MONOTONIC, &ts) == 0)
		return ts.tv_sec;
	return time(NULL);
}

int main(int argc, char **argv)
{
	const char *ifname = (argc > 1) ? argv[1] : "eth0";
	int fd, on = 1, joined = 0;
	struct sockaddr_in bind_addr, mcast_dst;
	struct sigaction sa;
	unsigned char ttl = 255;
	unsigned char loop = 0;
	uint32_t last_ip = 0;
	time_t rl_sec = 0;
	int rl_count = 0;

	if (!is_valid_ifname(ifname)) {
		fprintf(stderr, "nas200-mdnsd: invalid interface name\n");
		return 1;
	}

	memset(&sa, 0, sizeof(sa));
	sa.sa_handler = on_sig;
	sigaction(SIGINT, &sa, NULL);
	sigaction(SIGTERM, &sa, NULL);

	fd = socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC, 0);
	if (fd < 0) {
		perror("socket");
		return 1;
	}
	setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &on, sizeof(on));
#ifdef SO_REUSEPORT
	setsockopt(fd, SOL_SOCKET, SO_REUSEPORT, &on, sizeof(on));
#endif
	setsockopt(fd, IPPROTO_IP, IP_MULTICAST_TTL, &ttl, sizeof(ttl));
	setsockopt(fd, IPPROTO_IP, IP_MULTICAST_LOOP, &loop, sizeof(loop));

	memset(&bind_addr, 0, sizeof(bind_addr));
	bind_addr.sin_family = AF_INET;
	bind_addr.sin_port = htons(MDNS_PORT);
	bind_addr.sin_addr.s_addr = htonl(INADDR_ANY);
	if (bind(fd, (struct sockaddr *)&bind_addr, sizeof(bind_addr)) < 0) {
		perror("bind");
		close(fd);
		return 1;
	}

	memset(&mcast_dst, 0, sizeof(mcast_dst));
	mcast_dst.sin_family = AF_INET;
	mcast_dst.sin_port = htons(MDNS_PORT);
	mcast_dst.sin_addr.s_addr = inet_addr(MDNS_ADDR);

	while (!g_stop) {
		uint32_t cur_ip = get_iface_ipv4(ifname);
		if (cur_ip != 0 && (!joined || cur_ip != last_ip)) {
			struct ip_mreqn mreq;
			char host[64], fqdn[96];
			memset(&mreq, 0, sizeof(mreq));
			mreq.imr_multiaddr.s_addr = inet_addr(MDNS_ADDR);
			mreq.imr_address.s_addr = cur_ip;
			mreq.imr_ifindex = (int)if_nametoindex(ifname);
			setsockopt(fd, IPPROTO_IP, IP_MULTICAST_IF, &mreq, sizeof(mreq));
			if (setsockopt(fd, IPPROTO_IP, IP_ADD_MEMBERSHIP, &mreq, sizeof(mreq)) == 0 || errno == EADDRINUSE)
				joined = 1;
			last_ip = cur_ip;
			get_short_hostname(host, sizeof(host));
			snprintf(fqdn, sizeof(fqdn), "%s.local", host);
			send_host_a_reply(fd, &mcast_dst, 0, fqdn, cur_ip);
		}

		fd_set rfds;
		struct timeval tv = { .tv_sec = joined ? 10 : 2, .tv_usec = 0 };
		FD_ZERO(&rfds);
		FD_SET(fd, &rfds);
		int sel = select(fd + 1, &rfds, NULL, NULL, &tv);
		if (sel <= 0)
			continue;

		uint8_t buf[1500];
		struct sockaddr_in src;
		socklen_t slen = sizeof(src);
		ssize_t rlen = recvfrom(fd, buf, sizeof(buf), 0, (struct sockaddr *)&src, &slen);
		if (rlen < 12)
			continue;
		uint32_t src_ip_h = ntohl(src.sin_addr.s_addr);
		if (src.sin_port == 0 || src_ip_h == 0 || IN_MULTICAST(src_ip_h) ||
		    src.sin_addr.s_addr == INADDR_BROADCAST)
			continue;
		uint16_t txid = (uint16_t)((buf[0] << 8) | buf[1]);
		uint16_t flags = (uint16_t)((buf[2] << 8) | buf[3]);
		uint16_t qdcount = (uint16_t)((buf[4] << 8) | buf[5]);
		if ((flags & 0x8000) != 0 || qdcount == 0)
			continue; /* ignore responses */

		time_t now_s = mono_sec();
		if (now_s != rl_sec) {
			rl_sec = now_s;
			rl_count = 0;
		}
		if (rl_count >= MAX_REPLIES_PER_SEC)
			continue;

		uint32_t ip = get_iface_ipv4(ifname);
		if (ip == 0)
			continue;

		char host[64], fqdn[96];
		get_short_hostname(host, sizeof(host));
		snprintf(fqdn, sizeof(fqdn), "%s.local", host);

		size_t pos = 12;
		uint16_t max_q = qdcount > MAX_QUESTIONS_PER_PKT ? MAX_QUESTIONS_PER_PKT : qdcount;
		unsigned int replied = 0;
		for (uint16_t q = 0; q < max_q && pos < (size_t)rlen; q++) {
			char qname[256];
			size_t next = 0;
			if (parse_dns_name(buf, (size_t)rlen, pos, qname, sizeof(qname), &next) != 0)
				break;
			if (next + 4 > (size_t)rlen)
				break;
			uint16_t qtype = (uint16_t)((buf[next] << 8) | buf[next + 1]);
			uint16_t qclass = (uint16_t)((buf[next + 2] << 8) | buf[next + 3]);
			uint16_t qclass_val = (uint16_t)(qclass & 0x7FFF);
			pos = next + 4;
			if (qclass_val != 1 && qclass_val != 255)
				continue;

			int unicast = ((qclass & 0x8000) != 0) || (ntohs(src.sin_port) != MDNS_PORT);
			const struct sockaddr_in *dst = unicast ? &src : &mcast_dst;
			uint16_t reply_id = unicast ? txid : 0;

			if (rl_count >= MAX_REPLIES_PER_SEC)
				break;

			if (strcmp(qname, fqdn) == 0 && (qtype == 1 || qtype == 255) && !(replied & 1U)) {
				replied |= 1U;
				rl_count++;
				send_host_a_reply(fd, dst, reply_id, fqdn, ip);
			} else if (strcmp(qname, "_http._tcp.local") == 0 && (qtype == 12 || qtype == 255) && !(replied & 2U)) {
				replied |= 2U;
				rl_count++;
				send_service_reply(fd, dst, reply_id, "_http._tcp.local", host, fqdn, 80, ip);
			} else if (strcmp(qname, "_ssh._tcp.local") == 0 && (qtype == 12 || qtype == 255) && !(replied & 4U)) {
				replied |= 4U;
				rl_count++;
				send_service_reply(fd, dst, reply_id, "_ssh._tcp.local", host, fqdn, 22, ip);
			} else if (strcmp(qname, "_sftp-ssh._tcp.local") == 0 && (qtype == 12 || qtype == 255) && !(replied & 8U)) {
				replied |= 8U;
				rl_count++;
				send_service_reply(fd, dst, reply_id, "_sftp-ssh._tcp.local", host, fqdn, 22, ip);
			} else if (strcmp(qname, "_nfs._tcp.local") == 0 && (qtype == 12 || qtype == 255) && !(replied & 16U) && nfsd_is_active()) {
				replied |= 16U;
				rl_count++;
				send_service_reply(fd, dst, reply_id, "_nfs._tcp.local", host, fqdn, 2049, ip);
			}
		}
	}

	close(fd);
	return 0;
}
