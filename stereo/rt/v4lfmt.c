// v4lfmt.c — 枚举 V4L2 设备支持的格式/分辨率/帧率
// 用法： v4lfmt /dev/video0
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>
#include <linux/videodev2.h>

static void fourcc_str(unsigned int f, char out[5]) {
    out[0] = f & 0xff; out[1] = (f >> 8) & 0xff; out[2] = (f >> 16) & 0xff; out[3] = (f >> 24) & 0xff; out[4] = 0;
}

int main(int argc, char **argv) {
    const char *dev = argc > 1 ? argv[1] : "/dev/video0";
    int fd = open(dev, O_RDWR);
    struct v4l2_capability cap;
    struct v4l2_fmtdesc fmt;
    if (fd < 0) { perror(dev); return 1; }
    if (ioctl(fd, VIDIOC_QUERYCAP, &cap) == 0)
        printf("%s: %s (%s)\n", dev, cap.card, cap.driver);

    memset(&fmt, 0, sizeof(fmt));
    fmt.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    for (fmt.index = 0; ; fmt.index++) {
        char cc[5];
        if (ioctl(fd, VIDIOC_ENUM_FMT, &fmt) < 0) break;
        fourcc_str(fmt.pixelformat, cc);
        printf("  format %s  %s\n", cc, fmt.description);

        struct v4l2_frmsizeenum fs;
        memset(&fs, 0, sizeof(fs));
        fs.pixel_format = fmt.pixelformat;
        for (fs.index = 0; ; fs.index++) {
            if (ioctl(fd, VIDIOC_ENUM_FRAMESIZES, &fs) < 0) break;
            if (fs.type == V4L2_FRMSIZE_TYPE_DISCRETE) {
                printf("    %ux%u", fs.discrete.width, fs.discrete.height);
                struct v4l2_frmivalenum fi;
                memset(&fi, 0, sizeof(fi));
                fi.pixel_format = fmt.pixelformat;
                fi.width = fs.discrete.width;
                fi.height = fs.discrete.height;
                for (fi.index = 0; ; fi.index++) {
                    if (ioctl(fd, VIDIOC_ENUM_FRAMEINTERVALS, &fi) < 0) break;
                    if (fi.type == V4L2_FRMIVAL_TYPE_DISCRETE && fi.discrete.numerator)
                        printf(" %ufps", fi.discrete.denominator / fi.discrete.numerator);
                }
                printf("\n");
            } else {
                printf("    stepwise %ux%u..%ux%u\n",
                       fs.stepwise.min_width, fs.stepwise.min_height,
                       fs.stepwise.max_width, fs.stepwise.max_height);
            }
        }
    }
    close(fd);
    return 0;
}
