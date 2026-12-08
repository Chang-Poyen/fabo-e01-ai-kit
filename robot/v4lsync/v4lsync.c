// v4lsync.c — 读 /dev/video0、/dev/video1 的 V4L2 帧时间戳，量两路同帧偏差。
//
// 用法（设备上，shell 即可，/dev/video* 0666 + SELinux permissive）：
//   v4lsync /dev/video0 /dev/video1 640 480 10
//
// 输出：
//   - 每路实际帧率、时间戳标志（MONOTONIC / REALTIME）
//   - 左右帧按时间戳最近邻配对后的偏差统计（ms，以及折算成 30fps 的帧数）
//   - 每对的序号差（左右各自 sequence 的差）
//
// 只读、不写盘、跑完自动停流退出。
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
#include <linux/videodev2.h>

#define NBUF 4
#define MAXF 4000

struct cam {
    const char *path;
    int fd;
    void *buf[NBUF];
    size_t len[NBUF];
    uint32_t flags;
    int nframes;
    int64_t ts[MAXF];
    uint32_t seq[MAXF];
};

static int g_w = 640, g_h = 480;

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
    fprintf(stderr, "%s: %s (%s)\n", c->path, cap.card, cap.driver);

    memset(&fmt, 0, sizeof(fmt));
    fmt.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    fmt.fmt.pix.width = (uint32_t)g_w;
    fmt.fmt.pix.height = (uint32_t)g_h;
    fmt.fmt.pix.pixelformat = V4L2_PIX_FMT_YUYV;
    fmt.fmt.pix.field = V4L2_FIELD_ANY;
    if (ioctl(c->fd, VIDIOC_S_FMT, &fmt) < 0) {
        fprintf(stderr, "%s: S_FMT: %s\n", c->path, strerror(errno)); return -1;
    }
    fprintf(stderr, "%s: %ux%u fmt=%.4s size=%u bytes\n", c->path,
            fmt.fmt.pix.width, fmt.fmt.pix.height,
            (char *)&fmt.fmt.pix.pixelformat, fmt.fmt.pix.sizeimage);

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
        if (ioctl(c->fd, VIDIOC_QUERYBUF, &b) < 0) {
            fprintf(stderr, "%s: QUERYBUF: %s\n", c->path, strerror(errno)); return -1;
        }
        c->len[i] = b.length;
        c->buf[i] = mmap(NULL, b.length, PROT_READ | PROT_WRITE, MAP_SHARED, c->fd, b.m.offset);
        if (c->buf[i] == MAP_FAILED) {
            fprintf(stderr, "%s: mmap: %s\n", c->path, strerror(errno)); return -1;
        }
        if (ioctl(c->fd, VIDIOC_QBUF, &b) < 0) {
            fprintf(stderr, "%s: QBUF: %s\n", c->path, strerror(errno)); return -1;
        }
    }
    {
        enum v4l2_buf_type t = V4L2_BUF_TYPE_VIDEO_CAPTURE;
        if (ioctl(c->fd, VIDIOC_STREAMON, &t) < 0) {
            fprintf(stderr, "%s: STREAMON: %s\n", c->path, strerror(errno)); return -1;
        }
    }
    return 0;
}

static int cmp_i64(const void *a, const void *b) {
    int64_t x = *(const int64_t *)a, y = *(const int64_t *)b;
    return (x > y) - (x < y);
}

