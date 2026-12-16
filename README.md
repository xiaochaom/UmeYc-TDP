# UmeYc-TDP

**简体中文** · [English](./README.en.md) · [下载](https://github.com/xiaochaom/UmeYc-TDP/releases) · [反馈问题](https://github.com/xiaochaom/UmeYc-TDP/issues)

UmeYc-TDP 是面向 SteamOS 和其他 Linux 掌机的 Decky Loader 插件。你可以为每款游戏分别设置电池和插电时的功耗，也可以让插件根据游戏帧率自动调整 TDP，尽量用更低的功耗维持目标帧率。

**直接上游**为 Aarron Lee 的 SimpleDeckyTDP。本分支基于上游 v1.0.8 开发，沿用其设备适配和硬件控制功能，新增按供电状态切换的自动与手动功耗配置。[上游仓库](https://github.com/aarron-lee/SimpleDeckyTDP) · [基线提交 549fdd2](https://github.com/aarron-lee/SimpleDeckyTDP/commit/549fdd27fd00e8841ae699fdc5ba62e4099331ab)

## 功耗模式

| 模式 | 电池 | 独立插电 | 调节方式 |
| --- | --- | --- | --- |
| 自动 | 5–35 W | 5–55 W | 根据实际帧率动态调整 TDP |
| 手动 | 5–50 W | 5–120 W | 应用指定的固定 TDP |

实际可用范围受设备和固件限制。面板中的瓦数表示插件设置的 TDP，整机耗电还包括屏幕、内存等部件的功耗。

- **全局与单游戏档案**。默认使用全局设置。启用单游戏档案后，可为当前游戏保存独立设置。每份档案分别保存自动和手动参数。
- **电池与插电**。电池设置始终生效。自动和手动模式下的「启用独立插电功耗」均默认开启，可分别关闭。关闭时，插电沿用电池设置，包括自动模式的目标帧率和功耗范围。
- **硬件控制**。根据设备和驱动支持情况，面板还提供 CPU 调频策略、能效偏好（EPP）、CPU Boost、SMT 和 GPU 频率控制。

## 自动调度

新安装和缺少模式设置的旧档案默认使用自动模式。已选择手动模式的档案会沿用手动设置。

自动模式默认从 **25 W** 开始，电池默认目标为 **60 FPS**，独立插电默认目标为 **120 FPS**，均可设为 **30–120 FPS**。目标帧率用于判断何时调整功耗。游戏或 Steam 中的限帧设置仍由你控制。

插件通过 Gamescope 的 `gamescope_control` v6 或更高版本直接读取当前 Steam 游戏的帧时间。帧数据仅保存在内存中，每秒汇总一次并清空队列。调度器通常取三个有效样本的帧率中位数；连续两个样本均低于目标至少 25%，或均高于目标至少 25% 时，提前判断。单次尖峰、卡顿或中断的采样不会触发这个快速路径。关闭性能监控层后，采样仍会继续。

功耗步幅按相对偏差 `|实测 FPS - 目标 FPS| / 目标 FPS` 分档，所有调整均受当前档案和硬件的功耗上下限约束：

| 帧率偏差 | 单次调整 | 判断窗口 |
| --- | --- | --- |
| 小于 10% | 1 W | 3 个有效样本 |
| 10% 至小于 25% | 2 W | 3 个有效样本 |
| 25% 至小于 40% | 3 W | 同向大偏差连续 2 个有效样本即可 |
| 40% 及以上 | 5 W | 同向大偏差连续 2 个有效样本即可 |

- **帧率有余量时**，插件按上述步幅尝试降低功耗。若降功耗后帧率低于固定参考值的 97%，插件会恢复上一档，等待 20 秒，再以最多为失败步幅一半的幅度重试（最小 1 W）。场景帧率变化超过 10% 时，可重新使用完整步幅。接近目标时仍以 1 W 细调。
- **帧率低于目标时**，插件按上述步幅增加功耗。每轮最多试探 `max(3 W, 本轮起始步幅)`，因此一次 5 W 的增加必须经过下一窗口验证，才能继续提高。若整轮提升不足 3% 且仍未接近目标，插件会退回原功耗，尝试以每次 1 W 的幅度维持实测帧率，避免对锁帧或其他瓶颈下的游戏继续加功耗。重复试探的等待时间从 45 秒逐渐延长，最长 300 秒。
- **从加载画面进入游戏后严重掉帧时**，如果当前 TDP 低于起始功耗，连续两次采样都低于目标帧率的一半，就直接恢复到当前档案的起始功耗。若已测出加功耗也无法突破的稳定帧率，两次采样还需低于该帧率的 90%。恢复成功后的 5 秒内暂停试降，仍可继续加功耗。
- **连续 5 秒没有有效帧数据时**，插件会回到当前档案的起始功耗。可在「自动功耗状态」查看当前 TDP 和 Gamescope 帧率。

手动模式的「TDP 轮询」用于定期重新应用固定功耗，适合会自行覆盖 TDP 的设备。自动模式的帧率采样间隔固定为 1 秒。

## Steam 主界面节能

开启 TDP 控制后，退出游戏回到 Steam 主界面时，插件会自动切换到菜单调度。插电和电池供电都以 **60 FPS** 为目标，TDP 从 **10 W** 起步，在 **5–20 W** 内调节，实际范围受设备限制。帧率有余量时，插件会尝试降低功耗。降到下限后，实际帧率仍可以超过 60 FPS。

菜单静止、帧数据稀疏时，插件会跳过掉帧加速逻辑。启动游戏后，插件会切回对应的自动或手动档案。游戏中打开快捷菜单时，游戏档案继续生效。

## 安装与更新

1. 在掌机上安装 Decky Loader。使用其他功耗管理工具时，先停用它们的 TDP 控制，避免多个工具反复覆盖设置。[Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader)
2. 从本项目的发布页下载 `UmeYc-TDP.zip`，在 Decky 的开发者设置中选择从 ZIP 文件安装。更新时同样选择新版 ZIP 包。[UmeYc-TDP Releases](https://github.com/xiaochaom/UmeYc-TDP/releases)
3. 打开 Steam 快捷访问菜单，在 Decky 面板中选择 **UmeYc-TDP**。

手动安装时，将压缩包内的 `UmeYc-TDP` 目录放到 `~/homebrew/plugins/` 下。确认 `~/homebrew/plugins/UmeYc-TDP/plugin.json` 存在后，运行 `sudo systemctl restart plugin_loader.service`。

仓库中的 `install.sh` 目前指向上游 SimpleDeckyTDP。安装本分支请使用上面的 ZIP 包，或按下文从源码构建。

### 从 SimpleDeckyTDP 迁移

1. 停用 SimpleDeckyTDP，备份 `~/homebrew/settings/SimpleDeckyTDP/settings.json` 和已有的 UmeYc-TDP 配置。
2. 如需沿用旧档案，先运行 `sudo systemctl stop plugin_loader.service`。将旧文件复制到 `~/homebrew/settings/UmeYc-TDP/settings.json`，再运行 `sudo systemctl start plugin_loader.service`。复制会覆盖目标文件中的现有档案。
3. 打开插件，核对全局和单游戏档案。插件会将已启用的旧版 `-ac-power` 档案中的 TDP 合并到对应游戏的手动插电设置，并将超过 50 W 的手动电池功耗调整为 50 W。

## 兼容性与排查

主要支持 AMD APU 掌机，Intel 支持处于实验阶段。部分设备使用厂商内核接口，其他 AMD 设备通过 RyzenAdj 写入 TDP。可用控制项取决于机型、内核和驱动。[设备适配说明](./py_modules/devices/README.md)

- **自动模式一直显示等待帧数据**。确认游戏已在 Steam 游戏模式中运行，并检查 Gamescope 是否支持上述接口。缺少该接口时可使用手动模式。
- **插电后功耗范围没变**。检查当前游戏使用的档案，以及当前模式下的独立插电开关。
- **功耗设置被覆盖**。检查其他功耗工具和系统性能设置。查看最近的 Decky 日志可运行 `journalctl -u plugin_loader.service -b -n 100 --no-pager`。

## 从源码构建

在 Linux 构建环境中准备 Node.js、pnpm 10、`jq`、Python 3 和 Decky CLI。在仓库根目录运行以下命令，完整打包流程见[发布工作流](./.github/workflows/release.yml)。

```bash
./scripts/build_i18n_json.sh
pnpm install
pnpm run build
python3 -B -m unittest discover -s tests
decky plugin build "$PWD"
```

前端构建产物位于 `dist/`，完整插件包为 `out/UmeYc-TDP.zip`。

## 致谢与许可证

供电状态判断参考了 PowerDeck，自动调度设计参考了 YeManCC。[PowerDeck](https://github.com/fewtarius/PowerDeck) · [YeManCC](https://github.com/DaVeZhouMK/YeManCC)

感谢上游贡献者、参与 Intel 支持测试的 SteamFork 社区，以及以下项目提供的硬件控制与设备适配基础。[PowerControl](https://github.com/mengmeet/PowerControl) · [hhd-adjustor](https://github.com/hhd-dev/adjustor) · [hhd-hwinfo](https://github.com/hhd-dev/hwinfo) · [RyzenAdj](https://github.com/FlyGoat/RyzenAdj)

本项目采用 BSD 3-Clause 许可证，保留 Aarron Lee 和 Steam Deck Homebrew 的原始版权声明。[许可证全文](./LICENSE)
