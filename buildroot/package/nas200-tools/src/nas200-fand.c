/*
 * nas200-fand: Smart fan, SATA disk presence LED, and disk-full alert daemon
 * Adapted for Tier 3 NAS200+ (/cfg/config/hardware.conf, /srv/ volumes,
 * skips USB OS stick so SATA drive LEDs & idle detection stay accurate).
 */
#include <ctype.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/statvfs.h>
#include <sys/wait.h>
#include <syslog.h>
#include <unistd.h>

static volatile sig_atomic_t running = 1;

static void handle_sig(int sig)
{
	(void)sig;
	running = 0;
}

static int read_conf_int(const char *key, int defval)
{
	FILE *f = fopen("/cfg/config/hardware.conf", "r");
	char line[128];
	size_t klen = strlen(key);
	int val = defval;

	if (!f)
		return defval;
	while (fgets(line, sizeof(line), f)) {
		if (strncmp(line, key, klen) == 0 && line[klen] == '=') {
			const char *p = line + klen + 1;
			char *endptr = NULL;
			long parsed;
			if (*p == '"' || *p == '\'')
				p++;
			errno = 0;
			parsed = strtol(p, &endptr, 10);
			if (errno == 0 && endptr != p && parsed >= INT_MIN && parsed <= INT_MAX)
				val = (int)parsed;
			break;
		}
	}
	fclose(f);
	return val;
}

static int file_exists(const char *path)
{
	struct stat st;
	return stat(path, &st) == 0;
}

static int cmp_disk(const void *a, const void *b)
{
	return strcmp((const char *)a, (const char *)b);
}

static int is_sd_disk_name(const char *name)
{
	size_t len = strlen(name);
	if (len < 3 || len > 15 || name[0] != 's' || name[1] != 'd')
		return 0;
	for (size_t i = 2; i < len; i++) {
		if (!islower((unsigned char)name[i]))
			return 0;
	}
	return 1;
}

static int find_sata_disks(char disks[2][32])
{
	DIR *dir = opendir("/sys/block");
	struct dirent *de;
	char found[8][32];
	int total = 0;

	if (!dir)
		return 0;
	while ((de = readdir(dir)) != NULL && total < 8) {
		char sys_path[64], resolved[PATH_MAX], dev_path[32];
		if (!is_sd_disk_name(de->d_name))
			continue;
		snprintf(sys_path, sizeof(sys_path), "/sys/block/%.15s", de->d_name);
		if (!realpath(sys_path, resolved))
			continue;
		if (strstr(resolved, "/usb") != NULL)
			continue;
		snprintf(dev_path, sizeof(dev_path), "/dev/%.15s", de->d_name);
		if (!file_exists(dev_path))
			continue;
		snprintf(found[total], sizeof(found[total]), "%.31s", dev_path);
		total++;
	}
	closedir(dir);

	if (total > 1)
		qsort(found, (size_t)total, sizeof(found[0]), cmp_disk);

	int count = total > 2 ? 2 : total;
	for (int i = 0; i < count; i++) {
		memcpy(disks[i], found[i], sizeof(disks[i]));
		disks[i][sizeof(disks[i]) - 1] = '\0';
	}
	return count;
}

static int disk_is_active(const char *dev)
{
	int pfd[2];
	pid_t pid;
	char buf[256];
	int active = 0;

	if (!file_exists(dev))
		return 0;
	if (pipe(pfd) != 0)
		return 1;
	(void)fcntl(pfd[0], F_SETFD, FD_CLOEXEC);
	(void)fcntl(pfd[1], F_SETFD, FD_CLOEXEC);

	pid = fork();
	if (pid < 0) {
		close(pfd[0]);
		close(pfd[1]);
		return 1;
	}
	if (pid == 0) {
		int devnull = open("/dev/null", O_WRONLY);
		close(pfd[0]);
		dup2(pfd[1], STDOUT_FILENO);
		close(pfd[1]);
		if (devnull >= 0) {
			dup2(devnull, STDERR_FILENO);
			close(devnull);
		}
		execl("/sbin/hdparm", "hdparm", "-C", dev, (char *)NULL);
		_exit(127);
	}

	close(pfd[1]);
	FILE *f = fdopen(pfd[0], "r");
	if (f) {
		while (fgets(buf, sizeof(buf), f)) {
			if (strstr(buf, "active") != NULL)
				active = 1;
		}
		fclose(f);
	} else {
		close(pfd[0]);
	}
	while (waitpid(pid, NULL, 0) < 0 && errno == EINTR)
		;
	return active;
}

