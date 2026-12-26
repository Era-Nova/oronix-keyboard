[← README](../../README_zh.md) | [English](../security-and-protocol.md) | 简体中文

# 安全架构与冻结 IPC v1 协议规范

Oronix KeyBridge（`today.honkai.oronix.keybridge`）围绕**纵深防御**、**Linux 内核 UID 物理隔离**以及与 [Oronix](https://github.com/qrzbing/oronix)（`today.honkai.oronix`）共享的**冻结零 Parcelable Binder IPC v1 线缆协议**构建。

---

## 1. 进程隔离与 Manifest 加固

```mermaid
flowchart LR
    subgraph Host["today.honkai.oronix (Linux UID A)"]
        UI["Wayland / Desktop / Touchpad / KeyRecorder"]
        Client["KeyBridgeClient + ModWatermark"]
        UI --> Client
    end

    subgraph Companion["today.honkai.oronix.keybridge (Linux UID B · 零权限)"]
        IPC["KeyBridgeIpcService (ServiceStub)"]
        Hub["KeyBridgeHub (叶互斥锁 + WindowGate + InterceptorState)"]
        A11y["KeyBridgeAccessibilityService (canRetrieveWindowContent=false)"]
        Setup["KeyBridgeSetupActivity (本地范围上限)"]
        IPC <--> Hub
        A11y <--> Hub
        Setup --> Hub
    end

    Client -- "IKeyBridgeService (双向单签名鉴权)" --> IPC
    Hub -- "IKeyBridgeCallback (60 字节 FLAG_ONEWAY)" --> Client
```

### 为什么要做 Linux 内核 UID 隔离？

Oronix 在 `today.honkai.oronix` 的 `untrusted_app` 沙盒内以 `--no-sandbox` 运行客体 Linux 浏览器与 Electron 应用。若将 `BIND_ACCESSIBILITY_SERVICE` 放入主包，全局无障碍按键过滤就会暴露给同一 Linux UID。将 KeyBridge 独立拆分至零权限的 `today.honkai.oronix.keybridge` 后，系统按键事件被严格隔离在独立的内核 UID 边界内，同时避免未外接实体键盘的日常用户背负 Android 13–15「受限设置」与安全管家高危权限组合提示。

### 静态与二进制加固不变量

由 [`tools/check-arch.sh`](../../tools/check-arch.sh) 静态校验并由 [`tools/verify-apk.py`](../../tools/verify-apk.py) 对每个产出 APK 强制把关：

- **零 Android 权限**：`AndroidManifest.xml` 声明 **0** 个 `<uses-permission>`、`<uses-permission-sdk-23>` 与 `<permission>`——无 `INTERNET`、无存储、无悬浮窗、无麦克风。
- **永久禁止读取屏幕内容**：`res/xml/key_bridge_accessibility.xml` 固定声明：
  - `android:accessibilityEventTypes="typeWindowStateChanged"`（绝不订阅文本、通知或窗口内容事件）
  - `android:accessibilityFlags="flagRequestFilterKeyEvents"`
  - `android:canRetrieveWindowContent="false"`
  - `android:canRequestFilterKeyEvents="true"`
  - `android:notificationTimeout="50"`
- **加固 `<application>` 与 Manifest 属性**：`android:allowBackup="false"`、`android:fullBackupContent="false"`、`android:extractNativeLibs="false"`、`android:usesCleartextTraffic="false"`、`<queries><package android:name="today.honkai.oronix" /></queries>`，以及 `<meta-data android:name="today.honkai.oronix.keybridge.PROTOCOL_VERSION" android:value="1" />`。
- **零原生代码与零 AndroidX**：**0** 个 `lib/` 或 `*.so` 条目、**0** 个 `Landroidx/` 引用、**0** 个 `AlertDialog`/`Spinner` 引用、**0** 个悬空 `KeybindingLogic` 引用，正式包体积 `<= 102,400 B`（开启 R8 后约 `42 KB`）。
- **宿主侧零唤醒原则**：`KeyBridgeClient.shouldBindToCompanion()` 仅在伴生包已安装、签名匹配、已在 `Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES` 中启用且 Oronix 侧范围不为 `off` 时才调用 `bindService()`；无活跃窗口与状态监听者时 5 秒后自动解绑（`IDLE_UNBIND_DELAY_MS = 5_000L`）。

---

## 2. 双向单签名与独占 UID 鉴权

双向 Binder 入口（`KeyBridgeProtocol.ServiceStub.onTransact()` 与 `KeyBridgeProtocol.CallbackStub.onTransact()`）均在**读取任何 Parcel 字节之前**调用 `isCallerAuthorized(Binder.getCallingUid())`，未授权调用立刻抛出 `SecurityException`。

底层校验统一由共享的 `CompanionPackageVerifier`（由 `KeyBridgeVerifier` 委托）实现：

1. **调用身份清理**：所有 `PackageManager` 查询均包裹在 `Binder.clearCallingIdentity()` / `Binder.restoreCallingIdentity()` 内。
2. **多用户 / 工作资料安全的应用 UID 判定**：要求 `callingUid >= FIRST_APPLICATION_UID && (callingUid % 100_000) >= FIRST_APPLICATION_UID` 且 `callingUid != Process.myUid()`，防止次用户的系统 UID（如 `1001000`）绕过朴素的 `uid >= 10000` 判断。
3. **独占单包 UID 校验**：调用 `PackageManager.getPackagesForUid(callingUid)`，强制要求 `pkgs.length == 1` 且包名精确匹配对端（伴侣端要求 `today.honkai.oronix`，主包端要求 `today.honkai.oronix.keybridge`），彻底拒绝 `sharedUserId` 混宿攻击。
4. **双重密码学签名校验**：
   - 验证 `PackageManager.checkSignatures(selfPkg, expectedPkg) == SIGNATURE_MATCH`；
   - 读取 `SigningInfo`（`GET_SIGNING_CERTIFICATES`），明确拒绝多签名 APK（`signingInfo.hasMultipleSigners()` 或 `signers.length != 1`）；
   - 计算双方唯一签名证书的 SHA-256 摘要，并以常量时间 `MessageDigest.isEqual()` 比对一致。
5. **UID 钉扎**：`KeyBridgeClient` 在 `bindService()` 前记录 `boundCompanionUid`，在 `onServiceConnected()` 中二次复验并将回调鉴权钉死到该 UID；`KeyBridgeIpcService` 仅对当前存活会话的 `activeSessionUid`（且 `activeCallbackBinder.isBinderAlive()`）放行快路径。

---

## 3. 运行时纵深防御门禁

### 伴侣侧独立安全上限

`KeyBridgeHub` 在伴侣包私有 `SharedPreferences`（`keybridge_prefs`）中持久化 `max_allowed_scope`（默认 `SCOPE_SHORTCUTS = 1`，钳位至 `[SCOPE_SHORTCUTS, SCOPE_ALL]`）。只有用户在 `KeyBridgeSetupActivity` 界面手动点选才能调整该上限；下调上限时会立刻冲刷全部未释放按键的合成抬起事件，并通过 `TX_CB_STATE_CHANGED` 通知宿主。

即便 `today.honkai.oronix` 主进程遭攻破，也无法通过 IPC 越权提升超过 `maxAllowedScope`。

### 硬件锁屏与息屏硬门禁

`KeyBridgeAccessibilityService.onKeyEvent()` 对每一次实体按键实时检测：

```java
boolean lockedOrNotInteractive =
    (keyguardManager != null && keyguardManager.isKeyguardLocked())
    || (powerManager != null && !powerManager.isInteractive());
```

只要处于锁屏或息屏状态，KeyBridge 会冲刷所有已追踪按键的合成释放并无条件返回 `false`（直接放行给系统），绝不触碰锁屏 PIN 或密码输入。

### 双前台确认门禁（`WindowGate`）

拦截门控开启必须**同时满足**：
1. 活跃宿主会话上报了 `HOST_FLAG_ACTIVE` 且 `hostRole != HOST_ROLE_NONE`；
2. 系统派发的 `AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED` 确认前台窗口属于 `today.honkai.oronix`（`KeyBridgeLogic.WindowGate`）。

`WindowGate` 维护三种状态（`UNKNOWN`、`CONFIRMED_ORONIX`、`CONFIRMED_OTHER`）：

| 收到的 `TYPE_WINDOW_STATE_CHANGED` 事件 | 状态迁移 | 门控动作 |
| :--- | :--- | :--- |
| `pkg == "today.honkai.oronix"` 且 `windowId >= 0` | `→ CONFIRMED_ORONIX`，记录 `isFullScreen` | 允许开门 |
| `pkg == "today.honkai.oronix"` 且 `windowId < 0` | 忽略（拒绝 `UNDEFINED_WINDOW_ID`） | 拦截未挂载/伪造的后台事件 |
| `pkg == defaultImePkg`（经 `DEFAULT_INPUT_METHOD` `ContentObserver` 动态追踪）且 `!isFullScreen` | 保持当前态（绝不提升为 Oronix） | 软键盘/候选条弹出时不误关门 |
| `pkg ∈ {"com.android.systemui", "android"}` 且 `!isFullScreen` 且 `className` 含 `"volume"` | 保持当前态（绝不提升） | 音量条浮层弹出时不抖动 |
| 其他任意应用、SystemUI 通知栏/多任务/锁屏、全屏输入法或空包名 | `→ CONFIRMED_OTHER`，`confirmedFullScreen = false` | 立刻关门并冲刷合成释放 |

### 27 个永久系统保留键

`KeyBridgeLogic.isPermanentSystemKey(keyCode)` 在**全部**拦截范围、自定义规则与快捷键录制器中永久放行以下 27 个 Android 系统键：

| 类别 | Android `KeyEvent` 键码（数值） |
| :--- | :--- |
| **导航与电源** | `HOME` (3)、`BACK` (4)、`POWER` (26)、`APP_SWITCH` (187)、`SLEEP` (223)、`WAKEUP` (224)、`ALL_APPS` (284) |
| **音量与亮度** | `VOLUME_UP` (24)、`VOLUME_DOWN` (25)、`MUTE` (91)、`VOLUME_MUTE` (164)、`BRIGHTNESS_DOWN` (220)、`BRIGHTNESS_UP` (221) |
| **通话、相机与助手** | `CALL` (5)、`ENDCALL` (6)、`CAMERA` (27)、`HEADSETHOOK` (79)、`ASSIST` (219)、`VOICE_ASSIST` (231) |
| **媒体控制** | `MEDIA_PLAY_PAUSE` (85)、`MEDIA_STOP` (86)、`MEDIA_NEXT` (87)、`MEDIA_PREVIOUS` (88)、`MEDIA_REWIND` (89)、`MEDIA_FAST_FORWARD` (90)、`MEDIA_PLAY` (126)、`MEDIA_PAUSE` (127) |

### 输入源与设备排除规则

`KeyBridgeLogic.isExcludedSourceOrDevice()` 自动放行以下非实体键盘来源：
- `keyCode <= 0`
- 虚拟键盘（`deviceId == -1`）
- 非零 `source` 但不含 `SOURCE_KEYBOARD (0x00000101)` 的事件
- 手柄、摇杆、鼠标、相对鼠标与手写笔源（`SOURCE_GAMEPAD`、`SOURCE_JOYSTICK`、`SOURCE_MOUSE`、`SOURCE_MOUSE_RELATIVE`、`SOURCE_STYLUS`、`SOURCE_BLUETOOTH_STYLUS`）
- 手写笔侧键/尾键（`KEYCODE_STYLUS_BUTTON_TAIL = 311`、`KEYCODE_OPLUS_PENCIL_BTN1 = 756`）

### 实际生效范围裁剪与分屏安全披露

`KeyBridgeLogic.resolveEffectiveScope(requestedScope, maxAllowedScope, hostRole, hostFlags, a11yConfirmedFullScreen)` 强制规则如下：

1. 若 `requestedScope <= SCOPE_OFF`、`maxAllowedScope <= SCOPE_OFF`、`hostRole == HOST_ROLE_NONE` 或未置位 `HOST_FLAG_ACTIVE` → `SCOPE_OFF`。
2. 若 `hostRole == HOST_ROLE_RECORDER`（快捷键录制框 `KeyRecorderDialog`）→ `min(SCOPE_EXTENDED, maxAllowedScope)`。
3. 令 `clamped = min(requestedScope, maxAllowedScope)`。若置位 `HOST_FLAG_START_MENU_OPEN` → `min(clamped, SCOPE_SHORTCUTS)`，保障开始菜单搜索框经 `InputChannel` 正常打字及响应 `Esc`/`Enter`/`Backspace`。
4. 若 `clamped == SCOPE_ALL`：仅当 `a11yConfirmedFullScreen && (hostFlags & HOST_FLAG_MULTI_WINDOW) == 0` 时生效，否则自动降级为 `SCOPE_SHORTCUTS`。

> [!NOTE]
> **分屏安全说明**：因永久声明 `android:canRetrieveWindowContent="false"` 无法查询 WindowManager 窗口坐标，Android 在分屏模式下仍会上报 `AccessibilityEvent.isFullScreen() == true`。因此「全部实体按键（`SCOPE_ALL`）」必须在伴侣端由用户显式授权，并结合 Oronix 上报的 `HOST_FLAG_MULTI_WINDOW` 在分屏/小窗下自动降级为「系统快捷键」。

### 防卡键状态机（`InterceptorState`）与跨通道 `ModWatermark`

- **零分配 32 槽位追踪表（`InterceptorState`）**：以原始数组追踪最多 `MAX_TRACKED_KEYS = 32` 个已拦截的 `(deviceId, keyCode)` 按压态，热路径零堆分配，返回三种裁决：
  - `RESULT_PASS_THROUGH (0)`：放行给系统。
  - `RESULT_CONSUME_ONLY (1)`：仅消费不转发（用于吸收已发过合成释放的残留实体 `ACTION_UP`）。
  - `RESULT_CONSUME_AND_FORWARD (2)`：消费并通过 Binder 转发给 Oronix。
- **关键防卡键机制**：
  - 绝不在半途接管未拦截初始 `ACTION_DOWN` 的连发键（`repeatCount > 0`）。
  - 丢 `UP` 自愈：若已追踪按键再次收到初始 `ACTION_DOWN`，先下发合成释放（`BRIDGE_FLAG_SYNTHETIC_RELEASE`、`KeyEvent.FLAG_CANCELED`、`metaState = 0`）再评估新按压。
  - 关门冲刷（`drainUnreleasedForGateClose()`）：失焦、锁屏、下调上限、`onInterrupt`、`onUnbind`、`unregisterSession` 或 `binderDied` 时将所有未释放槽位标记为已释放并冲刷合成抬起，同时保留槽位以吸收后续实体 `ACTION_UP`。
  - **严格叶互斥锁**：`KeyBridgeHub.lock` 绝不跨越任何 Binder 调用（`linkToDeath`、`unlinkToDeath`、`FLAG_ONEWAY` 发送），杜绝跨进程死锁。
- **宿主侧单调 `seq` 与跨通道 `ModWatermark`**：
  - `KeyBridgeClient` 校验每个会话内 `seq` 严格单调递增，并丢弃时间戳早于 `activeHostAttachedAtMs` 的非合成 `ACTION_DOWN`。
  - `KeyBridgeLogic.ModWatermark` 跨 Android `InputChannel` 与 KeyBridge Binder 双通道追踪 `(lastModEventTimeMs, lastRawSideMods, lastRawLockMods)`：
    - 合成释放仅清除自身修饰键位，绝不抹除仍在按住的 `InputChannel` 修饰键或锁定 LED；
    - 乱序迟到的旧 `ACTION_UP`（`eventTimeMs < lastModEventTimeMs`）不会复活已被较新事件松开的修饰键（彻底解决 `Alt+Tab` 几乎同时松手导致 `Alt` 卡死）；
    - 乱序迟到的旧 `ACTION_DOWN` 按其历史修饰态求值，并置位 `needsPostModSync = true` 令宿主在转发后立刻同步回最新修饰态。

---

## 4. 冻结 Binder IPC v1 线缆协议规范

> [!IMPORTANT]
> **IPC v1 协议已冻结。** `today.honkai.oronix` 与独立仓库 `today.honkai.oronix.keybridge` 各自独立发版。严禁在不递增 `PROTOCOL_VERSION` 且未双端协调的情况下修改接口描述符、事务号、字段顺序、位掩码或 `PROTOCOL_VERSION = 1` 语义。

### 接口描述符与协议元数据

| 常量 | 取值 |
| :--- | :--- |
| `PROTOCOL_VERSION` | `1`（同步声明于 Manifest `<meta-data android:name="today.honkai.oronix.keybridge.PROTOCOL_VERSION" android:value="1" />`） |
| `SERVICE_DESCRIPTOR` | `"today.honkai.oronix.input.IKeyBridgeService"` |
| `CALLBACK_DESCRIPTOR` | `"today.honkai.oronix.input.IKeyBridgeCallback"` |
| `COMPANION_PACKAGE` | `"today.honkai.oronix.keybridge"` |
| `MAIN_PACKAGE` | `"today.honkai.oronix"` |
| `COMPANION_IPC_SERVICE_CLASS` | `"today.honkai.oronix.keybridge.KeyBridgeIpcService"` |
| `COMPANION_A11Y_SERVICE_CLASS` | `"today.honkai.oronix.keybridge.KeyBridgeAccessibilityService"` |

### 事务码一览

#### `IKeyBridgeService`（宿主 → 伴侣）

| 事务名 | 事务码 | 调用方式 | 请求 Parcel *（接口 Token 之后）* | 响应 Parcel |
| :--- | :--- | :--- | :--- | :--- |
| `TX_GET_STATUS` | `FIRST_CALL_TRANSACTION + 0` (`1`) | 同步 | *（无）* | `noException`、`int32 protocolVersion`、`int32 statusFlags` |
| `TX_REGISTER_SESSION` | `FIRST_CALL_TRANSACTION + 1` (`2`) | 同步 | `int32 clientProtocolVersion`、`IBinder callbackBinder`、`int32 requestedScope`、`int32 hostRole`、`int32 hostFlags`、`int32 ruleCount (0..8)`、`int32[ruleCount] packedCustomRules` | `noException`、`int32 protocolVersion`、`int32 sessionToken`（`0` 表示拒绝）、`int32 statusFlags` |
| `TX_UPDATE_HOST_STATE` | `FIRST_CALL_TRANSACTION + 2` (`3`) | `FLAG_ONEWAY` | `int32 sessionToken`、`int32 requestedScope`、`int32 hostRole`、`int32 hostFlags`、`int32 ruleCount (0..8)`、`int32[ruleCount] packedCustomRules` | *（无）* |
| `TX_UNREGISTER_SESSION` | `FIRST_CALL_TRANSACTION + 3` (`4`) | `FLAG_ONEWAY` | `int32 sessionToken` | *（无）* |

`ServiceStub` 入口校验规则：
- `hostFlags` 强制与 `HOST_FLAG_VALID_MASK (0x1F)` 按位与；
- 越界 `requestedScope` 钳位为 `SCOPE_OFF (0)`，越界 `hostRole` 钳位为 `HOST_ROLE_NONE (0)`；
- `ruleCount < 0 || ruleCount > 8`：`TX_REGISTER_SESSION` 抛 `IllegalArgumentException`，`TX_UPDATE_HOST_STATE` 静默丢弃；
- `clientProtocolVersion != 1`、`callbackBinder == null` 或 `linkToDeath` 失败时，`registerSession` 返回 `sessionToken = 0`。

#### `IKeyBridgeCallback`（伴侣 → 宿主）

| 事务名 | 事务码 | 调用方式 | 请求 Parcel *（接口 Token 之后）* |
| :--- | :--- | :--- | :--- |
| `TX_CB_KEY_EVENT` | `FIRST_CALL_TRANSACTION + 0` (`1`) | `FLAG_ONEWAY` | 固定 **60 字节** 原始类型负载（11 × `int32` + 2 × `int64`，零 `Parcelable`） |
| `TX_CB_STATE_CHANGED` | `FIRST_CALL_TRANSACTION + 1` (`2`) | `FLAG_ONEWAY` | `int32 sessionToken`、`int32 statusFlags` |

### 固定 60 字节 `TX_CB_KEY_EVENT` 负载布局

| 字节偏移 | 长度 | 类型 | 字段 | `CallbackStub` 边界校验 |
| ---: | ---: | :--- | :--- | :--- |
| `0..3` | 4 B | `int32` | `sessionToken` | 必须 `> 0`（且匹配当前会话） |
| `4..7` | 4 B | `int32` | `seq` | 必须 `> 0`（会话内单调递增） |
| `8..11` | 4 B | `int32` | `action` | 必须为 `ACTION_DOWN (0)` 或 `ACTION_UP (1)` |
| `12..15` | 4 B | `int32` | `keyCode` | 必须在 `1..1024`（`MAX_KEYCODE`） |
| `16..19` | 4 B | `int32` | `scanCode` | 必须在 `0..65535`（`MAX_SCANCODE`） |
| `20..23` | 4 B | `int32` | `metaState` | AOSP `KeyEvent` 修饰键位图（合成释放为 `0`） |
| `24..27` | 4 B | `int32` | `repeatCount` | 必须 `>= 0` |
| `28..31` | 4 B | `int32` | `evFlags` | AOSP `KeyEvent` 标志（合成释放为 `FLAG_CANCELED`） |
| `32..35` | 4 B | `int32` | `deviceId` | 硬件输入设备 ID |
| `36..39` | 4 B | `int32` | `source` | `InputDevice` 输入源掩码 |
| `40..43` | 4 B | `int32` | `bridgeFlags` | 位 `0`：`BRIDGE_FLAG_SYNTHETIC_RELEASE (0x1)` |
| `44..51` | 8 B | `int64` | `downTime` | `KeyEvent.getDownTime()`（uptime 毫秒） |
| `52..59` | 8 B | `int64` | `eventTime` | `KeyEvent.getEventTime()`（uptime 毫秒） |

### 位域与枚举定义

#### 拦截范围（`requestedScope`、`maxAllowedScope`、`effectiveScope`）

| 数值 | 常量 | 字符串键 |
| ---: | :--- | :--- |
| `0` | `SCOPE_OFF` | `"off"` |
| `1` | `SCOPE_SHORTCUTS` *（默认上限与默认范围）* | `"shortcuts"` |
| `2` | `SCOPE_EXTENDED` | `"extended"` |
| `3` | `SCOPE_ALL` | `"all"` |

#### 宿主角色（`hostRole`）

| 数值 | 常量 | 含义 |
| ---: | :--- | :--- |
| `0` | `HOST_ROLE_NONE` | 无活跃宿主窗口 |
| `1` | `HOST_ROLE_WAYLAND` | Wayland / 桌面窗口宿主 |
| `2` | `HOST_ROLE_TOUCHPAD` | 外接屏触控板控制器 |
| `3` | `HOST_ROLE_RECORDER` | 快捷键录制框（`KeyRecorderDialog`） |

#### 宿主状态位（`hostFlags`，有效掩码 `0x1F`）

| 位 | 掩码 | 常量 | 含义 |
| ---: | :--- | :--- | :--- |
| `0` | `0x01` | `HOST_FLAG_ACTIVE` | 宿主 Activity 处于前台活跃聚焦态 |
| `1` | `0x02` | `HOST_FLAG_MULTI_WINDOW` | 宿主处于分屏 / 自由窗口多窗模式 |
| `2` | `0x04` | `HOST_FLAG_EXTERNAL_DISPLAY` | 正在投屏至外接显示器 |
| `3` | `0x08` | `HOST_FLAG_POINTER_LOCKED` | 宿主当前持有指针捕获 / 锁定 |
| `4` | `0x10` | `HOST_FLAG_START_MENU_OPEN` | 外接屏开始菜单搜索框已打开 |

#### 伴侣状态位（`statusFlags`）

| 位 | 掩码 | 常量 | 含义 |
| ---: | :--- | :--- | :--- |
| `0` | `0x01` | `STATUS_A11Y_CONNECTED` | `KeyBridgeAccessibilityService` 已绑定连接 |
| `1` | `0x02` | `STATUS_A11Y_CONFIRMED` | `WindowGate` 已确认 `today.honkai.oronix` 在前台 |
| `2` | `0x04` | `STATUS_A11Y_FULLSCREEN` | `WindowGate` 已确认 Oronix 为全屏态 |
| `3..4` | `0x18` | `STATUS_MAX_SCOPE_MASK`（`<< 3`） | 伴侣侧本地 `maxAllowedScope`（`1..3`） |
| `5..6` | `0x60` | `STATUS_EFF_SCOPE_MASK`（`<< 5`） | 当前实际生效的 `effectiveScope`（`0..3`） |

#### 压缩自定义规则（`int32[0..8]`）

每条自定义宿主快捷键规则经 `KeyBridgeLogic.packRule()` 压缩进单个 32 位整数：

| 位 | 掩码 | 字段 | 说明 |
| ---: | :--- | :--- | :--- |
| `0..15` | `0x0000FFFF` | `keyCode` | Android `KeyEvent` 键码（`1..1024`，禁止 27 个永久系统键） |
| `16` | `0x00010000` | `RULE_MOD_SHIFT`（`1 << 16`） | 规范化 `Shift` 修饰位 |
| `17` | `0x00020000` | `RULE_MOD_CTRL`（`2 << 16`） | 规范化 `Ctrl` 修饰位 |
| `18` | `0x00040000` | `RULE_MOD_ALT`（`4 << 16`） | 规范化 `Alt` 修饰位 |
| `19` | `0x00080000` | `RULE_MOD_META`（`8 << 16`） | 规范化 `Meta`（`Super/Win`）修饰位 |
| `20` | `0x00100000` | `RULE_SUPPORTS_SHIFT_REVERSE`（`16 << 16`） | 当规则未包含 `Shift` 时，也允许匹配 `ruleMods \| Shift` 反向操作 |

`isValidCustomRule()` 要求规则必须包含至少一个 `Ctrl` / `Alt` / `Meta` 修饰键，或者属于允许单键触发的键码（`F1–F12`、`KEYCODE_MENU`、`KEYCODE_BREAK`）。非法规则会在伴侣侧 `KeyBridgeHub.copyCustomRulesLocked()` 中静默丢弃。

---

## 5. 版本演进与 `Era-Nova` / `updates-v1.json` 兼容性说明

- **平滑承接单体仓库版本**：原 `qrzbing/oronix` 单体仓库最后一个包含 KeyBridge 的版本（`v0.5.9`）使用 `versionCode="26"`。本独立仓库首发版本为 **`versionCode="27"`、`versionName="1.0.0"`**，使用同一正式签名密钥即可直接覆盖升级，无需卸载或重新开启「受限设置」与无障碍权限。
- **Manifest 协议元数据**：`AndroidManifest.xml` 声明 `today.honkai.oronix.keybridge.PROTOCOL_VERSION = 1`，使 Oronix 组件中心除运行时 `TX_REGISTER_SESSION` 握手外，亦可在安装前/安装后静态校验协议兼容性。
- **`UpdateManifestLogic` URL 白名单迁移说明（`Era-Nova`）**：在 `qrzbing/oronix <= v0.5.9` 中，`UpdateManifestLogic.isAllowedOfficialUrl()` 与 `isAllowedReleaseUrl()` 仅放行 `https://github.com/qrzbing/` 与 `https://raw.githubusercontent.com/qrzbing/`。在将 `qrzbing/oronix-packages/catalog/updates-v1.json` 的 `"keybridge"` 条目切至 `https://github.com/Era-Nova/oronix-keyboard/releases/...` 之前，需先更新 `qrzbing/oronix` 放行 `https://github.com/Era-Nova/`（详见 [`AGENTS.md`](../../AGENTS.md) 中的迁移清单）。旧版 Oronix 用户仍可直接从 [GitHub Releases](https://github.com/Era-Nova/oronix-keyboard/releases) 手动下载同签名 APK，IPC v1 完全兼容。
