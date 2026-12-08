// stereo_stream.c — 双目 MJPEG 直传到 stdout（P1 实时链路，机器人侧）
//
// 用法： stereo_stream [rate_hz] [max_skew_ms]
//   默认 5Hz、33ms 配对偏差上限
//
// 输出帧格式（小端）：
//   magic "STP1" (4) | ts_l us (u64) | ts_r us (u64) | len_l (u32) | len_r (u32)
//   | jpeg_l (len_l) | jpeg_r (len_r)
//
// 只用 MJPEG 直通，不在机器人上解码/编码；配对失败或偏差过大直接丢。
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
#include <sys/socket.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>
#include <linux/videodev2.h>

#define NBUF 4
#define W 640
#define H 480

struct cam {
    const char *path;
    int fd;
    void *buf[NBUF];
    size_t len[NBUF];
    uint8_t *latest;
    size_t latest_len;
    int64_t latest_ts;
    int has;
};

static volatile int g_stop = 0;
static void on_sig(int s) { (void)s; g_stop = 1; }

static int64_t tv_us(struct timeval *tv) {
    return (int64_t)tv->tv_sec * 1000000LL + tv->tv_usec;
}

static int write_all(int fd, const void *buf, size_t n) {
    const uint8_t *p = buf;
    while (n > 0) {
        ssize_t w = write(fd, p, n);
        if (w < 0) { if (errno == EINTR) continue; return -1; }
        p += w; n -= (size_t)w;
    }
    return 0;
}

static int cam_open(struct cam *c) {
    struct v4l2_format fmt;
    struct v4l2_requestbuffers req;
    int i;
    c->fd = open(c->path, O_RDWR | O_NONBLOCK);
    if (c->fd < 0) { perror(c->path); return -1; }
    memset(&fmt, 0, sizeof(fmt));
    fmt.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    fmt.fmt.pix.width = W;
    fmt.fmt.pix.height = H;
    fmt.fmt.pix.pixelformat = V4L2_PIX_FMT_MJPEG;
    fmt.fmt.pix.field = V4L2_FIELD_ANY;
    if (ioctl(c->fd, VIDIOC_S_FMT, &fmt) < 0) { perror("S_FMT"); return -1; }
    if (fmt.fmt.pix.pixelformat != V4L2_PIX_FMT_MJPEG) {
        fprintf(stderr, "%s: 不支持 MJPEG（得到 %.4s）\n", c->path, (char *)&fmt.fmt.pix.pixelformat);
        return -1;
    }
    memset(&req, 0, sizeof(req));
    req.count = NBUF; req.type = V4L2_BUF_TYPE_VIDEO_CAPTURE; req.memory = V4L2_MEMORY_MMAP;
    if (ioctl(c->fd, VIDIOC_REQBUFS, &req) < 0) { perror("REQBUFS"); return -1; }
    for (i = 0; i < (int)req.count && i < NBUF; i++) {
        struct v4l2_buffer b;
        memset(&b, 0, sizeof(b));
        b.type = V4L2_BUF_TYPE_VIDEO_CAPTURE; b.memory = V4L2_MEMORY_MMAP; b.index = i;
        if (ioctl(c->fd, VIDIOC_QUERYBUF, &b) < 0) { perror("QUERYBUF"); return -1; }
        c->len[i] = b.length;
        c->buf[i] = mmap(NULL, b.length, PROT_READ | PROT_WRITE, MAP_SHARED, c->fd, b.m.offset);
        if (c->buf[i] == MAP_FAILED) { perror("mmap"); return -1; }
        if (ioctl(c->fd, VIDIOC_QBUF, &b) < 0) { perror("QBUF"); return -1; }
    }
    c->latest = malloc(1024 * 1024);
    if (!c->latest) return -1;
    {
        enum v4l2_buf_type t = V4L2_BUF_TYPE_VIDEO_CAPTURE;
        if (ioctl(c->fd, VIDIOC_STREAMON, &t) < 0) { perror("STREAMON"); return -1; }
    }
    return 0;
}

static void pump(struct cam *c) {
    struct v4l2_buffer b;
    memset(&b, 0, sizeof(b));
    b.type = V4L2_BUF_TYPE_VIDEO_CAPTURE; b.memory = V4L2_MEMORY_MMAP;
    if (ioctl(c->fd, VIDIOC_DQBUF, &b) < 0) return;
    if (b.bytesused > 0 && b.bytesused <= 1024 * 1024 && b.index < NBUF) {
        memcpy(c->latest, c->buf[b.index], b.bytesused);
        c->latest_len = b.bytesused;
        c->latest_ts = tv_us(&b.timestamp);
        c->has = 1;
    }
    ioctl(c->fd, VIDIOC_QBUF, &b);
}