static int check_disk_full(int threshold_pct)
{
	FILE *f;
	char line[256], dev[64], mnt[128];
	int full = 0;

	if (threshold_pct <= 0 || threshold_pct > 100)
		return 0;

	f = fopen("/proc/mounts", "r");
	if (!f)
		return 0;
	while (fgets(line, sizeof(line), f)) {
		struct statvfs st;
		if (sscanf(line, "%63s %127s", dev, mnt) != 2)
			continue;
		if (strncmp(mnt, "/srv/", 5) != 0)
			continue;
		if (statvfs(mnt, &st) == 0 && st.f_blocks > 0 && st.f_blocks >= st.f_bfree) {
			unsigned long long used = st.f_blocks - st.f_bfree;
			int pct = (int)((used * 100ULL) / st.f_blocks);
			if (pct >= threshold_pct)
				full = 1;
		}
	}
	fclose(f);
	return full;
}

static void ctl(const char *arg)
{
	pid_t pid = fork();
	if (pid < 0)
		return;
	if (pid == 0) {
		int devnull = open("/dev/null", O_WRONLY);
		if (devnull >= 0) {
			dup2(devnull, STDOUT_FILENO);
			dup2(devnull, STDERR_FILENO);
			close(devnull);
		}
		execl("/usr/bin/nas200-ctl", "nas200-ctl", arg, (char *)NULL);
		_exit(127);
	}
	while (waitpid(pid, NULL, 0) < 0 && errno == EINTR)
		;
}

int main(void)
{
	int idle_minutes = 0;
	int fan_state = 1;
	struct sigaction sa;

	openlog("nas200-fand", LOG_PID, LOG_DAEMON);
	memset(&sa, 0, sizeof(sa));
	sa.sa_handler = handle_sig;
	sigaction(SIGTERM, &sa, NULL);
	sigaction(SIGINT, &sa, NULL);

	ctl("fan_on");

	while (running) {
		int smart_fan = read_conf_int("SMART_FAN", 1);
		int fan_off_min = read_conf_int("FAN_OFF_MINUTES", 20);
		int full_pct = read_conf_int("DISK_FULL_PERCENT", 95);
		if (fan_off_min < 0)
			fan_off_min = 0;
		else if (fan_off_min > 1440)
			fan_off_min = 1440;
		if (full_pct < 50)
			full_pct = 50;
		else if (full_pct > 100)
			full_pct = 100;
		char disks[2][32];
		int ndisks = find_sata_disks(disks);
		int active = 0;

		ctl(ndisks >= 1 ? "disk1_on" : "disk1_off");
		ctl(ndisks >= 2 ? "disk2_on" : "disk2_off");
		ctl(check_disk_full(full_pct) ? "diskfull" : "nodiskfull");

		if (!smart_fan || fan_off_min <= 0 || ndisks == 0) {
			if (!fan_state) {
				ctl("fan_on");
				fan_state = 1;
			}
			idle_minutes = 0;
		} else {
			for (int i = 0; i < ndisks; i++) {
				if (disk_is_active(disks[i]))
					active = 1;
			}

			if (active) {
				idle_minutes = 0;
				if (!fan_state) {
					syslog(LOG_INFO, "Disk activity detected: fan ON");
					ctl("fan_on");
					fan_state = 1;
				}
			} else {
				idle_minutes++;
				if (fan_state && idle_minutes >= fan_off_min) {
					syslog(LOG_INFO, "Disks idle for %d min: fan OFF", idle_minutes);
					ctl("fan_off");
					fan_state = 0;
				}
			}
		}

		for (int s = 0; s < 60 && running; s++)
			sleep(1);
	}

	closelog();
	return 0;
}
