# UmeYc-TDP

[简体中文](./README.md) · **English** · [Downloads](https://github.com/xiaochaom/UmeYc-TDP/releases) · [Report an issue](https://github.com/xiaochaom/UmeYc-TDP/issues)

UmeYc-TDP is a Decky Loader plugin for SteamOS and other Linux handhelds. You can set separate power limits for battery and AC power for each game, or let the plugin adjust TDP to keep the game near your target frame rate while saving power.

**Direct upstream** is SimpleDeckyTDP by Aarron Lee. This fork builds on v1.0.8, retains the upstream device support and hardware controls, and adds automatic and manual TDP settings for each power source. [Upstream repository](https://github.com/aarron-lee/SimpleDeckyTDP) · [Base commit 549fdd2](https://github.com/aarron-lee/SimpleDeckyTDP/commit/549fdd27fd00e8841ae699fdc5ba62e4099331ab)

## Power modes

| Mode | On battery | Separate AC settings | Behavior |
| --- | --- | --- | --- |
| Automatic | 5–35 W | 5–55 W | Adjusts TDP based on measured FPS |
| Manual | 5–50 W | 5–120 W | Applies a fixed TDP |

Device and firmware limits apply. The wattage in the panel is the TDP set by the plugin. Total system power also includes the display, memory, and other components.

- **Global and per-game profiles.** The global profile applies by default. Enable per-game profiles to save settings for the current game. Each profile stores automatic and manual settings separately.
- **Battery and AC power.** Every profile has a battery configuration. Each mode has its own **Enable separate plugged-in TDP** switch, which defaults to on. With the switch off, the battery settings also apply on AC power, including the FPS target and power range in automatic mode.
- **Hardware controls.** Depending on the device and driver, the panel also offers CPU governor, Energy Performance Preference (EPP), CPU Boost, SMT, and GPU frequency controls.

## Automatic TDP

New installations and legacy profiles without a saved mode default to automatic TDP. Profiles with a saved manual selection continue to use manual TDP.

Automatic mode starts at **25 W** and targets **60 FPS** on battery and **120 FPS** with separate AC settings by default. You can set a target from **30 to 120 FPS**. The target guides power adjustments. You control frame caps through Steam or the game.

The plugin reads frame times for the running Steam game directly through Gamescope’s `gamescope_control` interface, version 6 or later. It keeps frame data in memory only, summarizing it and clearing the queue once per second. The scheduler normally uses the median FPS of three valid samples. It decides early when two consecutive samples are both at least 25% below target or both at least 25% above target. An isolated spike, stutter, or interrupted sample sequence cannot trigger this fast path. Sampling continues with the performance overlay off.

The adjustment size depends on the relative error, `|measured FPS - target FPS| / target FPS`. All adjustments respect the active profile and hardware power limits:

| FPS error | Adjustment size | Decision window |
| --- | --- | --- |
| Below 10% | 1 W | 3 valid samples |
| 10% to below 25% | 2 W | 3 valid samples |
| 25% to below 40% | 3 W | 2 consecutive large errors in the same direction suffice |
| 40% or above | 5 W | 2 consecutive large errors in the same direction suffice |

- **When FPS is comfortably above target**, the plugin tries lowering TDP by the step above. If FPS drops below 97% of the fixed reference rate, it restores the previous setting, waits 20 seconds, and retries with at most half the failed step, with a minimum of 1 W. A scene FPS change greater than 10% allows full steps again. Near target, adjustments remain at 1 W.
- **When FPS falls short**, the plugin raises TDP by the step above. Each trial allows up to `max(3 W, initial step)`, so a 5 W increase must be verified in the next window before increasing power further. If the gain is under 3% and FPS is still short of the target, it reverts to the original TDP and tries saving 1 W at a time against the measured rate. This avoids continuing to raise power for capped games or other bottlenecks. Repeated probes wait progressively longer, from 45 seconds up to 300 seconds.
- **When FPS drops sharply**, for example after a loading screen, two consecutive samples below half the target restore the profile’s starting TDP if the current limit is lower. If extra power has already failed to improve a stable frame rate, both samples must also fall below 90% of that rate. For five seconds after the restore succeeds, the plugin can raise TDP but pauses attempts to save power.
- **After five seconds without valid frame data**, the plugin returns to the profile’s starting TDP. The automatic TDP status panel shows the current TDP and Gamescope FPS.

Manual TDP polling periodically reapplies a fixed limit on devices that override it. Automatic mode samples FPS once per second regardless of the manual polling interval.

## Steam menu power management

With TDP control enabled, the plugin switches to a dedicated policy when you exit a game and return to the Steam menu. On both battery and AC power, it targets **60 FPS** and starts at **10 W**. It adjusts TDP within **5–20 W**, subject to device limits. When the menu runs comfortably above target, the plugin tries lowering TDP. Frame rates can still exceed 60 FPS at the minimum TDP.

Sparse frames from a static menu skip the rapid recovery boost. Launching a game restores its automatic or manual profile. That profile stays active when you open the Quick Access menu in a game.

## Installation and updates

1. Install Decky Loader on your handheld. Disable TDP control in other power management tools to prevent conflicting writes. [Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader)
2. Download `UmeYc-TDP.zip` from this project’s releases. In Decky’s developer settings, choose the option to install a plugin from a ZIP file. To update, repeat this step with the new package. [UmeYc-TDP Releases](https://github.com/xiaochaom/UmeYc-TDP/releases)
3. Open Steam’s Quick Access menu and select **UmeYc-TDP** in the Decky panel.

For a manual installation, extract the `UmeYc-TDP` directory into `~/homebrew/plugins/`. Check that `~/homebrew/plugins/UmeYc-TDP/plugin.json` exists, then run `sudo systemctl restart plugin_loader.service`.

The repository’s `install.sh` currently targets upstream SimpleDeckyTDP. Use the ZIP package above or build this fork from source.

### Migrating from SimpleDeckyTDP

1. Disable SimpleDeckyTDP. Back up `~/homebrew/settings/SimpleDeckyTDP/settings.json` and any existing UmeYc-TDP settings.
2. To reuse your old profiles, run `sudo systemctl stop plugin_loader.service`. Copy the old file to `~/homebrew/settings/UmeYc-TDP/settings.json`, then run `sudo systemctl start plugin_loader.service`. Copying the file replaces any profiles already in the destination file.
3. Open the plugin and review your global and per-game profiles. The plugin imports TDP values from enabled legacy `-ac-power` profiles into the corresponding manual AC settings and reduces manual battery settings above 50 W to 50 W.

## Compatibility and troubleshooting

The plugin primarily supports AMD APU handhelds. Intel support is experimental. Some devices use vendor-specific kernel interfaces, while others use RyzenAdj to apply AMD power limits. Available controls depend on the model, kernel, and driver. [Device support notes](./py_modules/devices/README.md)

- **Automatic mode keeps waiting for frames.** Check that the game is running in Steam Gaming Mode and that Gamescope supports the interface described above. Manual mode works without that interface.
- **The TDP range stays the same on AC power.** Check the active game profile and the separate plugged-in TDP switch for the selected mode.
- **Another setting overrides TDP.** Check other power management tools and system performance settings. To inspect recent Decky logs, run `journalctl -u plugin_loader.service -b -n 100 --no-pager`.

## Building from source

On Linux, install Node.js, pnpm 10, `jq`, Python 3, and the Decky CLI. Run these commands from the repository root. The release workflow documents the complete packaging process. [Release workflow](./.github/workflows/release.yml)

```bash
./scripts/build_i18n_json.sh
pnpm install
pnpm run build
python3 -B -m unittest discover -s tests
decky plugin build "$PWD"
```

The frontend build writes to `dist/`. The full plugin package is `out/UmeYc-TDP.zip`.

## Credits and license

PowerDeck informed the power source detection logic. YeManCC inspired the automatic TDP design. [PowerDeck](https://github.com/fewtarius/PowerDeck) · [YeManCC](https://github.com/DaVeZhouMK/YeManCC)

Thanks to the upstream contributors, the SteamFork community for testing Intel support, and the projects behind the hardware controls and device support. [PowerControl](https://github.com/mengmeet/PowerControl) · [hhd-adjustor](https://github.com/hhd-dev/adjustor) · [hhd-hwinfo](https://github.com/hhd-dev/hwinfo) · [RyzenAdj](https://github.com/FlyGoat/RyzenAdj)

This project uses the BSD 3-Clause license and retains the original copyright notices from Aarron Lee and Steam Deck Homebrew. [Full license](./LICENSE)