static void put_u32(uint8_t *p, uint32_t v) { memcpy(p, &v, 4); }
static void put_u64(uint8_t *p, uint64_t v) { memcpy(p, &v, 8); }

int main(int argc, char **argv) {
    int rate = argc > 1 ? atoi(argv[1]) : 5;
    int max_skew = (argc > 2 ? atoi(argv[2]) : 33) * 1000;
    int port = argc > 3 ? atoi(argv[3]) : 0;   /* >0: TCP，否则写 stdout */
    const char *host = argc > 4 ? argv[4] : NULL;  /* 有 host: 主动连过去；没有: 监听本地 */
    int out_fd = 1;
    struct cam L, R;
    int64_t next, now;
    struct timespec ts;
    uint64_t sent = 0, dropped = 0;
    int64_t t_start;

    if (rate < 1 || rate > 30) rate = 5;
    signal(SIGINT, on_sig); signal(SIGTERM, on_sig); signal(SIGPIPE, on_sig);

    if (port > 0) {
        int srv = socket(AF_INET, SOCK_STREAM, 0);
        struct sockaddr_in addr;
        int one = 1;
        if (srv < 0) { perror("socket"); return 1; }
        setsockopt(srv, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));
        memset(&addr, 0, sizeof(addr));
        addr.sin_family = AF_INET;
        addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
        addr.sin_port = htons((uint16_t)port);
        if (host) {
            if (inet_pton(AF_INET, host, &addr.sin_addr) != 1) { fprintf(stderr, "bad host %s\n", host); return 1; }
            if (connect(srv, (struct sockaddr *)&addr, sizeof(addr)) < 0) { perror("connect"); return 1; }
            out_fd = srv;
            fprintf(stderr, "connected to %s:%d\n", host, port);
        } else {
            if (bind(srv, (struct sockaddr *)&addr, sizeof(addr)) < 0) { perror("bind"); return 1; }
            if (listen(srv, 1) < 0) { perror("listen"); return 1; }
            fprintf(stderr, "listening 127.0.0.1:%d\n", port);
            out_fd = accept(srv, NULL, NULL);
            if (out_fd < 0) { perror("accept"); return 1; }
            fprintf(stderr, "client connected\n");
        }
    }

    memset(&L, 0, sizeof(L)); memset(&R, 0, sizeof(R));
    L.path = "/dev/video0"; R.path = "/dev/video1";
    if (cam_open(&L) < 0 || cam_open(&R) < 0) return 1;

    clock_gettime(CLOCK_MONOTONIC, &ts);
    next = (int64_t)ts.tv_sec * 1000000LL + ts.tv_nsec / 1000;
    t_start = next;

    while (!g_stop) {
        struct pollfd pfd[2] = { {L.fd, POLLIN, 0}, {R.fd, POLLIN, 0} };
        int r = poll(pfd, 2, 20);
        if (r > 0) {
            if (pfd[0].revents & POLLIN) pump(&L);
            if (pfd[1].revents & POLLIN) pump(&R);
        }
        clock_gettime(CLOCK_MONOTONIC, &ts);
        now = (int64_t)ts.tv_sec * 1000000LL + ts.tv_nsec / 1000;
        if (now < next) continue;
        next += 1000000LL / rate;

        if (!L.has || !R.has) { dropped++; continue; }
        {
            int64_t skew = L.latest_ts - R.latest_ts;
            if (skew < 0) skew = -skew;
            if (skew > max_skew) { dropped++; continue; }
        }
        {
            uint8_t hdr[28];
            memcpy(hdr, "STP1", 4);
            put_u64(hdr + 4, (uint64_t)L.latest_ts);
            put_u64(hdr + 12, (uint64_t)R.latest_ts);
            put_u32(hdr + 20, (uint32_t)L.latest_len);
            put_u32(hdr + 24, (uint32_t)R.latest_len);
            if (write_all(out_fd, hdr, sizeof(hdr)) < 0) break;
            if (write_all(out_fd, L.latest, L.latest_len) < 0) break;
            if (write_all(out_fd, R.latest, R.latest_len) < 0) break;
            sent++;
        }
        if ((sent % (uint64_t)rate) == 0) {
            double sec = (now - t_start) / 1e6;
            fprintf(stderr, "sent=%llu dropped=%llu %.1ffps\n",
                    (unsigned long long)sent, (unsigned long long)dropped, sec > 0 ? sent / sec : 0);
        }
    }
    {
        enum v4l2_buf_type t = V4L2_BUF_TYPE_VIDEO_CAPTURE;
        ioctl(L.fd, VIDIOC_STREAMOFF, &t);
        ioctl(R.fd, VIDIOC_STREAMOFF, &t);
    }
    fprintf(stderr, "exit: sent=%llu dropped=%llu\n",
            (unsigned long long)sent, (unsigned long long)dropped);
    return 0;
}
