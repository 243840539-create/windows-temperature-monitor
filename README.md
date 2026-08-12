# 电脑温度监测

一个轻量、透明、置顶的 Windows 温度悬浮窗。无需安装旧版硬件驱动，不需要关闭 Windows Defender。

## 下载和安装

1. 打开 GitHub 的 **Releases** 页面，下载 `电脑温度监测-windows.zip`。
2. 解压 ZIP。
3. 右键 `安装并开机启动.ps1`，选择“使用 PowerShell 运行”。

安装后会创建桌面快捷方式，并在登录 Windows 后自动启动。

也可以直接双击 `电脑温度监测.exe` 便携运行，不安装、不写注册表。

## 使用

- 拖动悬浮窗：移动位置，程序会记住位置。
- 双击：查看所有可用温区。
- 右键：立即刷新、设置报警温度、移回右下角或退出。
- 状态点：绿色正常、黄色偏高、红色高温、蓝色无数据。
- 默认连续 3 次超过 95°C 才报警，5 分钟内不重复弹出。

## 兼容性

- Windows 10 / Windows 11，64 位。
- 使用 Windows 自带 `Thermal Zone Information` 性能计数器。
- 部分主板或 BIOS 不向 Windows 暴露温区，这类电脑可能显示“无数据”。
- NVIDIA 显卡存在 `nvidia-smi` 时，会额外显示 GPU 温度。

Windows 温区通常代表系统或 ACPI 热区，不一定等同于每个 CPU 核心温度。

## 安全说明

本项目不捆绑 OpenHardwareMonitor、WinRing0 或其他内核驱动，不要求管理员权限，也不建议添加 Windows Defender 排除项。

## 从源码运行

需要 Python 3.10 或更高版本：

```powershell
python temperature_monitor.py
```

构建独立 EXE：

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

## 许可证

MIT License
