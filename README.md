# 一加 8 Linux 内核修复

本项目维护 OnePlus 8（instantnoodle）的 Linux 6.16.7 配置和修复补丁，使用同一份候选源码分别构建基线和修补版。项目从现有 Linux 启动镜像提取配置。记录了基线的来源，但目前尚未证实历史启动镜像对应的精确源码。

| 构建 | 内容 |
| --- | --- |
| baseline | 现有 Linux 配置，经同一构建工具链归一化 |
| repaired | 基线加 BinderFS、DMA-BUF 系统堆、UAS 和 RTL8152/RTL8153 配置 |

从 [Actions](https://github.com/NingLing520/oneplus8-linux-repair/actions) 打开成功的运行记录。两个产物分别包含 ARM64 内核、设备树、对应版本的模块、配置差异、构建记录和 SHA-256 清单。产物是构建组件，手机启动及恢复验证完成后再制作适用的启动包。

[补丁与对照说明](docs/repair.md)记录了第一轮工作及硬件待验证项。上游源码来自 [Xo666/mainline-instantnoodle](https://github.com/Xo666/mainline-instantnoodle)，具体提交见 `source-commit.txt`。内核配置及补丁沿用 GPL-2.0-only。仓库保存公开代码、配置及说明。原厂固件、个人设备备份及现有启动镜像存放在设备所有者本地。

[X55 基带故障与实验补丁](docs/x55.md)单独维护。模拟启动测试覆盖 BinderFS 与 DMA-BUF，切换到真机前仍需验证独立恢复路径。

[首轮验证记录](docs/verification.md)汇总了 ARM64 构建、QEMU 启动测试和 X55 驱动实验的结果。
