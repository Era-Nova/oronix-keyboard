<p align="center"><img src="assets/icon.svg" width="88" height="88" alt="Oronix KeyBridge"></p>

<div align="center">

# Oronix KeyBridge

面向 [Oronix](https://github.com/Era-Nova/oronix)（`today.honkai.oronix`）的独立零网络、零权限实体键盘快捷键伴生 APK，帮助免 Root Android 平板抢回被系统劫持的桌面级快捷键。

[English](README.md) | 简体中文 | [Releases](https://github.com/Era-Nova/oronix-keyboard/releases) | [文档](#文档导航) | [Oronix 主程序](https://github.com/Era-Nova/oronix)

`Android 10+ (API 29–35)` · `约 42 KB R8 APK` · `零权限 / 零原生 .so` · `IPC 协议 v1` · `GPL-3.0 / 商业授权`

</div>

---

## 为什么要拆分为独立伴生 APK？

在免 Root 的 Android 平板（HyperOS、ColorOS、MagicOS、OneUI 等）上，厂商 ROM 会在 `PhoneWindowManager` 层截胡 **`Super/Win`**、**`Super+*`**、**`Alt+Tab`**、**`Alt+F4`** 以及部分机型上的裸 **`Esc`** 与 **`Ctrl+Space`**——即便应用实现了 `onKeyPreIme()`，普通 App 也永远收不到这些按键。

免 Root 环境下，只有声明 `FLAG_REQUEST_FILTER_KEY_EVENTS` 的无障碍服务（`AccessibilityService`）能排在 `PhoneWindowManager` 之前。Oronix **坚决不在主包（`today.honkai.oronix`）中声明 `BIND_ACCESSIBILITY_SERVICE`**，而是将其拆出为本独立伴生包（`today.honkai.oronix.keybridge`），原因有二：

1. **普通用户零负担**：不外接实体键盘的绝大多数用户无需面对 Android 13–15 侧载「受限设置」阻拦，也不会让主包背上手机管家的高危权限组合提示。
2. **Linux 内核 UID 物理隔离**：Oronix 主进程与 `--no-sandbox` Linux 浏览器 / Electron 共享同一 UID；将按键过滤隔离在独立的零权限伴生包内，可借由内核 UID 边界彻底隔开全局按键事件。

自 **`v1.0.0`（`versionCode 27`）** 起，Oronix KeyBridge 迁至本独立仓库维护并基于冻结的 **Binder IPC v1** 协议（`PROTOCOL_VERSION = 1`）独立发版。因 `versionCode 27` 严格大于原单体仓库最终版（`Oronix v0.5.9`，`versionCode 26`），在相同正式签名下可直接覆盖无缝升级。

---

## 安全与隔离保障

| 保障项 | 实现机制 |
| :--- | :--- |
| **零 Android 权限** | 不声明任何 `<uses-permission>`（无 `INTERNET`、无存储、无悬浮窗、无麦克风），物理上无法联网或读取外部数据；由静态门禁（`tools/check-arch.sh`）与产物门禁（`tools/verify-apk.py`）双重强制校验。 |
| **无法读取屏幕内容** | 在 `key_bridge_accessibility.xml` 中永久声明 `android:canRetrieveWindowContent="false"`，无法读取屏幕文字、密码、通知或视图树。 |
| **双向单签名证书鉴权** | 每次 Binder 事务在**读取任何 Parcel 字节之前**校验 `Binder.getCallingUid()`、独占单包 UID（`today.honkai.oronix` ↔ `today.honkai.oronix.keybridge`）、拒绝多签名 APK，并以常量时间校验 SHA-256 证书指纹一致。 |
| **伴侣侧独立安全上限** | KeyBridge 在本地私有配置中持久化 **最大允许拦截范围**（默认：**仅系统快捷键**）；即便主进程被攻破，也无法通过 IPC 越权提升拦截范围，必须由用户在插件内显式授权。 |
| **锁屏硬门禁与双前台校验** | 当 `KeyguardManager.isKeyguardLocked()` 或 `!PowerManager.isInteractive()` 时无条件放行全部按键；同时要求 Oronix 宿主声明活跃且系统 `TYPE_WINDOW_STATE_CHANGED`（`windowId >= 0`）确认前台为 `today.honkai.oronix`。 |
| **27 个永久系统保留键** | `Home`、`返回`、`电源`、`休眠/唤醒`、`音量`、`静音`、`多任务`、`全部应用`、`亮度`、`相机`、`媒体控制`、`通话`、`语音助手` 在任何模式下永不拦截。 |
| **分屏自动降级** | 「全部实体按键」在多窗口 / 分屏或 Oronix 开始菜单打开时自动降级为「系统快捷键」。 |
| **防卡键与 `ModWatermark`** | 零分配 32 槽位 `(deviceId, keyCode)` 状态机在失焦 / 锁屏 / 上限下调 / `onUnbind` / `binderDied` 时自动合成释放并吸收后续孤立实体 `UP`；单调 `seq` 与基于 `eventTime` 的 `ModWatermark` 消除跨通道修饰键卡死。 |
| **极简可审计纯 Java** | 正式包约 `42 KB`（R8 裁剪，免 Gradle、免 NDK），**0** 个原生 `.so` 库、**0** 个 AndroidX 依赖，并加固 Manifest（`allowBackup="false"`、`fullBackupContent="false"`、`extractNativeLibs="false"`、`usesCleartextTraffic="false"`）。 |

[查看完整安全架构与冻结 IPC v1 协议规范 →](docs/zh-CN/security-and-protocol.md)

---

## 按键接管范围

| 范围档位 | 接管的实体按键 *（仅 Oronix 处于前台且未锁屏时生效）* |
| :--- | :--- |
| **关闭（`off`）** | 不通过 KeyBridge 接管任何按键。 |
| **系统快捷键（`shortcuts`）** *（默认）* | `Super/Win`（`Meta_L`/`Meta_R`）及全部 `Meta+*`、`Alt+Tab`（含 `Shift`/`Ctrl` 变体）、`Alt+F4`、`Alt+Space`、`Alt+Esc`、``Alt+` ``、`Ctrl+Esc`、`Ctrl+Alt+Del`，以及经合法性校验的 Oronix 自定义宿主快捷键；普通打字与安卓输入法完全不受影响。 |
| **扩展桌面按键（`extended`）** | 包含「系统快捷键」全部内容，额外增加裸 `Esc`、`Ctrl+Space`、`F1–F12`、`CapsLock`、`Menu`、`PrintScreen`（`SysRq`）、`Pause`（`Break`）、`ScrollLock`、`Search` 与全部 `Alt+*` / `Ctrl+Alt+*` 组合（正常打字仍走安卓输入法）。需先在 KeyBridge 插件内提高允许上限。 |
| **全部实体按键（`all`）** *（仅全屏）* | Oronix 全屏时接管全部非系统实体键直通 Linux（绕过安卓输入法；分屏/小窗与开始菜单打开时自动降级为「系统快捷键」）。需在 **KeyBridge 与 Oronix 两侧**同时显式开启。 |

---

## 快速上手与开启步骤

系统要求：**Android 10+**（`API 29+`），并安装使用**同一签名证书**构建的 **[Oronix](https://github.com/Era-Nova/oronix)**（`today.honkai.oronix`）。

1. **安装同签名 APK**：
   - 从 [GitHub Releases](https://github.com/Era-Nova/oronix-keyboard/releases) 下载安装 `oronix-keybridge-v*.apk`（滚动预发布为 `oronix-keybridge-prerelease.apk`），或使用同一密钥从源码自行构建（见 [从源码构建](docs/zh-CN/building.md)）。
   - 官方发行版与 `Era-Nova/oronix` 共享同一正式签名证书，可直接覆盖升级原单体仓库 `Oronix <= v0.5.9` 随附的 KeyBridge（`versionCode 26` → `27+`）；签名不一致会在运行时被自动拒绝。
   - *（应用内组件中心）*待 `updates-v1.json` 发布且 Oronix 主程序 `UpdateManifestLogic` 的官方 URL 白名单放行 `https://github.com/Era-Nova/` 后，亦可在 **Oronix → 设置 → 扩展与组件** 中一键下载并完成同签名校验安装。
2. **解锁 Android 13–15「受限设置」** *（侧载安装必需）*：
   - 打开系统 **设置 → 应用 → Oronix KeyBridge** → 点击右上角 **⋮** → 选择 **允许受限制的设置** *（也可在 Oronix KeyBridge 内直接点击 **应用信息（允许受限设置）** 跳转）*。
3. **开启无障碍服务**：
   - 打开 **Oronix KeyBridge**（或 **Oronix → 设置 → 实体键盘与快捷键**）→ 点击 **打开无障碍设置** → 启用 **Oronix KeyBridge**。
   - 返回 Oronix，状态卡片更新为 **已生效**（默认「系统快捷键」）。
4. *（可选）***提高最大允许范围**：
   - 打开 **Oronix KeyBridge**，将 **允许的最大拦截范围** 调整为「扩展桌面按键」或「全部实体按键」，再回 **Oronix → 设置 → 实体键盘与快捷键** 选择对应档位。
5. *（HyperOS / ColorOS / MagicOS 建议）*在 **Oronix KeyBridge → 应用信息** 中将省电策略设为 **无限制**，防止系统后台查杀导致无障碍服务中断。

> [!NOTE]
> **已知硬件与平台边界**
> - **极早期硬件/系统硬拦截键**：硬件电源键、键盘 `Fn` 固件层或部分 ROM 在 `interceptKeyBeforeQueueing` 阶段写死的 `Win+L` 锁屏早于无障碍过滤器，免 Root 无法接管。
> - **固件发送 `KEYCODE_BACK` 的键盘**：少数平板磁吸/蓝牙键盘的 `Esc` 键在固件层上报 `KEYCODE_BACK`。因 `Back` 属于永久放行系统键，请切换键盘系统模式（如 Windows/Linux 模式）或在 **Oronix → 设置 → 窗口返回行为** 中设为 **发送 `Esc`**。
> - **银行 / 反作弊应用检测**：部分金融或游戏反作弊应用会检测系统是否启用了任意第三方无障碍服务（不区分 `canRetrieveWindowContent="false"`）。由于 KeyBridge 为独立伴生包，你可随时单独关闭或卸载而不影响 Oronix 主程序。
> - **分屏安全说明**：因 `canRetrieveWindowContent="false"` 无法查询 WindowManager 窗口边界，Android 在分屏模式下仍会上报 `isFullScreen=true`；因此「全部实体按键」需在伴侣端主动授权，并在 Oronix 上报多窗口模式时自动降级。

---

## 文档导航

| 文档 | 内容摘要 |
| :--- | :--- |
| [安全架构与 IPC v1 协议规范](docs/zh-CN/security-and-protocol.md) | UID 隔离、双向单签名校验、`WindowGate`、27 个保留键、`InterceptorState` / `ModWatermark`、冻结 Binder IPC v1 线缆协议 |
| [从源码构建与测试](docs/zh-CN/building.md) | 免 Gradle / 免 NDK 构建、签名密钥链、5 项静态与 7 项产物门禁、契约同步检查、CI/发版与 `updates-v1.json` 清单 |
| [贡献者与 AI Agent 指南](AGENTS.md) | 不可突破架构红线、仓库目录、厂商共享契约同步流程及 `wmdroid` 迁移清单 |
| [贡献指南](CONTRIBUTING.md) | `GPL-3.0-only` 与商业双授权贡献条款及 PR 自检 |
| [更新日志](CHANGELOG.md) | 独立仓库版本历史与变更记录 |

**配套生态仓库**：[`Era-Nova/oronix`](https://github.com/Era-Nova/oronix)（Oronix 主程序） · [`Era-Nova/oronix-packages`](https://github.com/Era-Nova/oronix-packages)（Nix 底座、驱动与 `updates-v1.json`） · [`Era-Nova/aquicast`](https://github.com/Era-Nova/aquicast)（Aquicast 网页端）

---

## 从源码构建

仅需 **JDK 11+**（推荐 JDK 21）与 **Android SDK**（`build-tools` + `android.jar`）——**免 Gradle、免 Android NDK**。

```bash
./tools/check-arch.sh          # 执行 5 项静态架构与 Manifest 卫生门禁
make test                      # 运行独立纯 JVM 单元测试 KeyBridgeLogicTest
make apk                       # 编译、R8 裁剪、签名并执行 7 项产物门禁 -> build/oronix-keybridge.apk
make apk BUILD_TYPE=debug      # 构建未裁剪调试版 APK（d8 --debug）
make check-sync                # 可选：比对 4 个共享契约文件与 ../wmdroid 是否字节一致
```

[完整构建、签名与门禁指南 →](docs/zh-CN/building.md)

---

## 许可证

Oronix KeyBridge 采用 **GNU GPLv3（`GPL-3.0-only`）与商业双授权（Dual Licensing）**：

- **开源协议（`GPL-3.0-only`）**：你可以遵循 [GNU General Public License v3.0](LICENSE)（`GPL-3.0-only`）自由使用、修改和分发本项目；任何包含或基于 Oronix KeyBridge 的衍生作品在分发时均须同样以 `GPL-3.0-only` 协议公开完整对应源码。
- **商业授权**：如果你希望在闭源/专有软件、商业应用、或 OEM 设备固件/预装方案中集成或分发 Oronix KeyBridge，且不希望承担 `GPL-3.0-only` 的开源义务，必须先获取商业授权。商务合作与商业授权请联系作者：[GitHub (@qrzbing)](https://github.com/qrzbing) 或通过 [Era-Nova/oronix](https://github.com/Era-Nova/oronix) 联系。
- **商标保留**：**Oronix** 及 **Oronix KeyBridge** 名称、图标与品牌标识不包含在 GPL-3.0 代码授权范围内；未经授权的修改版或第三方重打包发行版不得使用 Oronix 名称或图标冒充官方版本。

欢迎社区贡献，提交 Pull Request 前请先阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。
