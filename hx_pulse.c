#include <stdint.h>
#include <sys/ioctl.h>
#include <linux/gpio.h>
#include <time.h>

static inline uint64_t now_ns(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000000000ULL + t.tv_nsec;
}

int hx_frame(int dt, int sck, int *result) {
    struct gpiohandle_data high = {{1}}, low = {{0}}, bit = {{0}};
    int n = 0;
    for (int i = 0; i < 25; ++i) {
        uint64_t start = now_ns();
        if (ioctl(sck, GPIOHANDLE_SET_LINE_VALUES_IOCTL, &high) < 0) return 1;
        uint64_t edge = now_ns();
        while (now_ns() - edge < 1000) {}
        if (ioctl(sck, GPIOHANDLE_SET_LINE_VALUES_IOCTL, &low) < 0) return 1;
        if (now_ns() - start > 49000) return 2;
        if (ioctl(dt, GPIOHANDLE_GET_LINE_VALUES_IOCTL, &bit) < 0) return 1;
        if (i < 24) n = (n << 1) | bit.values[0];
        else if (!bit.values[0]) return 3;
    }
    if (n == 0x800000 || n == 0x7fffff) return 4;
    *result = n & 0x800000 ? n - 0x1000000 : n;
    return 0;
}