int main(int argc, char **argv) {
    struct cam L, R;
    const char *dev0 = argc > 1 ? argv[1] : "/dev/video0";
    const char *dev1 = argc > 2 ? argv[2] : "/dev/video1";
    int secs = argc > 5 ? atoi(argv[5]) : 10;
    if (argc > 3) g_w = atoi(argv[3]);
    if (argc > 4) g_h = atoi(argv[4]);
    int64_t t_end;
    int64_t diffs[MAXF];
    int ndiff = 0, i, j;
    int64_t sum = 0, maxd = 0;

    memset(&L, 0, sizeof(L)); memset(&R, 0, sizeof(R));
    L.path = dev0; R.path = dev1;

    if (cam_open(&L) < 0) return 1;
    if (cam_open(&R) < 0) return 1;

    t_end = (int64_t)time(NULL) + secs;
    while (time(NULL) < t_end) {
        struct pollfd pfd[2] = { {L.fd, POLLIN, 0}, {R.fd, POLLIN, 0} };
        int r = poll(pfd, 2, 1000);
        if (r < 0) { if (errno == EINTR) continue; break; }
        for (i = 0; i < 2; i++) {
            struct cam *c = i == 0 ? &L : &R;
            struct v4l2_buffer b;
            if (!(pfd[i].revents & POLLIN)) continue;
            memset(&b, 0, sizeof(b));
            b.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
            b.memory = V4L2_MEMORY_MMAP;
            if (ioctl(c->fd, VIDIOC_DQBUF, &b) < 0) continue;
            if (c->nframes < MAXF) {
                c->ts[c->nframes] = tv_us(&b.timestamp);
                c->seq[c->nframes] = b.sequence;
                c->flags = b.flags;
                c->nframes++;
            }
            ioctl(c->fd, VIDIOC_QBUF, &b);
        }
    }

    {
        enum v4l2_buf_type t = V4L2_BUF_TYPE_VIDEO_CAPTURE;
        ioctl(L.fd, VIDIOC_STREAMOFF, &t);
        ioctl(R.fd, VIDIOC_STREAMOFF, &t);
    }

    printf("# dev0=%s frames=%d\n", L.path, L.nframes);
    printf("# dev1=%s frames=%d\n", R.path, R.nframes);
    printf("# raw flags: L=0x%x R=0x%x\n", L.flags, R.flags);
    printf("# ts_flags: L=%s%s R=%s%s\n",
           (L.flags & V4L2_BUF_FLAG_TIMESTAMP_MONOTONIC) ? "MONOTONIC" : "",
           (L.flags & V4L2_BUF_FLAG_TIMESTAMP_COPY) ? "+COPY" : "",
           (R.flags & V4L2_BUF_FLAG_TIMESTAMP_MONOTONIC) ? "MONOTONIC" : "",
           (R.flags & V4L2_BUF_FLAG_TIMESTAMP_COPY) ? "+COPY" : "");

    if (L.nframes > 1 && R.nframes > 1) {
        double fl = (L.ts[L.nframes - 1] - L.ts[0]) / 1e6 / (L.nframes - 1);
        double fr = (R.ts[R.nframes - 1] - R.ts[0]) / 1e6 / (R.nframes - 1);
        printf("# avg interval: L=%.2f ms (%.1f fps)  R=%.2f ms (%.1f fps)\n",
               fl * 1000, 1.0 / fl, fr * 1000, 1.0 / fr);
    }

    // 每个左帧找时间戳最近的右帧
    for (i = 0; i < L.nframes; i++) {
        int64_t best = -1; int64_t bestd = -1;
        for (j = 0; j < R.nframes; j++) {
            int64_t d = L.ts[i] - R.ts[j];
            int64_t ad = d < 0 ? -d : d;
            if (bestd < 0 || ad < bestd) { bestd = ad; best = j; }
        }
        if (best < 0) continue;
        {
            int64_t signed_d = L.ts[i] - R.ts[best];
            diffs[ndiff++] = signed_d;
            sum += signed_d < 0 ? -signed_d : signed_d;
            if ((signed_d < 0 ? -signed_d : signed_d) > maxd) maxd = signed_d < 0 ? -signed_d : signed_d;
        }
    }

    if (ndiff == 0) {
        printf("# no paired frames\n");
        return 0;
    }

    {
        int64_t sorted[MAXF];
        double mean_abs = (double)sum / ndiff;
        memcpy(sorted, diffs, sizeof(int64_t) * ndiff);
        qsort(sorted, ndiff, sizeof(int64_t), cmp_i64);
        {
            int64_t p50 = sorted[ndiff / 2];
            int64_t p95 = sorted[(int)(ndiff * 0.95)];
            int64_t p05 = sorted[(int)(ndiff * 0.05)];
            printf("pairs=%d\n", ndiff);
            printf("signed skew us: min=%lld p05=%lld p50=%lld p95=%lld max=%lld\n",
                   (long long)sorted[0], (long long)p05, (long long)p50,
                   (long long)p95, (long long)sorted[ndiff - 1]);
            printf("abs skew: mean=%.2f ms  p50=%.2f ms  p95=%.2f ms  max=%.2f ms\n",
                   mean_abs / 1000.0, (double)p50 / 1000.0,
                   (double)p95 / 1000.0, (double)maxd / 1000.0);
            printf("at 30fps: mean=%.2f frame  p95=%.2f frame  max=%.2f frame\n",
                   (mean_abs / 1000.0) / 33.3, ((double)p95 / 1000.0) / 33.3,
                   ((double)maxd / 1000.0) / 33.3);
        }
    }
    return 0;
}
