/*
 * nas200-stream: Ultra-lightweight HTTP Range (206 Partial Content) media streamer
 * for Linksys NAS200+ Web Photo Viewer and Web Audio Streamer.
 *
 * Security:
 *   - Resolves both root and target via realpath() and enforces strict prefix containment
 *     (blocks '../' traversal and symlink escapes out of root_dir).
 *   - Strictly allowlists raster image / audio extensions by kind (blocks SVG/HTML/scripts).
 *   - Uses a fixed 32 KiB buffer (constant O(1) RAM regardless of file size).
 *
 * Usage: nas200-stream <photo|audio> <root_dir> <rel_path>
 * Reads optional HTTP_RANGE environment variable ("bytes=start-end").
 */
#include <ctype.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/stat.h>
#include <unistd.h>

static void send_err(const char *status, const char *msg)
{
	printf("Status: %s\r\n"
	       "Content-Type: text/plain; charset=utf-8\r\n"
	       "Cache-Control: no-store\r\n"
	       "X-Content-Type-Options: nosniff\r\n"
	       "X-Frame-Options: DENY\r\n"
	       "Referrer-Policy: no-referrer\r\n"
	       "Content-Security-Policy: default-src 'none'\r\n"
	       "\r\n%s\n",
	       status, msg);
}

static int is_safe_rel_arg(const char *rel)
{
	size_t len;

	if (!rel || *rel == '\0')
		return 0;
	len = strlen(rel);
	if (len > 256)
		return 0;
	if (rel[0] == '/' || rel[0] == '.' || rel[0] == '-' || rel[len - 1] == '/')
		return 0;
	if (strstr(rel, "..") != NULL || strstr(rel, "//") != NULL ||
	    strstr(rel, "/.") != NULL || strchr(rel, '\\') != NULL)
		return 0;
	for (size_t i = 0; i < len; i++) {
		unsigned char c = (unsigned char)rel[i];
		if (c < 0x20 || c > 0x7e)
			return 0;
	}
	return 1;
}

static const char *mime_for_file(const char *kind, const char *path)
{
	const char *dot = strrchr(path, '.');
	if (!dot || dot[1] == '\0')
		return NULL;
	dot++;

	if (strcmp(kind, "photo") == 0) {
		if (!strcasecmp(dot, "jpg") || !strcasecmp(dot, "jpeg"))
			return "image/jpeg";
		if (!strcasecmp(dot, "png"))
			return "image/png";
		if (!strcasecmp(dot, "gif"))
			return "image/gif";
		if (!strcasecmp(dot, "webp"))
			return "image/webp";
		if (!strcasecmp(dot, "bmp"))
			return "image/bmp";
		return NULL;
	}
	if (strcmp(kind, "audio") == 0) {
		if (!strcasecmp(dot, "mp3"))
			return "audio/mpeg";
		if (!strcasecmp(dot, "ogg") || !strcasecmp(dot, "oga"))
			return "audio/ogg";
		if (!strcasecmp(dot, "flac"))
			return "audio/flac";
		if (!strcasecmp(dot, "wav"))
			return "audio/wav";
		if (!strcasecmp(dot, "m4a") || !strcasecmp(dot, "mp4"))
			return "audio/mp4";
		if (!strcasecmp(dot, "aac"))
			return "audio/aac";
		if (!strcasecmp(dot, "opus"))
			return "audio/opus";
		return NULL;
	}
	return NULL;
}

static int parse_range(const char *hdr, off_t total, off_t *out_start, off_t *out_end)
{
	const char *p, *dash;
	char *endptr = NULL;
	long long start = -1, end = -1;

	if (!hdr || strncmp(hdr, "bytes=", 6) != 0)
		return 0;
	p = hdr + 6;
	/* Only handle single byte range; ignore multi-range */
	if (strchr(p, ',') != NULL)
		return 0;
	dash = strchr(p, '-');
	if (!dash)
		return 0;

	if (dash == p) {
		/* Suffix range: bytes=-N */
		if (!isdigit((unsigned char)dash[1]))
			return -1;
		errno = 0;
		long long suffix = strtoll(dash + 1, &endptr, 10);
		if (errno == ERANGE || !endptr || *endptr != '\0' || suffix <= 0)
			return -1;
		if (suffix > (long long)total)
			suffix = (long long)total;
		*out_start = total - (off_t)suffix;
		*out_end = total - 1;
		return 1;
	}

	if (!isdigit((unsigned char)*p))
		return -1;
	errno = 0;
	start = strtoll(p, &endptr, 10);
	if (errno == ERANGE || endptr != dash || start < 0 || start >= (long long)total)
		return -1;

	if (dash[1] == '\0') {
		end = (long long)total - 1;
	} else {
		if (!isdigit((unsigned char)dash[1]))
			return -1;
		errno = 0;
		end = strtoll(dash + 1, &endptr, 10);
		if (errno == ERANGE)
			end = (long long)total - 1;
		else if (!endptr || *endptr != '\0' || end < start)
			return -1;
		if (end >= (long long)total)
			end = (long long)total - 1;
	}

	*out_start = (off_t)start;
	*out_end = (off_t)end;
	return 1;
}

