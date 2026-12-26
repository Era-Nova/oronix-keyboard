<p align="center"><img src="assets/icon.svg" width="88" height="88" alt="Oronix KeyBridge"></p>

<div align="center">

# Oronix KeyBridge

Zero-network, zero-permission hardware keyboard companion APK for [Oronix](https://github.com/Era-Nova/oronix) (`today.honkai.oronix`), reclaiming OS-hijacked desktop shortcuts on non-rooted Android tablets.

English | [简体中文](README_zh.md) | [Releases](https://github.com/Era-Nova/oronix-keyboard/releases) | [Docs](#documentation) | [Oronix Main App](https://github.com/Era-Nova/oronix)

`Android 10+ (API 29–35)` · `~42 KB R8 APK` · `0 Permissions / 0 Native .so` · `IPC Protocol v1` · `GPL-3.0 / Commercial`

</div>

---

## Why a Separate Companion APK?

On non-rooted Android tablets (HyperOS, ColorOS, MagicOS, OneUI, etc.), OEM ROMs intercept hardware keyboard shortcuts such as **`Super/Win`**, **`Super+*`**, **`Alt+Tab`**, **`Alt+F4`**, and sometimes bare **`Esc`** or **`Ctrl+Space`** inside `PhoneWindowManager` *before* key events ever reach regular apps — even with `onKeyPreIme()`.

On non-rooted Android, only an `AccessibilityService` with `FLAG_REQUEST_FILTER_KEY_EVENTS` runs ahead of `PhoneWindowManager`. Oronix **deliberately refuses** to declare `BIND_ACCESSIBILITY_SERVICE` in the main APK (`today.honkai.oronix`) and instead isolates it into this standalone companion package (`today.honkai.oronix.keybridge`) for two reasons:

1. **Zero burden on everyday users**: Users who do not attach a physical keyboard never face Android 13–15 sideload Restricted Settings prompts or OEM security-scanner warnings on the main Oronix app.
2. **Strict Linux kernel UID isolation**: Because Oronix runs `--no-sandbox` Linux browsers and Electron apps under `today.honkai.oronix`'s UID, keeping the accessibility key filter in a separate, zero-permission package isolates system key events behind a separate kernel UID boundary.

Starting with **`v1.0.0` (`versionCode 27`)**, Oronix KeyBridge is maintained and released independently from this repository over the frozen **Binder IPC v1** protocol (`PROTOCOL_VERSION = 1`). Because `versionCode 27` is strictly greater than the last monorepo release (`Oronix v0.5.9`, `versionCode 26`), users can upgrade in place seamlessly with the same release signing certificate.

---

## Security & Isolation Guarantees

| Guarantee | Mechanism |
| :--- | :--- |
| **Zero Android Permissions** | Declares **0** `<uses-permission>` entries (no `INTERNET`, no storage, no overlay, no microphone) — physically unable to access the network or external data. Enforced statically (`tools/check-arch.sh`) and on built APKs (`tools/verify-apk.py`). |
| **Cannot Read Screen Content** | Permanently sets `android:canRetrieveWindowContent="false"` in `key_bridge_accessibility.xml` — cannot read screen text, passwords, notifications, or view hierarchies. |
| **Mutual Single-Signer Verification** | Every Binder transaction authenticates `Binder.getCallingUid()`, enforces an exclusive single-package UID (`today.honkai.oronix` ↔ `today.honkai.oronix.keybridge`), rejects multi-signer APKs, and verifies constant-time SHA-256 certificate equality **before reading a single Parcel byte**. |
| **Companion-Owned Scope Ceiling** | KeyBridge persists its own **Maximum Allowed Scope** (default: **System Shortcuts**). Even a compromised host process cannot escalate interception via IPC without explicit user opt-in inside KeyBridge. |
| **Hardware Lockscreen & Dual Foreground Gates** | Unconditionally passes all keys through whenever `KeyguardManager.isKeyguardLocked()` or `!PowerManager.isInteractive()`. Requires **both** host-reported active state and OS `TYPE_WINDOW_STATE_CHANGED` confirmation (`windowId >= 0`) of `today.honkai.oronix`. |
| **27 Permanent System Keys** | `Home`, `Back`, `Power`, `Sleep`, `Wakeup`, `Volume`, `Mute`, `App Switch`, `All Apps`, `Brightness`, `Camera`, `Media`, `Call`, and `Assist` keys are **never** intercepted in any scope. |
| **Split-Screen Auto-Downgrade** | `All Hardware Keys` automatically downgrades to `System Shortcuts` in multi-window / split-screen or while the Oronix Start Menu is open. |
| **Anti-Stuck-Key & `ModWatermark`** | Zero-allocation 32-slot `(deviceId, keyCode)` tracker emits synthetic releases on focus loss / lockscreen / ceiling drop / `onUnbind` / `binderDied` and absorbs stray physical `UP`s; monotonic `seq` + `eventTime` `ModWatermark` prevent cross-channel stuck modifiers. |
| **Tiny, Auditable Pure Java** | `~42 KB` release APK (R8-shrunk, Gradle-free, NDK-free), **0** native `.so` libraries, **0** AndroidX dependencies, and hardened Manifest flags (`allowBackup="false"`, `fullBackupContent="false"`, `extractNativeLibs="false"`, `usesCleartextTraffic="false"`). |

[Full Security Architecture & Frozen IPC v1 Protocol Reference →](docs/security-and-protocol.md)

---

## Interception Scopes

| Scope | Intercepted Hardware Keys *(while Oronix is foreground & unlocked)* |
| :--- | :--- |
| **Off (`off`)** | None. |
| **System Shortcuts (`shortcuts`)** *(Default)* | `Super/Win` (`Meta_L`/`Meta_R`) and all `Meta+*` chords, `Alt+Tab` (incl. `Shift`/`Ctrl` variants), `Alt+F4`, `Alt+Space`, `Alt+Esc`, ``Alt+` ``, `Ctrl+Esc`, `Ctrl+Alt+Del`, plus validated custom Oronix host shortcuts. Plain typing and Android IME remain unaffected. |
| **Extended Desktop Keys (`extended`)** | Everything in **System Shortcuts**, plus bare `Esc`, `Ctrl+Space`, `F1–F12`, `CapsLock`, `Menu`, `PrintScreen` (`SysRq`), `Pause` (`Break`), `ScrollLock`, `Search`, and all `Alt+*` / `Ctrl+Alt+*` chords (normal typing still stays on Android IME). Requires raising the ceiling inside the KeyBridge app. |
| **All Hardware Keys (`all`)** *(Fullscreen Only)* | All non-system physical keyboard keys directly to Linux (bypasses Android IME while fullscreen; auto-downgrades to **System Shortcuts** in split-screen/freeform and Start Menu). Requires explicit opt-in in **both** KeyBridge and Oronix. |

---

## Quick Start & Setup

Requires **Android 10+** (`API 29+`) and **[Oronix](https://github.com/Era-Nova/oronix)** (`today.honkai.oronix`) signed with the **same signing certificate**.

1. **Install matching-signature APK**:
   - Download `oronix-keybridge-v*.apk` (or `oronix-keybridge-prerelease.apk` for rolling pre-releases) from [GitHub Releases](https://github.com/Era-Nova/oronix-keyboard/releases), or build both APKs locally with the same keystore (see [Building from Source](docs/building.md)).
   - Official releases are signed with the same release key as `Era-Nova/oronix` and upgrade cleanly over monorepo `Oronix <= v0.5.9` KeyBridge builds (`versionCode 26` → `27+`). Mismatched signatures are automatically rejected at runtime.
   - *(In-app Hub)* Once `updates-v1.json` is published and Oronix's `UpdateManifestLogic` URL allowlist is updated to accept `https://github.com/Era-Nova/`, one-tap download and same-signer verification will also work directly from **Oronix → Settings → Components & Extensions**.
2. **Allow Restricted Settings *(Android 13–15 sideloads)***:
   - Open Android **Settings → Apps → Oronix KeyBridge** → tap the top-right **⋮** menu → **Allow restricted settings** *(or tap **App Info (Restricted Settings)** inside Oronix KeyBridge)*.
3. **Enable Accessibility Service**:
   - Launch **Oronix KeyBridge** (or open **Oronix → Settings → Hardware Keyboard & Shortcuts**) → tap **Open Accessibility Settings** → enable **Oronix KeyBridge**.
   - Return to Oronix: the KeyBridge status updates to **Active** (`System Shortcuts`).
4. *(Optional)* **Raise Maximum Allowed Scope**:
   - Open **Oronix KeyBridge**, raise **Maximum Allowed Scope** to **Extended Desktop Keys** or **All Hardware Keys**, then select the matching scope inside **Oronix → Settings → Hardware Keyboard & Shortcuts**.
5. *(Recommended on HyperOS / ColorOS / MagicOS)* In **Oronix KeyBridge → App Info**, set battery usage to **Unrestricted** so OEM background killers do not stop the accessibility service.

> [!NOTE]
> **Known Hardware & Platform Boundaries**
> - **Early-queued OS / firmware keys**: Hardware `Power`, keyboard `Fn` layers, and ROM-hardcoded `Win+L` lock chords consumed in `interceptKeyBeforeQueueing` run before Android's accessibility filter and cannot be intercepted without root.
> - **Firmware `KEYCODE_BACK` keyboards**: Some tablet pogo/Bluetooth keyboards emit `KEYCODE_BACK` on their `Esc` key. Because `Back` is permanently allowlisted, switch the keyboard to Windows/Linux mode or set **Oronix → Settings → Window Back Action → Esc**.
> - **Banking / anti-cheat apps**: Some financial or anti-cheat apps check whether *any* third-party accessibility service is enabled regardless of `canRetrieveWindowContent="false"`. Because KeyBridge is isolated in its own APK, you can disable or uninstall it anytime without affecting Oronix.
> - **Split-screen disclosure**: Because `canRetrieveWindowContent="false"` prevents reading WindowManager window bounds, Android reports `isFullScreen=true` for split-screen Activities; `All Hardware Keys` therefore requires explicit companion-side opt-in and auto-downgrades whenever Oronix reports multi-window mode.

---

## Documentation

| Guide | Covers |
| :--- | :--- |
| [Security & IPC v1 Protocol](docs/security-and-protocol.md) | UID isolation, mutual single-signer verification, `WindowGate`, 27 system keys, `InterceptorState` / `ModWatermark`, frozen Binder IPC v1 wire spec |
| [Building from Source](docs/building.md) | Gradle-free / NDK-free APK build, signing chain, 5 static & 7 binary gates, contract sync, CI/Release & `updates-v1.json` checklist |
| [Contributor & AI Agent Guide](AGENTS.md) | Non-negotiable redlines, repo layout, vendored contract sync rules, and `wmdroid` migration checklist |
| [Contributing](CONTRIBUTING.md) | Dual-licensing contribution grant (`GPL-3.0-only` + commercial) and PR pre-flight checks |
| [Changelog](CHANGELOG.md) | Standalone release history and notable changes |

**Ecosystem repos**: [`Era-Nova/oronix`](https://github.com/Era-Nova/oronix) (Oronix main app) · [`Era-Nova/oronix-packages`](https://github.com/Era-Nova/oronix-packages) (Nix bases, drivers & `updates-v1.json`) · [`Era-Nova/aquicast`](https://github.com/Era-Nova/aquicast) (Aquicast Web client)

---

## Building from Source

Requires only **JDK 11+** (JDK 21 recommended) and **Android SDK** (`build-tools` + `android.jar`) — **no Gradle and no Android NDK**.

```bash
./tools/check-arch.sh          # Run 5-point static architecture & manifest hygiene gate
make test                      # Run standalone pure-JVM KeyBridgeLogicTest
make apk                       # Build, R8-shrink, sign & run 7-point gate -> build/oronix-keybridge.apk
make apk BUILD_TYPE=debug      # Build debug APK (d8 --debug, unshrunk)
make check-sync                # Optional: verify vendored contract files match ../wmdroid
```

[Full build, signing & verification guide →](docs/building.md)

---

## License

Oronix KeyBridge is dual-licensed under **GNU GPLv3 (`GPL-3.0-only`)** and a **Commercial License**:

- **Open-Source License (`GPL-3.0-only`)**: You are free to use, modify, and redistribute Oronix KeyBridge under the terms of the [GNU General Public License v3.0](LICENSE) (`GPL-3.0-only`). Any distribution or derivative work incorporating Oronix KeyBridge must also be licensed under `GPL-3.0-only` with full corresponding source code.
- **Commercial License**: If you want to embed, bundle, preinstall, or distribute Oronix KeyBridge inside closed-source / proprietary products, commercial apps, or OEM device firmware without complying with `GPL-3.0-only` source-disclosure obligations, you must obtain a commercial license. For commercial licensing inquiries, please contact the author via [GitHub (@qrzbing)](https://github.com/qrzbing) or [Era-Nova/oronix](https://github.com/Era-Nova/oronix).
- **Trademarks**: The **Oronix** and **Oronix KeyBridge** names, logo, and branding are not granted under GPL-3.0. Modified builds or unofficial redistributions must not use the Oronix name or icon in a way that suggests official endorsement.

Contributions are welcome — please see [CONTRIBUTING.md](CONTRIBUTING.md) before submitting a pull request.
