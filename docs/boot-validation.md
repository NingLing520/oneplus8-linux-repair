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