int main(int argc, char **argv)
{
	const char *kind, *root_arg, *rel_arg, *mime, *range_env, *method_env;
	char root_real[PATH_MAX], joined[PATH_MAX], target_real[PATH_MAX];
	size_t root_len;
	struct stat st;
	int fd, has_range = 0, is_head = 0;
	off_t start = 0, end = 0, remaining;
	unsigned char buf[32768];

	signal(SIGPIPE, SIG_IGN);

	if (argc != 4) {
		send_err("400 Bad Request", "Usage: nas200-stream <photo|audio> <root_dir> <rel_path>");
		return 0;
	}

	kind = argv[1];
	root_arg = argv[2];
	rel_arg = argv[3];

	method_env = getenv("REQUEST_METHOD");
	if (method_env && strcmp(method_env, "HEAD") == 0)
		is_head = 1;

	if (!is_safe_rel_arg(rel_arg)) {
		send_err("400 Bad Request", "Invalid media path");
		return 0;
	}

	if (!realpath(root_arg, root_real)) {
		send_err("404 Not Found", "Media directory not found");
		return 0;
	}

	root_len = strlen(root_real);
	if (root_len <= 1) {
		send_err("403 Forbidden", "Invalid media root");
		return 0;
	}

	if (snprintf(joined, sizeof(joined), "%s/%s", root_real, rel_arg) >= (int)sizeof(joined)) {
		send_err("414 URI Too Long", "Path too long");
		return 0;
	}

	if (!realpath(joined, target_real)) {
		send_err("404 Not Found", "Media file not found");
		return 0;
	}

	if (strncmp(target_real, root_real, root_len) != 0 ||
	    target_real[root_len] != '/') {
		send_err("403 Forbidden", "Path outside media root");
		return 0;
	}

	mime = mime_for_file(kind, target_real);
	if (!mime) {
		send_err("415 Unsupported Media Type", "Unsupported file type");
		return 0;
	}

	fd = open(target_real, O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC);
	if (fd < 0) {
		send_err("404 Not Found", "Cannot open file");
		return 0;
	}
	if (fstat(fd, &st) != 0 || !S_ISREG(st.st_mode)) {
		close(fd);
		send_err("404 Not Found", "Not a regular file");
		return 0;
	}

	range_env = getenv("HTTP_RANGE");
	if (range_env && *range_env && st.st_size > 0) {
		has_range = parse_range(range_env, st.st_size, &start, &end);
		if (has_range < 0) {
			close(fd);
			printf("Status: 416 Range Not Satisfiable\r\n"
			       "Content-Range: bytes */%lld\r\n"
			       "Content-Length: 0\r\n"
			       "Cache-Control: no-store\r\n"
			       "X-Content-Type-Options: nosniff\r\n"
			       "X-Frame-Options: DENY\r\n"
			       "Referrer-Policy: no-referrer\r\n\r\n",
			       (long long)st.st_size);
			return 0;
		}
	}

	if (has_range == 1) {
		remaining = (end - start) + 1;
		if (lseek(fd, start, SEEK_SET) < 0) {
			close(fd);
			send_err("500 Internal Server Error", "Seek failed");
			return 0;
		}
		printf("Status: 206 Partial Content\r\n"
		       "Content-Type: %s\r\n"
		       "Accept-Ranges: bytes\r\n"
		       "Content-Range: bytes %lld-%lld/%lld\r\n"
		       "Content-Length: %lld\r\n"
		       "Cache-Control: private, max-age=300\r\n"
		       "X-Content-Type-Options: nosniff\r\n"
		       "X-Frame-Options: DENY\r\n"
		       "Referrer-Policy: no-referrer\r\n"
		       "Content-Security-Policy: default-src 'none'; sandbox\r\n"
		       "\r\n",
		       mime, (long long)start, (long long)end,
		       (long long)st.st_size, (long long)remaining);
	} else {
		remaining = st.st_size;
		printf("Content-Type: %s\r\n"
		       "Accept-Ranges: bytes\r\n"
		       "Content-Length: %lld\r\n"
		       "Cache-Control: private, max-age=300\r\n"
		       "X-Content-Type-Options: nosniff\r\n"
		       "X-Frame-Options: DENY\r\n"
		       "Referrer-Policy: no-referrer\r\n"
		       "Content-Security-Policy: default-src 'none'; sandbox\r\n"
		       "\r\n",
		       mime, (long long)remaining);
	}
	fflush(stdout);

	if (is_head) {
		close(fd);
		return 0;
	}

	while (remaining > 0) {
		size_t want = (remaining > (off_t)sizeof(buf)) ? sizeof(buf) : (size_t)remaining;
		ssize_t n = read(fd, buf, want);
		if (n <= 0) {
			if (n < 0 && errno == EINTR)
				continue;
			break;
		}
		ssize_t off = 0;
		while (off < n) {
			ssize_t w = write(STDOUT_FILENO, buf + off, (size_t)(n - off));
			if (w <= 0) {
				if (w < 0 && errno == EINTR)
					continue;
				close(fd);
				return 0;
			}
			off += w;
		}
		remaining -= n;
	}

	close(fd);
	return 0;
}
