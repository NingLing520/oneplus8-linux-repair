# 一加 8 Linux 6.16.7 与 ColorOS F.74 对照修补

A 是现有 `6.16.7_boot.img` 和 `linux_dtbo.img`，B 是 `IN2010_13.1.0.190(CN01)` 的 ColorOS F.74 镜像。本次在电脑上对照镜像并准备源配置补丁。A/B 槽位与真机救援路径仍待验证。

## 首轮补丁

`linux-6.16.7-baseline.config` 逐字节取自 A 的内嵌 `IKCONFIG`。已通过只读 SSH 核对运行中的 `/proc/config.gz`，解压后的 SHA-256 与该基线逐字节一致。`0001-binderfs-dmabuf-usb.patch` 从这个基线修改以下四项。

| 配置 | A 原值 | B 原值 | 补丁 | 用途 |
| --- | --- | --- | --- | --- |
| `CONFIG_ANDROID_BINDERFS` | 关闭 | `y` | `y` | 为 ReDroid 提供可独立挂载的 BinderFS，保留已有 Binder IPC 和设备名 |
| `CONFIG_DMABUF_HEAPS_SYSTEM` | 关闭 | 4.19 无同名项 | `y` | 增加 DMA-BUF 系统堆，保留原有 CMA 堆 |
| `CONFIG_USB_UAS` | 关闭 | 关闭 | `m` | 让兼容 USB SSD 可加载 `uas.ko`，保留既有 USB 大容量存储驱动 |
| `CONFIG_USB_RTL8152` | 关闭 | `y` | `m` | 支持 RTL8152/RTL8153 网卡，保留既有 AX88179 模块 |

A 已有 ARM64 4 KiB 页、MEMFD、所需的常见命名空间、cgroup、seccomp 和 OverlayFS 配置。`CONFIG_USB_CONFIGFS_F_HID` 和外接 UVC 留在 M3 单独验证，避免把 Gadget 和媒体变化混入首轮。补丁没有更改设备树、充电逻辑、已有 USB 角色设置或基带配置。

补丁通过 `git apply --check` 并应用到独立副本。对所涉及的候选源码 Kconfig 声明和现有依赖做了限定范围的求值，四项达到预期。该验证覆盖本补丁涉及的配置，完整 `olddefconfig`、ARM64 编译和真机验证仍待进行。

## 基线与固件证据

- A 是 boot header v0，内核标识为 Linux `6.16.7`，构建号 `#9`，日期 2026-01-09 15:39:53 CST。内核后附 oneplus/instantnoodle FDT，单独的 `linux_dtbo.img` 也是一个 FDT。B 是 boot header v2，内核 `4.19.157-perf+`，`dtbo.img` 是 DTBO 容器。两套文件的结构各自保留。
- 候选源码是 Xo666 的 `8815e2f75da03b236283c713e4e559e36c9e4582`。提交时间为 2026-01-09 15:26:31 CST，后一个前摄提交晚于 A 的构建时间；候选 `op8_defconfig` 中 6,906 个配置项与 A 对照，有 9 项不同，包含工具链和驱动选项。A 的内核没有自动追加 Git 版本标识，当前只能确认这是最接近的已查候选，尚未证明是当时的精确源码。[候选提交](https://github.com/Xo666/mainline-instantnoodle/commit/8815e2f75da03b236283c713e4e559e36c9e4582)
- F.74 原厂设备树能看到 `qcom,ext-sdx55m` 与 PCIe MHI、QMI、RMNET 控制通道。A 的附加设备树有启用的 SM8250 modem PCIe PHY，但未发现对应的外置 SDX55M 控制节点。A 的配置已有部分 MHI、QRTR 与 IPA 支持。M4 下一步需要从实际枚举和日志确定当前 PCIe/MHI 控制器、资源接线与模块状态，再决定主线设备树或驱动改动。M5 仍需验证基带控制通道、定位服务和真机定位；固件存在只能作为线索。

## 后续构建与验收

在具备 Linux 和 ARM64 工具链的构建环境，从候选提交的干净源码开始。将 `repair` 和 `src` 改为对应的绝对路径，下列操作只生成本地构建文件。

```bash
out=$(mktemp -d)
cp "$repair/linux-6.16.7-baseline.config" "$out/.config"
(cd "$out" && git apply --check "$repair/0001-binderfs-dmabuf-usb.patch" &&
  git apply "$repair/0001-binderfs-dmabuf-usb.patch")
make -C "$src" O="$out" ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- olddefconfig
"$src/scripts/diffconfig" "$repair/linux-6.16.7-baseline.config" "$out/.config"
make -C "$src" O="$out" ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- \
  LOCALVERSION=-op8-m1 Image modules dtbs
```

审查 `olddefconfig` 产生的所有差异，并确认 `uas.ko`、`r8152.ko` 与内核版本匹配。先完成 M0 原启动镜像复现和独立救援验证，再制作候选启动镜像。之后按原方案验证 BinderFS 设备分配、ReDroid、USB SSD/UAS 和 RTL8152 网卡，并回归 SSH、Wi-Fi 和 UFS。M4、M5、6.18 LTS 迁移仍列为独立工作包。本轮没有生成刷机镜像。
