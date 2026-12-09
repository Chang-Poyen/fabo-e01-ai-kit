// cap_pairs.c — 双目标定采集器（独立原生程序，不依赖任何 App）
//
// 同时打开 /dev/video0、/dev/video1，按固定间隔抓"时间戳最近"的一对帧，
// 存成 PPM（P6），并在 manifest.csv 里记录两路时间戳与偏差。
//
// 用法：
//   cap_pairs /sdcard/stereo/pairs 40 500      # 40 对，间隔 500ms
//   cap_pairs /sdcard/stereo/pairs 100 300     # 100 对，间隔 300ms
//
// 参数：outdir count interval_ms [width height]
// 说明：
//   - 偏差超过 1 帧（33ms）的帧对直接丢弃，不落盘
//   - 只读相机，不改任何系统状态；Ctrl-C 可提前结束
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#include <linux/videodev2.h>

#define NBUF 4
#define MAX_SKEW_US 33000

static volatile int g_stop = 0;
static void on_sig(int s) { (void)s; g_stop = 1; }

struct cam {
    const char *path;
    int fd;
    void *buf[NBUF];
    size_t len[NBUF];
    uint8_t *latest;      // 最近一帧（YUYV 或 JPEG）
    size_t latest_len;
    int64_t latest_ts;
    uint32_t latest_seq;
    int has_latest;
};

static int g_w = 640, g_h = 480;
static int g_jpeg = 0;   /* 1: 直接存相机 MJPEG，1/10 体积 */

static int64_t tv_us(struct timeval *tv) {
    return (int64_t)tv->tv_sec * 1000000LL + tv->tv_usec;
}

static int cam_open(struct cam *c) {
    struct v4l2_capability cap;
    struct v4l2_format fmt;
    struct v4l2_requestbuffers req;
    int i;

    c->fd = open(c->path, O_RDWR | O_NONBLOCK);
    if (c->fd < 0) { fprintf(stderr, "%s: open: %s\n", c->path, strerror(errno)); return -1; }
    if (ioctl(c->fd, VIDIOC_QUERYCAP, &cap) < 0) {
        fprintf(stderr, "%s: QUERYCAP: %s\n", c->path, strerror(errno)); return -1;
    }

    memset(&fmt, 0, sizeof(fmt));
    fmt.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    fmt.fmt.pix.width = (uint32_t)g_w;
    fmt.fmt.pix.height = (uint32_t)g_h;
    fmt.fmt.pix.pixelformat = g_jpeg ? V4L2_PIX_FMT_MJPEG : V4L2_PIX_FMT_YUYV;
    fmt.fmt.pix.field = V4L2_FIELD_ANY;
    if (ioctl(c->fd, VIDIOC_S_FMT, &fmt) < 0) {
        fprintf(stderr, "%s: S_FMT: %s\n", c->path, strerror(errno)); return -1;
    }
    g_w = fmt.fmt.pix.width;
    g_h = fmt.fmt.pix.height;
    fprintf(stderr, "%s: %ux%u YUYV\n", c->path, g_w, g_h);

    memset(&req, 0, sizeof(req));
    req.count = NBUF;
    req.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    req.memory = V4L2_MEMORY_MMAP;
    if (ioctl(c->fd, VIDIOC_REQBUFS, &req) < 0) {
        fprintf(stderr, "%s: REQBUFS: %s\n", c->path, strerror(errno)); return -1;
    }
    for (i = 0; i < (int)req.count && i < NBUF; i++) {
        struct v4l2_buffer b;
        memset(&b, 0, sizeof(b));
        b.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
        b.memory = V4L2_MEMORY_MMAP;
        b.index = i;
        if (ioctl(c->fd, VIDIOC_QUERYBUF, &b) < 0) return -1;
        c->len[i] = b.length;
        c->buf[i] = mmap(NULL, b.length, PROT_READ | PROT_WRITE, MAP_SHARED, c->fd, b.m.offset);
        if (c->buf[i] == MAP_FAILED) return -1;
        if (ioctl(c->fd, VIDIOC_QBUF, &b) < 0) return -1;
    }
    c->latest = malloc(g_jpeg ? (1024 * 1024) : (size_t)g_w * g_h * 2);
    if (!c->latest) return -1;
    {
        enum v4l2_buf_type t = V4L2_BUF_TYPE_VIDEO_CAPTURE;
        if (ioctl(c->fd, VIDIOC_STREAMON, &t) < 0) {
            fprintf(stderr, "%s: STREAMON: %s\n", c->path, strerror(errno)); return -1;
        }
    }
    return 0;
}

