#include <ctype.h>
#include <dirent.h>
#include <fcntl.h>
#include <limits.h>
#include <linux/input.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

#define BITS_PER_LONG (sizeof(unsigned long) * 8)
#define NBITS(x)      ((((x) - 1) / BITS_PER_LONG) + 1)
#define OFF(x)        ((x) % BITS_PER_LONG)
#define LONG(x)       ((x) / BITS_PER_LONG)
#define test_bit(bit, array) ((array[LONG(bit)] >> OFF(bit)) & 1UL)

static bool is_keyboard(int fd) {
    unsigned long ev_bits[NBITS(EV_CNT)] = {0};
    unsigned long key_bits[NBITS(KEY_CNT)] = {0};


    if (ioctl(fd, EVIOCGBIT(0, sizeof(ev_bits)), ev_bits) < 0) {
        return false;
    }


    if (!test_bit(EV_KEY, ev_bits)) {
        return false;
    }

    if (ioctl(fd, EVIOCGBIT(EV_KEY, sizeof(key_bits)), key_bits) < 0) {
        return false;
    }


    for (int key = KEY_Q; key <= KEY_P; key++) {
        if (!test_bit(key, key_bits)) {
            return false;
        }
    }

    return test_bit(KEY_ENTER, key_bits);
}


/*
 * True when the event node is backed by a USB device.
 *
 * The /sys/class/input/eventN symlink points at the device's sysfs node, so
 * USB devices contain "/usb" in that path while built-in PS/2 keyboards
 * (e.g. ../../devices/platform/i8042/serio0/...) do not.
 */
static bool is_usb_event(const char *event_name) {
    char link[PATH_MAX];
    char resolved[PATH_MAX];

    snprintf(link, sizeof(link), "/sys/class/input/%s", event_name);

    ssize_t length = readlink(link, resolved, sizeof(resolved) - 1);
    if (length < 0) {
        return false;
    }
    resolved[length] = '\0';

    return strstr(resolved, "/usb") != NULL;
}

char *find_keyboard_path(void) {
    DIR *dir = opendir("/dev/input");
    if (!dir) {
        return NULL;
    }

    struct dirent *entry;
    char path[512];
    char *usb_fallback = NULL;

    while ((entry = readdir(dir)) != NULL) {
        
        if (strncmp(entry->d_name, "event", 5) != 0 ||
            !isdigit((unsigned char)entry->d_name[5])) {
            continue;
        }

        snprintf(path, sizeof(path), "/dev/input/%s", entry->d_name);

        int fd = open(path, O_RDONLY | O_NONBLOCK);
        if (fd < 0) {
            continue; 
        }

        bool keyboard = is_keyboard(fd);
        close(fd);
        if (!keyboard) {
            continue;
        }

        /*
         * /dev/input readdir order is not stable, and a freshly plugged USB
         * HID injector can be returned before the laptop's own keyboard.
         * Prefer a non-USB (built-in) keyboard and keep the first USB
         * keyboard only as a fallback.
         */
        if (!is_usb_event(entry->d_name)) {
            free(usb_fallback);
            closedir(dir);
            return strdup(path);
        }

        if (usb_fallback == NULL) {
            usb_fallback = strdup(path);
        }
    }

    closedir(dir);
    return usb_fallback;
}
