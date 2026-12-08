# 真机启动前的准备

现有 Linux 启动包使用 Android boot v0 头和 4096 字节页。在压缩内核后附带设备树，另带 gzip 压缩的 Debian initramfs。现有 initramfs 有 95 个和 `6.16.7` 配套的早期模块，新版内核的版本后缀分别为 `-op8-baseline` 和 `-op8-repaired`。新旧模块不能混用。

拿到通过校验的构建产物后，运行下面的本地只读审核。它需要 Python 3.10 或更新版本，以及支持 Zstandard 的 tar。输入的现有镜像只保留在本机。

```sh
python scripts/audit-initramfs.py /path/to/6.16.7_boot.img --modules /path/to/modules.tar.zst
```

如果有路径缺失，先逐项确认模块是否改名、移动或已内建。现有 initramfs 也带有一个适配小米及联想设备的 NT36523 屏幕模块。一加 8 的附加设备树实际声明 Samsung AMB655UV01。构建产物已经内建 Samsung 驱动，工具只有在同时核对这两项后，才允许省略该 NT36523 模块。制作真机启动包时，用新内核对应的模块重建 initramfs 和模块依赖索引，并在 Debian 根文件系统中准备同一版本的完整模块树。还要检查附加设备树、启动参数、分区大小与原布局。

首次真机验证前，应从单独的电脑确认救援连接并识别活动槽。保留现有 Debian 启动路径，通过受控的试启动验证 A 组，再验证 B 组。任何手机重启、刷写或槽位变更都需要设备所有者明确确认。

GitHub Actions 的 QEMU 测试使用干净的测试 initramfs，覆盖软件功能。它无法验证该手机的供电、USB 外设、基带、启动加载器或恢复路径。

`prepare_boot.py` 可在本机根据通过校验的 CI 产物准备候选镜像。它保留原模板的启动参数和附加设备树，用对应版本的模块树替换 initramfs 中的旧模块，并检验 96 MiB 分区容量。它需要 Python 3.11+ 和 `zstandard`。产物只用于后续验收，制作文件不会向手机写入任何内容。

## 真机 Wi-Fi 启动修正

首轮真机测试已确认修补内核进入 Debian，BinderFS、DMA-BUF 和 SSH 服务均已启动。无线模块在早期启动时因找不到 QCA6390 的 `amss.bin` 而退出，因此没有无线地址和默认路由。原 Debian 的固件文件可用，原内核能够加载它们。

制作带无线固件的本地候选时，给 `prepare_boot.py` 增加 `--wifi-firmware /path/to/wifi-firmware.tar`。归档必须来自设备已验证的固件目录，内含 `ath11k/QCA6390/hw2.0/{amss,board-2,m3}.bin`，以及可选的 `qca/htbtfw20.tlv`、`qca/htnv20.bin` 一对。工具校验归档路径、类型和冲突，只把这些文件加入 initramfs。内核、附加设备树和启动参数保持原样。归档和生成的启动镜像留在本机。

加固件的候选通过 Fastboot 临时启动后，修补内核在约 11 秒内恢复无线 SSH，实际挂载的两套 BinderFS 可以各自创建 Binder 设备。系统堆节点可见；当前普通 SSH 账号没有直接分配 DMA-BUF 的权限。USB 模块与内核版本匹配，外设仍待真机接入测试。

## 双槽持久启动验证

确认原有 A/B 槽的 Linux 内核、启动命令行和有效设备树一致后，仅将通过真机试启动的修补内容写入 `boot_a`。TWRP 回读确认 A 槽写入内容完全匹配，`boot_b` 和两个独立 DTBO 分区仍与备份哈希匹配。正常重启的 SSH 报告 `6.16.7-op8-repaired` 与 `vbmeta_a`。设备原有的 `qbootctl -m` 服务执行成功。Wi-Fi、SSH、Docker 和 OpenClaw 已验证，B 槽保留原内核供回退。

本机组装步骤由 `scripts/assemble_boot_slot.py` 复现。它分别验证完整分区备份和真机试启动镜像的 SHA-256，再生成与本次写入完全一致的 `boot_a` 文件。原有 AVB 页脚和元数据尺寸保留，工具不会给新内容签名；本次真机使用的是已解锁的引导加载器。该脚本不对设备执行任何操作。