// 处理一路的可读事件：dequeue、拷贝最新帧、requeue
static void pump(struct cam *c) {
    struct v4l2_buffer b;
    memset(&b, 0, sizeof(b));
    b.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    b.memory = V4L2_MEMORY_MMAP;
    if (ioctl(c->fd, VIDIOC_DQBUF, &b) < 0) return;
    if (b.index < NBUF && b.bytesused > 0) {
        size_t n = g_jpeg ? (size_t)b.bytesused : (size_t)g_w * g_h * 2;
        size_t cap = g_jpeg ? (1024 * 1024) : (size_t)g_w * g_h * 2;
        if (n <= cap) {
            memcpy(c->latest, c->buf[b.index], n);
            c->latest_len = n;
            c->latest_ts = tv_us(&b.timestamp);
            c->latest_seq = b.sequence;
            c->has_latest = 1;
        }
    }
    ioctl(c->fd, VIDIOC_QBUF, &b);
}

static int clampi(int v) { return v < 0 ? 0 : (v > 255 ? 255 : v); }

// YUYV -> RGB24，写 PPM(P6)
static int write_raw(const char *path, const uint8_t *data, size_t n) {
    FILE *f = fopen(path, "wb");
    if (!f) { fprintf(stderr, "fopen %s: %s\n", path, strerror(errno)); return -1; }
    fwrite(data, 1, n, f);
    fclose(f);
    return 0;
}

static int write_ppm(const char *path, const uint8_t *yuyv) {
    FILE *f = fopen(path, "wb");
    int i, n = g_w * g_h / 2;
    uint8_t *row;
    if (!f) { fprintf(stderr, "fopen %s: %s\n", path, strerror(errno)); return -1; }
    fprintf(f, "P6\n%d %d\n255\n", g_w, g_h);
    row = malloc((size_t)g_w * 3);
    if (!row) { fclose(f); return -1; }
    int ppr = g_w / 2;   /* 每行 YUYV 组数（每组 2 像素） */
    for (i = 0; i < n; i++) {
        const uint8_t *p = yuyv + i * 4;
        int y0 = p[0], u = p[1], y1 = p[2], v = p[3];
        int c0 = y0 - 16, c1 = y1 - 16, d = u - 128, e = v - 128;
        int x = (i % ppr) * 2;   /* 行内像素偏移 0,2,4,... */
        row[x * 3 + 0] = (uint8_t)clampi((298 * c0 + 409 * e + 128) >> 8);
        row[x * 3 + 1] = (uint8_t)clampi((298 * c0 - 100 * d - 208 * e + 128) >> 8);
        row[x * 3 + 2] = (uint8_t)clampi((298 * c0 + 516 * d + 128) >> 8);
        row[x * 3 + 3] = (uint8_t)clampi((298 * c1 + 409 * e + 128) >> 8);
        row[x * 3 + 4] = (uint8_t)clampi((298 * c1 - 100 * d - 208 * e + 128) >> 8);
        row[x * 3 + 5] = (uint8_t)clampi((298 * c1 + 516 * d + 128) >> 8);
        if ((i % ppr) == ppr - 1) {
            fwrite(row, 1, (size_t)g_w * 3, f);
        }
    }
    free(row);
    fclose(f);
    return 0;
}

static void mkdir_p(const char *path) {
    char tmp[512];
    size_t i, len;
    snprintf(tmp, sizeof(tmp), "%s", path);
    len = strlen(tmp);
    for (i = 1; i < len; i++) {
        if (tmp[i] == '/') {
            tmp[i] = 0;
            mkdir(tmp, 0777);
            tmp[i] = '/';
        }
    }
    mkdir(tmp, 0777);
}

