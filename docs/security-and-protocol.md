[← README](../README.md) | English | [简体中文](zh-CN/security-and-protocol.md)

# Security Architecture & Frozen IPC v1 Protocol

Oronix KeyBridge (`today.honkai.oronix.keybridge`) is designed around **defense in depth**, **strict Linux UID isolation**, and a **frozen, zero-Parcelable Binder IPC v1 wire protocol** shared with [Oronix](https://github.com/qrzbing/oronix) (`today.honkai.oronix`).

---

## 1. Process Isolation & Manifest Hardening

```mermaid
flowchart LR
    subgraph Host["today.honkai.oronix (Linux UID A)"]
        UI["Wayland / Desktop / Touchpad / KeyRecorder"]
        Client["KeyBridgeClient + ModWatermark"]
        UI --> Client
    end

    subgraph Companion["today.honkai.oronix.keybridge (Linux UID B · 0 Permissions)"]
        IPC["KeyBridgeIpcService (ServiceStub)"]
        Hub["KeyBridgeHub (Leaf Mutex + WindowGate + InterceptorState)"]
        A11y["KeyBridgeAccessibilityService (canRetrieveWindowContent=false)"]
        Setup["KeyBridgeSetupActivity (Local Scope Ceiling)"]
        IPC <--> Hub
        A11y <--> Hub
        Setup --> Hub
    end

    Client -- "IKeyBridgeService (Mutual Single-Signer Verified)" --> IPC
    Hub -- "IKeyBridgeCallback (60-byte FLAG_ONEWAY)" --> Client
```

### Why Kernel UID Isolation Matters

Oronix runs guest Linux browsers and Electron apps with `--no-sandbox` inside `today.honkai.oronix`'s `untrusted_app` sandbox. Declaring `BIND_ACCESSIBILITY_SERVICE` inside the main APK would expose system-wide key filtering to the same Linux UID. Isolating KeyBridge into `today.honkai.oronix.keybridge` separates the accessibility filter behind a dedicated kernel UID and removes Restricted Settings / accessibility-permission friction from users who do not attach a physical keyboard.

### Static & Binary Hardening Invariants

Enforced statically by [`tools/check-arch.sh`](../tools/check-arch.sh) and on every built APK by [`tools/verify-apk.py`](../tools/verify-apk.py):

- **Zero Android permissions**: `AndroidManifest.xml` declares **0** `<uses-permission>`, `<uses-permission-sdk-23>`, or `<permission>` elements — no `INTERNET`, no storage, no overlay, no microphone.
- **Cannot read screen content**: `res/xml/key_bridge_accessibility.xml` permanently sets:
  - `android:accessibilityEventTypes="typeWindowStateChanged"` (never requests text, notification, or window-content events)
  - `android:accessibilityFlags="flagRequestFilterKeyEvents"`
  - `android:canRetrieveWindowContent="false"`
  - `android:canRequestFilterKeyEvents="true"`
  - `android:notificationTimeout="50"`
- **Hardened `<application>` & Manifest flags**: `android:allowBackup="false"`, `android:fullBackupContent="false"`, `android:extractNativeLibs="false"`, `android:usesCleartextTraffic="false"`, `<queries><package android:name="today.honkai.oronix" /></queries>`, and `<meta-data android:name="today.honkai.oronix.keybridge.PROTOCOL_VERSION" android:value="1" />`.
- **Zero native code & zero AndroidX**: `0` `lib/` or `*.so` entries, `0` `Landroidx/` references, `0` `AlertDialog`/`Spinner` references, `0` dangling `KeybindingLogic` references, and release APK size `<= 102,400 B` (`~42 KB` typical with R8 shrinking).
- **Zero-wake client policy**: On the host side, `KeyBridgeClient.shouldBindToCompanion()` **never** calls `bindService()` unless the companion APK is installed, signature-verified, enabled in `Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES`, and Oronix's KeyBridge scope is not `off`. When no active host or status listener remains, the client unbinds after 5 seconds (`IDLE_UNBIND_DELAY_MS = 5_000L`).

---

## 2. Mutual Single-Signer & Exclusive-UID Verification

Every Binder entry point on **both** sides (`KeyBridgeProtocol.ServiceStub.onTransact()` and `KeyBridgeProtocol.CallbackStub.onTransact()`) calls `isCallerAuthorized(Binder.getCallingUid())` **before reading a single Parcel byte**. Unauthorized callers receive a `SecurityException` immediately.

Verification is implemented in the shared `CompanionPackageVerifier` (delegated by `KeyBridgeVerifier`):

1. **Identity isolation**: Wraps all `PackageManager` queries in `Binder.clearCallingIdentity()` / `Binder.restoreCallingIdentity()`.
2. **Multi-user / work-profile safe application UID check**: Requires `callingUid >= FIRST_APPLICATION_UID && (callingUid % 100_000) >= FIRST_APPLICATION_UID` and `callingUid != Process.myUid()`. This prevents secondary-user system UIDs (e.g., `1001000`) from bypassing naive `uid >= 10000` checks.
3. **Exclusive single-package UID ownership**: Calls `PackageManager.getPackagesForUid(callingUid)` and requires `pkgs.length == 1` matching the exact peer package (`today.honkai.oronix` on the companion side; `today.honkai.oronix.keybridge` on the host side). Shared-UID packages are rejected.
4. **Dual cryptographic check**:
   - Verifies `PackageManager.checkSignatures(selfPkg, expectedPkg) == SIGNATURE_MATCH`.
   - Extracts `SigningInfo` (`GET_SIGNING_CERTIFICATES`), explicitly rejecting multi-signer APKs (`signingInfo.hasMultipleSigners()` or `signers.length != 1`).
   - Computes SHA-256 digests of both sole signing certificates and compares them in constant time via `MessageDigest.isEqual()`.
5. **UID pinning**: `KeyBridgeClient` records `boundCompanionUid` before `bindService()`, re-verifies it on `onServiceConnected()`, and pins callback verification to that exact UID. `KeyBridgeIpcService` fast-paths only the currently bound live session UID (`activeCallbackBinder.isBinderAlive()`).

---

## 3. Defense-in-Depth Runtime Gates

### Companion-Owned Scope Ceiling

`KeyBridgeHub` persists `max_allowed_scope` in companion-private `SharedPreferences` (`keybridge_prefs`, default `SCOPE_SHORTCUTS = 1`, clamped to `[SCOPE_SHORTCUTS, SCOPE_ALL]`). Only the user tapping an option in `KeyBridgeSetupActivity` can raise or lower this ceiling. Whenever the ceiling is lowered, KeyBridge immediately drains synthetic releases for any held keys and notifies the host via `TX_CB_STATE_CHANGED`.

Even if `today.honkai.oronix` were compromised, it cannot escalate interception beyond `maxAllowedScope`.

### Hardware Lockscreen & Interactive Hard Gate

On every physical key event in `KeyBridgeAccessibilityService.onKeyEvent()`:

```java
boolean lockedOrNotInteractive =
    (keyguardManager != null && keyguardManager.isKeyguardLocked())
    || (powerManager != null && !powerManager.isInteractive());
```

When `lockedOrNotInteractive` is `true`, KeyBridge drains synthetic releases for any previously tracked keys and unconditionally returns `false` (pass-through). Lockscreen PINs, passwords, and screen-off events are never intercepted.

### Dual-Foreground `WindowGate`

Interception requires **both**:
1. A live host session reporting `HOST_FLAG_ACTIVE` and `hostRole != HOST_ROLE_NONE`, **and**
2. OS-delivered `AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED` confirming `today.honkai.oronix` in the foreground (`KeyBridgeLogic.WindowGate`).

`WindowGate` maintains three states (`UNKNOWN`, `CONFIRMED_ORONIX`, `CONFIRMED_OTHER`):

| Incoming `TYPE_WINDOW_STATE_CHANGED` Event | State Transition | Gate Action |
| :--- | :--- | :--- |
| `pkg == "today.honkai.oronix"` and `windowId >= 0` | `→ CONFIRMED_ORONIX`, records `isFullScreen` | Gate eligible to open |
| `pkg == "today.honkai.oronix"` and `windowId < 0` | Ignored (`UNDEFINED_WINDOW_ID` rejected) | Blocks synthetic/unattached events |
| `pkg == defaultImePkg` (observed via `DEFAULT_INPUT_METHOD` `ContentObserver`) and `!isFullScreen` | Preserves current state (never promotes) | Keeps gate stable while soft-keyboard/candidate bar shows |
| `pkg ∈ {"com.android.systemui", "android"}` and `!isFullScreen` and `className` contains `"volume"` | Preserves current state (never promotes) | Prevents transient volume OSD from flapping |
| Any other app, SystemUI shade/recents/lockscreen, fullscreen IME, or null/empty `pkg` | `→ CONFIRMED_OTHER`, `confirmedFullScreen = false` | Closes gate immediately & flushes synthetic releases |

### 27 Permanent System Keys

`KeyBridgeLogic.isPermanentSystemKey(keyCode)` unconditionally excludes 27 Android system keys from **all** scopes, custom rules, and the shortcut recorder:

| Category | Android `KeyEvent` Keycodes (Numeric ID) |
| :--- | :--- |
| **Navigation & Power** | `HOME` (3), `BACK` (4), `POWER` (26), `APP_SWITCH` (187), `SLEEP` (223), `WAKEUP` (224), `ALL_APPS` (284) |
| **Volume & Brightness** | `VOLUME_UP` (24), `VOLUME_DOWN` (25), `MUTE` (91), `VOLUME_MUTE` (164), `BRIGHTNESS_DOWN` (220), `BRIGHTNESS_UP` (221) |
| **Telephony, Camera & Assist** | `CALL` (5), `ENDCALL` (6), `CAMERA` (27), `HEADSETHOOK` (79), `ASSIST` (219), `VOICE_ASSIST` (231) |
| **Media Transport** | `MEDIA_PLAY_PAUSE` (85), `MEDIA_STOP` (86), `MEDIA_NEXT` (87), `MEDIA_PREVIOUS` (88), `MEDIA_REWIND` (89), `MEDIA_FAST_FORWARD` (90), `MEDIA_PLAY` (126), `MEDIA_PAUSE` (127) |

### Source & Device Exclusions

`KeyBridgeLogic.isExcludedSourceOrDevice()` rejects:
- `keyCode <= 0`
- Virtual keyboards (`deviceId == -1`)
- Events with non-zero `source` missing `SOURCE_KEYBOARD (0x00000101)`
- Gamepad, joystick, mouse, relative mouse, and stylus sources (`SOURCE_GAMEPAD`, `SOURCE_JOYSTICK`, `SOURCE_MOUSE`, `SOURCE_MOUSE_RELATIVE`, `SOURCE_STYLUS`, `SOURCE_BLUETOOTH_STYLUS`)
- Stylus side/tail buttons (`KEYCODE_STYLUS_BUTTON_TAIL = 311`, `KEYCODE_OPLUS_PENCIL_BTN1 = 756`)

### Effective Scope Resolution & Split-Screen Disclosure

`KeyBridgeLogic.resolveEffectiveScope(requestedScope, maxAllowedScope, hostRole, hostFlags, a11yConfirmedFullScreen)` enforces:

1. If `requestedScope <= SCOPE_OFF`, `maxAllowedScope <= SCOPE_OFF`, `hostRole == HOST_ROLE_NONE`, or `(hostFlags & HOST_FLAG_ACTIVE) == 0` → `SCOPE_OFF`.
2. If `hostRole == HOST_ROLE_RECORDER` (`KeyRecorderDialog`) → `min(SCOPE_EXTENDED, maxAllowedScope)`.
3. Let `clamped = min(requestedScope, maxAllowedScope)`. If `(hostFlags & HOST_FLAG_START_MENU_OPEN) != 0` → `min(clamped, SCOPE_SHORTCUTS)` so Start Menu text search keeps receiving typing/`Esc`/`Enter`/`Backspace` via `InputChannel`.
4. If `clamped == SCOPE_ALL`: allowed **only** when `a11yConfirmedFullScreen && (hostFlags & HOST_FLAG_MULTI_WINDOW) == 0`; otherwise automatically downgraded to `SCOPE_SHORTCUTS`.

> [!NOTE]
> **Split-screen disclosure**: Because `android:canRetrieveWindowContent="false"` intentionally prevents inspecting WindowManager window bounds, Android reports `AccessibilityEvent.isFullScreen() == true` even for split-screen Activities. Consequently, `SCOPE_ALL` requires explicit user opt-in inside KeyBridge and relies on Oronix reporting `HOST_FLAG_MULTI_WINDOW` to auto-downgrade in split-screen/freeform windows.

### Anti-Stuck-Key State Machine (`InterceptorState`) & `ModWatermark`

- **Zero-allocation 32-slot tracker (`InterceptorState`)**: Tracks up to `MAX_TRACKED_KEYS = 32` active intercepted `(deviceId, keyCode)` presses in primitive arrays. Returns one of three dispositions:
  - `RESULT_PASS_THROUGH (0)` — let Android handle the event.
  - `RESULT_CONSUME_ONLY (1)` — consume inside accessibility service without forwarding (absorbs physical `ACTION_UP` after an earlier synthetic release).
  - `RESULT_CONSUME_AND_FORWARD (2)` — consume and forward to Oronix over Binder.
- **Safety behaviors**:
  - Never hijacks mid-repeat (`repeatCount > 0`) of a key whose initial `ACTION_DOWN` was not intercepted.
  - Lost-`UP` recovery: a fresh initial `ACTION_DOWN` for an already-tracked key emits a synthetic `ACTION_UP` (`BRIDGE_FLAG_SYNTHETIC_RELEASE`, `KeyEvent.FLAG_CANCELED`, `metaState = 0`) first.
  - Gate-close drain (`drainUnreleasedForGateClose()`): on focus loss, lockscreen, ceiling reduction, `onInterrupt`, `onUnbind`, `unregisterSession`, or `binderDied`, marks all unreleased slots as released-to-host and flushes synthetic releases while retaining the slots so subsequent physical `ACTION_UP`s are cleanly absorbed.
  - **Strict leaf mutex**: `KeyBridgeHub.lock` is **never** held across any Binder call (`linkToDeath`, `unlinkToDeath`, or `FLAG_ONEWAY` callbacks), preventing cross-process deadlocks.
- **Host-side monotonic `seq` & cross-channel `ModWatermark`**:
  - `KeyBridgeClient` enforces monotonic per-session `seq` ordering and drops non-synthetic `ACTION_DOWN` events timestamped before `activeHostAttachedAtMs`.
  - `KeyBridgeLogic.ModWatermark` tracks `(lastModEventTimeMs, lastRawSideMods, lastRawLockMods)` across both Android `InputChannel` and KeyBridge Binder deliveries:
    - Synthetic releases clear only their own modifier bit without wiping live `InputChannel` modifiers or lock LEDs.
    - Older reordered `ACTION_UP` events (`eventTimeMs < lastModEventTimeMs`) never resurrect modifiers already released by a newer event (preventing simultaneous `Alt+Tab` release races from leaving `Alt` stuck).
    - Older reordered `ACTION_DOWN` events evaluate with their historical modifiers and set `needsPostModSync = true` so the host resynchronizes to the latest live modifier state immediately afterward.

---

## 4. Frozen Binder IPC v1 Wire Protocol Reference

> [!IMPORTANT]
> **IPC v1 is frozen.** `today.honkai.oronix` and standalone `today.honkai.oronix.keybridge` release independently. Never alter interface descriptors, transaction numbers, field order, bitmasks, or `PROTOCOL_VERSION = 1` semantics without incrementing `PROTOCOL_VERSION` across both repositories in a coordinated breaking release.

### Interface Descriptors & Protocol Metadata

| Constant | Value |
| :--- | :--- |
| `PROTOCOL_VERSION` | `1` (also declared as Manifest `<meta-data android:name="today.honkai.oronix.keybridge.PROTOCOL_VERSION" android:value="1" />`) |
| `SERVICE_DESCRIPTOR` | `"today.honkai.oronix.input.IKeyBridgeService"` |
| `CALLBACK_DESCRIPTOR` | `"today.honkai.oronix.input.IKeyBridgeCallback"` |
| `COMPANION_PACKAGE` | `"today.honkai.oronix.keybridge"` |
| `MAIN_PACKAGE` | `"today.honkai.oronix"` |
| `COMPANION_IPC_SERVICE_CLASS` | `"today.honkai.oronix.keybridge.KeyBridgeIpcService"` |
| `COMPANION_A11Y_SERVICE_CLASS` | `"today.honkai.oronix.keybridge.KeyBridgeAccessibilityService"` |

### Transaction Codes

#### `IKeyBridgeService` (Host → Companion)

| Transaction | Code | Mode | Request Parcel *(after interface token)* | Reply Parcel |
| :--- | :--- | :--- | :--- | :--- |
| `TX_GET_STATUS` | `FIRST_CALL_TRANSACTION + 0` (`1`) | Sync | *(none)* | `noException`, `int32 protocolVersion`, `int32 statusFlags` |
| `TX_REGISTER_SESSION` | `FIRST_CALL_TRANSACTION + 1` (`2`) | Sync | `int32 clientProtocolVersion`, `IBinder callbackBinder`, `int32 requestedScope`, `int32 hostRole`, `int32 hostFlags`, `int32 ruleCount (0..8)`, `int32[ruleCount] packedCustomRules` | `noException`, `int32 protocolVersion`, `int32 sessionToken` (`0` = rejected), `int32 statusFlags` |
| `TX_UPDATE_HOST_STATE` | `FIRST_CALL_TRANSACTION + 2` (`3`) | `FLAG_ONEWAY` | `int32 sessionToken`, `int32 requestedScope`, `int32 hostRole`, `int32 hostFlags`, `int32 ruleCount (0..8)`, `int32[ruleCount] packedCustomRules` | *(none)* |
| `TX_UNREGISTER_SESSION` | `FIRST_CALL_TRANSACTION + 3` (`4`) | `FLAG_ONEWAY` | `int32 sessionToken` | *(none)* |

Validation enforced in `ServiceStub`:
- `hostFlags` is masked with `HOST_FLAG_VALID_MASK (0x1F)`.
- `requestedScope` outside `[0, 3]` clamps to `SCOPE_OFF (0)`; `hostRole` outside `[0, 3]` clamps to `HOST_ROLE_NONE (0)`.
- `ruleCount < 0 || ruleCount > 8`: throws `IllegalArgumentException` in `TX_REGISTER_SESSION`, silently drops in `TX_UPDATE_HOST_STATE`.
- `clientProtocolVersion != 1` or `callbackBinder == null` or failed `linkToDeath`: `registerSession` returns `sessionToken = 0`.

#### `IKeyBridgeCallback` (Companion → Host)

| Transaction | Code | Mode | Request Parcel *(after interface token)* |
| :--- | :--- | :--- | :--- |
| `TX_CB_KEY_EVENT` | `FIRST_CALL_TRANSACTION + 0` (`1`) | `FLAG_ONEWAY` | Fixed **60-byte** primitive payload (11 × `int32` + 2 × `int64`, zero `Parcelable`s) |
| `TX_CB_STATE_CHANGED` | `FIRST_CALL_TRANSACTION + 1` (`2`) | `FLAG_ONEWAY` | `int32 sessionToken`, `int32 statusFlags` |

### Fixed 60-Byte `TX_CB_KEY_EVENT` Payload Layout

| Offset (bytes) | Size | Type | Field | Validation in `CallbackStub` |
| ---: | ---: | :--- | :--- | :--- |
| `0..3` | 4 B | `int32` | `sessionToken` | Must be `> 0` (and match active session) |
| `4..7` | 4 B | `int32` | `seq` | Must be `> 0` (monotonic per session) |
| `8..11` | 4 B | `int32` | `action` | Must be `ACTION_DOWN (0)` or `ACTION_UP (1)` |
| `12..15` | 4 B | `int32` | `keyCode` | Must be `1..1024` (`MAX_KEYCODE`) |
| `16..19` | 4 B | `int32` | `scanCode` | Must be `0..65535` (`MAX_SCANCODE`) |
| `20..23` | 4 B | `int32` | `metaState` | AOSP `KeyEvent` meta mask (`0` on synthetic release) |
| `24..27` | 4 B | `int32` | `repeatCount` | Must be `>= 0` |
| `28..31` | 4 B | `int32` | `evFlags` | AOSP `KeyEvent` flags (`FLAG_CANCELED` on synthetic release) |
| `32..35` | 4 B | `int32` | `deviceId` | Hardware input device ID |
| `36..39` | 4 B | `int32` | `source` | `InputDevice` source mask |
| `40..43` | 4 B | `int32` | `bridgeFlags` | Bit `0`: `BRIDGE_FLAG_SYNTHETIC_RELEASE (0x1)` |
| `44..51` | 8 B | `int64` | `downTime` | `KeyEvent.getDownTime()` (uptime ms) |
| `52..59` | 8 B | `int64` | `eventTime` | `KeyEvent.getEventTime()` (uptime ms) |

### Bitfields & Enumerations

#### Scopes (`requestedScope`, `maxAllowedScope`, `effectiveScope`)

| Value | Constant | String Key |
| ---: | :--- | :--- |
| `0` | `SCOPE_OFF` | `"off"` |
| `1` | `SCOPE_SHORTCUTS` *(Default ceiling & scope)* | `"shortcuts"` |
| `2` | `SCOPE_EXTENDED` | `"extended"` |
| `3` | `SCOPE_ALL` | `"all"` |

#### `hostRole`

| Value | Constant | Meaning |
| ---: | :--- | :--- |
| `0` | `HOST_ROLE_NONE` | No active host window |
| `1` | `HOST_ROLE_WAYLAND` | Wayland / Desktop window host |
| `2` | `HOST_ROLE_TOUCHPAD` | External-display Touchpad Controller |
| `3` | `HOST_ROLE_RECORDER` | `KeyRecorderDialog` shortcut recorder |

#### `hostFlags` (Valid Mask `0x1F`)

| Bit | Mask | Constant | Meaning |
| ---: | :--- | :--- | :--- |
| `0` | `0x01` | `HOST_FLAG_ACTIVE` | Host Activity is resumed and focused |
| `1` | `0x02` | `HOST_FLAG_MULTI_WINDOW` | Host Activity is in split-screen / freeform multi-window |
| `2` | `0x04` | `HOST_FLAG_EXTERNAL_DISPLAY` | External display projection is active |
| `3` | `0x08` | `HOST_FLAG_POINTER_LOCKED` | Host holds pointer capture / lock |
| `4` | `0x10` | `HOST_FLAG_START_MENU_OPEN` | External Start Menu search dialog is open |

#### `statusFlags`

| Bits | Mask | Constant | Meaning |
| ---: | :--- | :--- | :--- |
| `0` | `0x01` | `STATUS_A11Y_CONNECTED` | `KeyBridgeAccessibilityService` is bound and connected |
| `1` | `0x02` | `STATUS_A11Y_CONFIRMED` | `WindowGate` currently confirms `today.honkai.oronix` foreground |
| `2` | `0x04` | `STATUS_A11Y_FULLSCREEN` | `WindowGate` confirmed `isFullScreen == true` for Oronix |
| `3..4` | `0x18` | `STATUS_MAX_SCOPE_MASK` (`<< 3`) | Companion-owned `maxAllowedScope` (`1..3`) |
| `5..6` | `0x60` | `STATUS_EFF_SCOPE_MASK` (`<< 5`) | Currently active `effectiveScope` (`0..3`) |

#### Packed Custom Rules (`int32[0..8]`)

Each custom host shortcut rule is packed into a single 32-bit integer via `KeyBridgeLogic.packRule()`:

| Bits | Mask | Field | Notes |
| ---: | :--- | :--- | :--- |
| `0..15` | `0x0000FFFF` | `keyCode` | Android `KeyEvent` keycode (`1..1024`; 27 permanent system keys rejected) |
| `16` | `0x00010000` | `RULE_MOD_SHIFT` (`1 << 16`) | Canonical `Shift` modifier |
| `17` | `0x00020000` | `RULE_MOD_CTRL` (`2 << 16`) | Canonical `Ctrl` modifier |
| `18` | `0x00040000` | `RULE_MOD_ALT` (`4 << 16`) | Canonical `Alt` modifier |
| `19` | `0x00080000` | `RULE_MOD_META` (`8 << 16`) | Canonical `Meta` (`Super/Win`) modifier |
| `20` | `0x00100000` | `RULE_SUPPORTS_SHIFT_REVERSE` (`16 << 16`) | Also matches `ruleMods \| Shift` when `Shift` is not set in `ruleMods` |

`isValidCustomRule()` requires either at least one of `Ctrl` / `Alt` / `Meta`, or a standalone-allowed keycode (`F1–F12`, `KEYCODE_MENU`, `KEYCODE_BREAK`). Invalid rules are silently discarded by `KeyBridgeHub.copyCustomRulesLocked()`.

---

## 5. Versioning & `Era-Nova` / `updates-v1.json` Compatibility

- **Seamless upgrade from monorepo builds**: The last KeyBridge APK built inside `qrzbing/oronix` (`v0.5.9`) used `versionCode="26"`. Standalone `oronix-keyboard` starts at **`versionCode="27"`, `versionName="1.0.0"`**, allowing in-place upgrades without uninstalling or re-granting Restricted Settings / Accessibility when signed with the same release key.
- **Manifest protocol metadata**: `AndroidManifest.xml` declares `today.honkai.oronix.keybridge.PROTOCOL_VERSION = 1` so Oronix's Components Hub can inspect protocol compatibility statically in addition to the runtime `TX_REGISTER_SESSION` handshake.
- **`UpdateManifestLogic` URL allowlist migration (`Era-Nova`)**: In `qrzbing/oronix <= v0.5.9`, `UpdateManifestLogic.isAllowedOfficialUrl()` and `isAllowedReleaseUrl()` accept only `https://github.com/qrzbing/` and `https://raw.githubusercontent.com/qrzbing/`. Before pointing `qrzbing/oronix-packages/catalog/updates-v1.json`'s `"keybridge"` entry at `https://github.com/Era-Nova/oronix-keyboard/releases/...`, `qrzbing/oronix` must be updated to allow `https://github.com/Era-Nova/` (see the migration checklist in [`AGENTS.md`](../AGENTS.md)). Users on older Oronix versions can still install matching-signature APKs directly from [GitHub Releases](https://github.com/Era-Nova/oronix-keyboard/releases) with full IPC v1 compatibility.
