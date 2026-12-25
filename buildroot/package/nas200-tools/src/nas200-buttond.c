/*
 * nas200-buttond: Front/rear button daemon for Linksys NAS200 (Tier 3 NAS200+)
 * Listens on Linux input evdev ("Linksys NAS200 Buttons") for:
 *   KEY_POWER        -> graceful unmount + hardware power-off
 *   KEY_RESTART      -> graceful reboot
 *   KEY_COPY         -> optional user backup hook (/cfg/config/backup-hook.sh)
 *   KEY_EJECTCD      -> log USB 1 eject button (never unmounts Tier 3 OS stick)
 *   KEY_EJECTCLOSECD -> log USB 2 eject button
 */
#include <errno.h>
#include <fcntl.h>
#include <linux/input.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <syslog.h>
#include <unistd.h>

static volatile sig_atomic_t running = 1;

static void handle_sig(int sig)
{
	(void)sig;
	running = 0;
}

static int find_nas200_input(void)
{
	char path[64], name[128];
	int i, fd;

	for (i = 0; i < 8; i++) {
		snprintf(path, sizeof(path), "/dev/input/event%d", i);
		fd = open(path, O_RDONLY | O_CLOEXEC);
		if (fd < 0)
			continue;
		memset(name, 0, sizeof(name));
		if (ioctl(fd, EVIOCGNAME(sizeof(name) - 1), name) >= 0) {
			if (strstr(name, "NAS200") != NULL) {
				syslog(LOG_INFO, "Listening on %s (%s)", path, name);
				return fd;
			}
		}
		close(fd);
	}
	return -1;
}

static void run_bg(const char *cmd)
{
	pid_t pid = fork();
	if (pid == 0) {
		execl("/bin/sh", "sh", "-c", cmd, (char *)NULL);
		_exit(127);
	}
}

static int is_safe_root_hook(const char *path)
{
	struct stat st;
	if (lstat(path, &st) != 0)
		return 0;
	if (!S_ISREG(st.st_mode))
		return 0;
	if (st.st_uid != 0 || (st.st_mode & (S_IWGRP | S_IWOTH)) != 0)
		return 0;
	return access(path, X_OK) == 0;
}

int main(void)
{
	struct input_event ev;
	struct sigaction sa;
	int fd = -1;
	int shutdown_started = 0;

	openlog("nas200-buttond", LOG_PID, LOG_DAEMON);
	memset(&sa, 0, sizeof(sa));
	sa.sa_handler = handle_sig;
	sigaction(SIGTERM, &sa, NULL);
	sigaction(SIGINT, &sa, NULL);
	signal(SIGCHLD, SIG_IGN);

	while (running) {
		if (fd < 0) {
			fd = find_nas200_input();
			if (fd < 0) {
				sleep(5);
				continue;
			}
		}

		ssize_t n = read(fd, &ev, sizeof(ev));
		if (n != (ssize_t)sizeof(ev)) {
			if (n < 0 && errno == EINTR)
				continue;
			close(fd);
			fd = -1;
			sleep(2);
			continue;
		}

		if (ev.type != EV_KEY || ev.value != 1)
			continue;

		switch (ev.code) {
		case KEY_POWER:
			if (!shutdown_started) {
				shutdown_started = 1;
				syslog(LOG_NOTICE, "Power button pressed: initiating graceful shutdown");
				run_bg("/usr/sbin/nas200-hw beep 2; /usr/sbin/nas200-hw poweroff");
			}
			break;
		case KEY_RESTART:
			if (!shutdown_started) {
				shutdown_started = 1;
				syslog(LOG_NOTICE, "Reset button pressed: initiating graceful reboot");
				run_bg("/usr/sbin/nas200-hw beep 3; /usr/sbin/nas200-storage umount; sync; /sbin/reboot");
			}
			break;
		case KEY_COPY:
			syslog(LOG_NOTICE, "Backup button pressed");
			if (is_safe_root_hook("/cfg/config/backup-hook.sh"))
				run_bg("/usr/sbin/nas200-hw beep 1; /cfg/config/backup-hook.sh");
			else
				run_bg("/usr/sbin/nas200-hw beep 1");
			break;
		case KEY_EJECTCD:
			syslog(LOG_NOTICE, "USB 1 eject button pressed");
			run_bg("/usr/sbin/nas200-hw beep 1");
			break;
		case KEY_EJECTCLOSECD:
			syslog(LOG_NOTICE, "USB 2 eject button pressed");
			run_bg("/usr/sbin/nas200-hw beep 1");
			break;
		default:
			break;
		}
	}

	if (fd >= 0)
		close(fd);
	closelog();
	return 0;
}
