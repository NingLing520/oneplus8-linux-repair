# 首轮验证记录 · 2026-12-08

| 检查 | 结果 |
| --- | --- |
| ARM64 基线版与修补版 | 编译、OnePlus 8 设备树构建、模块安装与 SHA-256 校验通过。 [构建记录](https://github.com/NingLing520/oneplus8-linux-repair/actions/runs/47981899456) |
| QEMU 启动对照 | 两版都启动成功。基线版确认缺少 BinderFS 和 DMA-BUF 系统堆。修补版确认可分别挂载两套 BinderFS、分配独立设备，以及从 DMA-BUF 系统堆申请、映射和访问内存。 [测试记录](https://github.com/NingLing520/oneplus8-linux-repair/actions/runs/47984208792) |
| USB 模块 | 修补版的 UAS、RTL8152 模块已编译，版本标记与内核一致。外设连接和供电需要真机验证。 |
| X55 实验 | 独立的驱动改动通过 ARM64 编译检查。其固件加载、数据连接与 GNSS 仍待受控真机验证。 [编译记录](https://github.com/NingLing520/oneplus8-linux-repair/actions/runs/47980691150) |

两套构建产物的 IKCONFIG 与各自保存的配置完全一致。候选源码生成的设备树与原有附加设备树只差两个字节，均位于前摄 `rotation` 属性。离线启动候选包保留了原有附加设备树、启动参数和结构，并分别加入对应内核版本的模块。两个启动候选文件均为 53,477,376 字节，已重新解析并校验。原始模板和离线候选文件只保存在本机。

现有 Debian 系统通过 SSH 完成只读核对。剩余的真机阶段需要独立救援连接、根文件系统模块树准备和设备所有者确认。

## 真机临时启动补充

已通过 TWRP 备份并校验两套 boot 和 DTBO 分区。第一次可确认的修补内核进入了 Debian，但无线驱动早期探测因缺少固件失败。把原系统中经校验的 QCA6390 固件加入本地 initramfs 后，临时启动恢复 SSH；真机的 BinderFS 双挂载与设备分配通过。没有刷写启动分区。原因和本地打包步骤见 [启动验证说明](boot-validation.md)。