int main(int argc, char **argv) {
    const char *outdir = argc > 1 ? argv[1] : "/sdcard/stereo/pairs";
    int want = argc > 2 ? atoi(argv[2]) : 30;
    int interval_ms = argc > 3 ? atoi(argv[3]) : 500;
    struct cam L, R;
    int saved = 0, dropped = 0;
    char path[512];
    FILE *mani;
    int64_t start = (int64_t)time(NULL);

    if (argc > 4) g_w = atoi(argv[4]);
    if (argc > 5) g_h = atoi(argv[5]);
    if (argc > 6 && (strcmp(argv[6], "jpg") == 0 || strcmp(argv[6], "jpeg") == 0)) g_jpeg = 1;

    signal(SIGINT, on_sig);
    signal(SIGTERM, on_sig);

    memset(&L, 0, sizeof(L)); memset(&R, 0, sizeof(R));
    L.path = "/dev/video0"; R.path = "/dev/video1";

    mkdir_p(outdir);
    snprintf(path, sizeof(path), "%s/manifest.csv", outdir);
    mani = fopen(path, "w");
    if (!mani) { fprintf(stderr, "manifest: %s\n", strerror(errno)); return 1; }
    fprintf(mani, "index,ts_l_us,ts_r_us,skew_us,seq_l,seq_r\n");

    if (cam_open(&L) < 0) return 1;
    if (cam_open(&R) < 0) return 1;
    fprintf(stderr, "capture %d pairs @ %d ms -> %s (%dx%d)\n", want, interval_ms, outdir, g_w, g_h);

    {
        int64_t next_tick = (int64_t)time(NULL) * 0; // 用 us 计时
        int64_t now_us;
        struct timespec ts;
        clock_gettime(CLOCK_MONOTONIC, &ts);
        now_us = (int64_t)ts.tv_sec * 1000000LL + ts.tv_nsec / 1000;
        next_tick = now_us;

        while (!g_stop && saved < want) {
            struct pollfd pfd[2] = { {L.fd, POLLIN, 0}, {R.fd, POLLIN, 0} };
            int r = poll(pfd, 2, 50);
            if (r > 0) {
                if (pfd[0].revents & POLLIN) pump(&L);
                if (pfd[1].revents & POLLIN) pump(&R);
            }
            clock_gettime(CLOCK_MONOTONIC, &ts);
            now_us = (int64_t)ts.tv_sec * 1000000LL + ts.tv_nsec / 1000;
            if (now_us < next_tick) continue;
            next_tick += (int64_t)interval_ms * 1000;

            if (!L.has_latest || !R.has_latest) { dropped++; continue; }
            {
                int64_t skew = L.latest_ts - R.latest_ts;
                int64_t askew = skew < 0 ? -skew : skew;
                if (askew > MAX_SKEW_US) { dropped++; continue; }

                if (g_jpeg) {
                    snprintf(path, sizeof(path), "%s/cap_%03d_L.jpg", outdir, saved);
                    if (write_raw(path, L.latest, L.latest_len) < 0) break;
                    snprintf(path, sizeof(path), "%s/cap_%03d_R.jpg", outdir, saved);
                    if (write_raw(path, R.latest, R.latest_len) < 0) break;
                } else {
                    snprintf(path, sizeof(path), "%s/cap_%03d_L.ppm", outdir, saved);
                    if (write_ppm(path, L.latest) < 0) break;
                    snprintf(path, sizeof(path), "%s/cap_%03d_R.ppm", outdir, saved);
                    if (write_ppm(path, R.latest) < 0) break;
                }

                fprintf(mani, "%d,%lld,%lld,%lld,%u,%u\n", saved,
                        (long long)L.latest_ts, (long long)R.latest_ts,
                        (long long)skew, L.latest_seq, R.latest_seq);
                fflush(mani);
                printf("pair %d/%d skew=%.1fms\n", saved + 1, want, askew / 1000.0);
                fflush(stdout);
                saved++;
            }
        }
    }

    {
        enum v4l2_buf_type t = V4L2_BUF_TYPE_VIDEO_CAPTURE;
        ioctl(L.fd, VIDIOC_STREAMOFF, &t);
        ioctl(R.fd, VIDIOC_STREAMOFF, &t);
    }
    fclose(mani);
    fprintf(stderr, "done: saved=%d dropped=%d elapsed=%lds -> %s\n",
            saved, dropped, (long)((int64_t)time(NULL) - start), outdir);
    return saved > 0 ? 0 : 2;
}
