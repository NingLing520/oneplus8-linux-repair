// SPDX-License-Identifier: GPL-2.0-only
#include <errno.h>
#include <fcntl.h>
#include <linux/android/binderfs.h>
#include <linux/dma-buf.h>
#include <linux/dma-heap.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/utsname.h>
#include <unistd.h>

static void finish(int ok, const char *detail)
{
    puts(ok ? detail : "OP8_SMOKE_FAIL");
    if (!ok)
        perror(detail);
    fflush(NULL);
    sync();
    reboot(RB_POWER_OFF);
    _exit(ok ? EXIT_SUCCESS : EXIT_FAILURE);
}

static int create_binder(const char *control, const char *device, dev_t *id)
{
    struct binderfs_device request = { .name = "op8-smoke-binder" };
    struct stat state;
    int fd = open(control, O_RDONLY | O_CLOEXEC);
    if (fd == -1)
        return -1;
    if (ioctl(fd, BINDER_CTL_ADD, &request) == -1 || stat(device, &state) == -1) {
        close(fd);
        return -1;
    }
    close(fd);
    if (!S_ISCHR(state.st_mode)) {
        errno = EINVAL;
        return -1;
    }
    *id = state.st_rdev;
    return 0;
}

static int exercise_dma_heap(int heap)
{
    struct dma_heap_allocation_data allocation = {
        .len = 4096,
        .fd_flags = O_RDWR | O_CLOEXEC,
    };
    struct dma_buf_sync sync_operation = { .flags = DMA_BUF_SYNC_START | DMA_BUF_SYNC_RW };
    if (ioctl(heap, DMA_HEAP_IOCTL_ALLOC, &allocation) == -1)
        return -1;

    int result = -1;
    void *buffer = mmap(NULL, 4096, PROT_READ | PROT_WRITE, MAP_SHARED, allocation.fd, 0);
    if (buffer == MAP_FAILED)
        goto close_buffer;
    if (ioctl(allocation.fd, DMA_BUF_IOCTL_SYNC, &sync_operation) == -1)
        goto unmap;

    memset(buffer, 0x5a, 4096);
    sync_operation.flags = DMA_BUF_SYNC_END | DMA_BUF_SYNC_RW;
    result = ioctl(allocation.fd, DMA_BUF_IOCTL_SYNC, &sync_operation);
unmap:
    munmap(buffer, 4096);
close_buffer:
    close(allocation.fd);
    return result;
}

int main(void)
{
    struct utsname identity;
    int mounted;
    int mount_error;
    int heap;
    char expected_release[80];
    const char *variant = getenv("op8_variant");

    if (mount("devtmpfs", "/dev", "devtmpfs", 0, NULL) == -1 && errno != EBUSY)
        _exit(EXIT_FAILURE);
    int console = open("/dev/console", O_RDWR);
    if (console >= 0) {
        dup2(console, STDOUT_FILENO);
        dup2(console, STDERR_FILENO);
        if (console > STDERR_FILENO)
            close(console);
    }
    if (!variant || (strcmp(variant, "baseline") && strcmp(variant, "repaired")))
        finish(0, "missing test variant");
    snprintf(expected_release, sizeof(expected_release), "6.16.7-op8-%s", variant);
    if (uname(&identity) == -1 || strcmp(identity.release, expected_release))
        finish(0, "unexpected running kernel release");

    mounted = mount("binder", "/binder1", "binder", 0, NULL);
    mount_error = errno;
    heap = open("/dev/dma_heap/system", O_RDWR | O_CLOEXEC);
    if (!strcmp(variant, "baseline")) {
        if (mounted != -1 || mount_error != ENODEV || heap != -1 || errno != ENOENT)
            finish(0, "baseline has unexpected BinderFS or system heap");
        finish(1, "OP8_SMOKE_PASS baseline");
    }

    if (mounted == -1) {
        errno = mount_error;
        finish(0, "could not mount BinderFS");
    }
    if (heap == -1 || exercise_dma_heap(heap) == -1)
        finish(0, "DMA-BUF system heap allocation or CPU access");
    close(heap);

    if (mount("binder", "/binder2", "binder", 0, NULL) == -1)
        finish(0, "second BinderFS mount");
    dev_t first;
    dev_t second;
    if (create_binder("/binder1/binder-control", "/binder1/op8-smoke-binder", &first) == -1 ||
        create_binder("/binder2/binder-control", "/binder2/op8-smoke-binder", &second) == -1)
        finish(0, "could not allocate BinderFS devices");
    if (first == second)
        finish(0, "BinderFS mounts returned the same device");
    finish(1, "OP8_SMOKE_PASS repaired");
    return EXIT_SUCCESS;
}
