/*
 * nas200-ctl: LED, fan, and buzzer controller for Linksys NAS200
 * Uses Linux /sys/class/leds/nas200:* exposed by arch/x86/platform/nas200
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define LED_BASE "/sys/class/leds"

static int write_sysfs(const char *path, const char *val)
{
	FILE *f = fopen(path, "w");
	if (!f)
		return -1;
	fputs(val, f);
	fclose(f);
	return 0;
}

static void led_set(const char *name, const char *trigger, int brightness)
{
	char path[160];

	if (trigger) {
		snprintf(path, sizeof(path), "%s/%s/trigger", LED_BASE, name);
		write_sysfs(path, trigger);
	}
	if (brightness >= 0) {
		snprintf(path, sizeof(path), "%s/%s/brightness", LED_BASE, name);
		write_sysfs(path, brightness ? "1" : "0");
	}
}

static void led_blink(const char *name, int delay_on, int delay_off)
{
	char path[160];
	char buf[32];

	snprintf(path, sizeof(path), "%s/%s/trigger", LED_BASE, name);
	write_sysfs(path, "timer");
	snprintf(path, sizeof(path), "%s/%s/delay_on", LED_BASE, name);
	snprintf(buf, sizeof(buf), "%d", delay_on);
	write_sysfs(path, buf);
	snprintf(path, sizeof(path), "%s/%s/delay_off", LED_BASE, name);
	snprintf(buf, sizeof(buf), "%d", delay_off);
	write_sysfs(path, buf);
}

static void do_beep(int count, int ms)
{
	int i;
	for (i = 0; i < count; i++) {
		led_set("nas200:misc:buzzer", "none", 1);
		usleep((useconds_t)ms * 1000);
		led_set("nas200:misc:buzzer", "none", 0);
		if (i + 1 < count)
			usleep(120000);
	}
}

static void print_status(void)
{
	static const char *const names[] = {
		"nas200:amber:status",
		"nas200:green:power",
		"nas200:amber:diskfull",
		"nas200:green:disk1",
		"nas200:green:disk2",
		"nas200:green:usb1",
		"nas200:green:usb2",
		"nas200:green:backup",
		"nas200:green:hdd_act",
		"nas200:misc:fan",
		NULL
	};
	char path[160], buf[64];
	int i;

	for (i = 0; names[i]; i++) {
		FILE *f;
		snprintf(path, sizeof(path), "%s/%s/brightness", LED_BASE, names[i]);
		f = fopen(path, "r");
		if (!f)
			continue;
		if (fgets(buf, sizeof(buf), f)) {
			buf[strcspn(buf, "\r\n")] = '\0';
			printf("%s=%s\n", names[i], buf);
		}
		fclose(f);
	}
}

int main(int argc, char **argv)
{
	const char *cmd;

	if (argc < 2) {
		fprintf(stderr,
			"Usage: nas200-ctl <ready|booting|upgrading|error|ok|diskfull|nodiskfull|"
			"disk1_on|disk1_off|disk2_on|disk2_off|usb1_on|usb1_off|usb1_blink|"
			"usb2_on|usb2_off|usb2_blink|backup_on|backup_off|backup_blink|"
			"fan_on|fan_off|beep|beep2|beep3|all_on|all_off|status>\n");
		return 1;
	}

	cmd = argv[1];

	if (!strcmp(cmd, "ready")) {
		led_set("nas200:amber:status", "none", 0);
		led_set("nas200:green:power", "none", 1);
	} else if (!strcmp(cmd, "booting")) {
		led_set("nas200:amber:status", "none", 0);
		led_blink("nas200:green:power", 400, 400);
	} else if (!strcmp(cmd, "upgrading")) {
		led_blink("nas200:amber:status", 300, 300);
		led_blink("nas200:green:power", 300, 300);
	} else if (!strcmp(cmd, "error")) {
		led_set("nas200:green:power", "none", 0);
		led_set("nas200:amber:status", "none", 1);
	} else if (!strcmp(cmd, "ok")) {
		led_set("nas200:amber:status", "none", 0);
		led_set("nas200:green:power", "none", 1);
	} else if (!strcmp(cmd, "diskfull")) {
		led_set("nas200:amber:diskfull", "none", 1);
	} else if (!strcmp(cmd, "nodiskfull")) {
		led_set("nas200:amber:diskfull", "none", 0);
	} else if (!strcmp(cmd, "disk1_on")) {
		led_set("nas200:green:disk1", "none", 1);
	} else if (!strcmp(cmd, "disk1_off")) {
		led_set("nas200:green:disk1", "none", 0);
	} else if (!strcmp(cmd, "disk2_on")) {
		led_set("nas200:green:disk2", "none", 1);
	} else if (!strcmp(cmd, "disk2_off")) {
		led_set("nas200:green:disk2", "none", 0);
	} else if (!strcmp(cmd, "usb1_on")) {
		led_set("nas200:green:usb1", "none", 1);
	} else if (!strcmp(cmd, "usb1_off")) {
		led_set("nas200:green:usb1", "none", 0);
	} else if (!strcmp(cmd, "usb1_blink")) {
		led_blink("nas200:green:usb1", 250, 250);
	} else if (!strcmp(cmd, "usb2_on")) {
		led_set("nas200:green:usb2", "none", 1);
	} else if (!strcmp(cmd, "usb2_off")) {
		led_set("nas200:green:usb2", "none", 0);
	} else if (!strcmp(cmd, "usb2_blink")) {
		led_blink("nas200:green:usb2", 250, 250);
	} else if (!strcmp(cmd, "backup_on")) {
		led_set("nas200:green:backup", "none", 1);
	} else if (!strcmp(cmd, "backup_off")) {
		led_set("nas200:green:backup", "none", 0);
	} else if (!strcmp(cmd, "backup_blink")) {
		led_blink("nas200:green:backup", 300, 300);
	} else if (!strcmp(cmd, "fan_on")) {
		led_set("nas200:misc:fan", "none", 1);
	} else if (!strcmp(cmd, "fan_off")) {
		led_set("nas200:misc:fan", "none", 0);
	} else if (!strcmp(cmd, "beep") || !strcmp(cmd, "beep1")) {
		do_beep(1, 150);
	} else if (!strcmp(cmd, "beep2")) {
		do_beep(2, 150);
	} else if (!strcmp(cmd, "beep3")) {
		do_beep(3, 150);
	} else if (!strcmp(cmd, "all_on")) {
		led_set("nas200:amber:status", "none", 1);
		led_set("nas200:green:power", "none", 1);
		led_set("nas200:amber:diskfull", "none", 1);
		led_set("nas200:green:disk1", "none", 1);
		led_set("nas200:green:disk2", "none", 1);
		led_set("nas200:green:usb1", "none", 1);
		led_set("nas200:green:usb2", "none", 1);
		led_set("nas200:green:backup", "none", 1);
	} else if (!strcmp(cmd, "all_off")) {
		led_set("nas200:amber:status", "none", 0);
		led_set("nas200:green:power", "none", 0);
		led_set("nas200:amber:diskfull", "none", 0);
		led_set("nas200:green:disk1", "none", 0);
		led_set("nas200:green:disk2", "none", 0);
		led_set("nas200:green:usb1", "none", 0);
		led_set("nas200:green:usb2", "none", 0);
		led_set("nas200:green:backup", "none", 0);
	} else if (!strcmp(cmd, "status")) {
		print_status();
	} else {
		fprintf(stderr, "Unknown command: %s\n", cmd);
		return 1;
	}

	return 0;
}
