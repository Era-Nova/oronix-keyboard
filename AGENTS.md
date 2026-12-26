# Oronix KeyBridge (`oronix-keyboard`) — Contributor & AI Agent Guide

`oronix-keyboard` (`today.honkai.oronix.keybridge`, `minSdk=29`, `targetSdk=35`, initial standalone `v1.0.0` / `versionCode 27`) is the standalone, zero-network, zero-permission hardware keyboard companion APK for [Oronix (`Era-Nova/oronix`)](https://github.com/Era-Nova/oronix). It reclaims OEM-hijacked desktop shortcuts (`Super/Win`, `Alt+Tab`, `Alt+F4`, etc.) via an isolated `AccessibilityService` (`canRetrieveWindowContent="false"`) communicating over the frozen **Binder IPC v1** protocol.

---

## 1. Non-Negotiable Architectural & Security Redlines

All 5 static gates in `./tools/check-arch.sh` and all 7 binary gates in `tools/verify-apk.py` **must always pass**:

1. **Zero Gradle, zero Android NDK, zero AndroidX, pure Java 11**:
   - Built strictly with `Makefile` + `aapt2` + `javac --release 11 -Xlint:deprecation` + `R8` (`d8.jar`) / `d8` + `zipalign` + `apksigner`.
   - Zero `androidx.*`, zero `android.app.AlertDialog`, zero `android.widget.Spinner` anywhere in the repo.
   - Zero wildcard internal imports (`import today.honkai.oronix...*;`). Every file's `package` must match its directory path.
2. **Zero Android permissions & zero native libraries**:
   - `AndroidManifest.xml` must declare **0** `<uses-permission>`, `<uses-permission-sdk-23>`, or `<permission>` entries (especially **zero `INTERNET`**).
   - Built APK must contain **0** `lib/` or `*.so` entries, **0** dangling `KeybindingLogic` DEX references, and stay `<= 102,400 B` (100 KiB; `~42 KB` typical with R8) in release builds.
3. **Permanent Accessibility & Manifest hardening**:
   - `res/xml/key_bridge_accessibility.xml` must permanently declare `android:canRetrieveWindowContent="false"`, `android:canRequestFilterKeyEvents="true"`, `android:accessibilityEventTypes="typeWindowStateChanged"`, and `android:accessibilityFlags="flagRequestFilterKeyEvents"`.
   - `AndroidManifest.xml` must enforce `package="today.honkai.oronix.keybridge"`, `minSdkVersion="29"`, `targetSdkVersion="35"`, `android:allowBackup="false"`, `android:fullBackupContent="false"`, `android:extractNativeLibs="false"`, `android:usesCleartextTraffic="false"`, `<queries><package android:name="today.honkai.oronix" /></queries>`, and `<meta-data android:name="today.honkai.oronix.keybridge.PROTOCOL_VERSION" android:value="1" />`.
   - `android:versionCode` must stay strictly monotonic (`>= 27`, strictly greater than last monorepo `Oronix v0.5.9` `versionCode 26`).
4. **Pure-JVM zero-Android boundary**:
   - `java/today/honkai/oronix/input/KeyBridgeLogic.java` and `test/today/honkai/oronix/input/KeyBridgeLogicTest.java` must contain **0** `android.*` references, **0** `KeybindingLogic` dependencies, and **0** JUnit dependencies.
   - `make test` runs directly on host JDK 11+ without `android.jar`.
5. **Runtime security & concurrency invariants**:
   - **Pre-Parcel caller auth**: `ServiceStub.onTransact()` and `CallbackStub.onTransact()` must verify `Binder.getCallingUid()` via `CompanionPackageVerifier` (multi-user safe `appId`, exclusive single-package UID, `checkSignatures()`, single-signer rejection of `hasMultipleSigners()`, constant-time SHA-256) **before reading any Parcel byte**.
   - **Companion-owned scope ceiling**: `KeyBridgeHub.maxAllowedScope` is persisted privately in `keybridge_prefs` (default `SCOPE_SHORTCUTS`) and can only be changed locally by the user in `KeyBridgeSetupActivity`.
   - **Hard gates**: unconditionally pass through all keys on lockscreen/screen-off, require dual-foreground confirmation (`WindowGate` rejecting `windowId < 0`), preserve all 27 permanent system keys, and auto-downgrade `SCOPE_ALL` in split-screen/Start Menu.
   - **Strict leaf mutex**: `KeyBridgeHub.lock` must **never** be held across any Binder call (`linkToDeath`, `unlinkToDeath`, `FLAG_ONEWAY` callbacks).
6. **Secrets hygiene**:
   - **Never** read, print, log, or commit `keystore.properties`, `*.jks`, or `~/.config/nix-config/secrets/`.
7. **Changelog writing convention (`CHANGELOG.md`)**:
   - Keep `CHANGELOG.md` entries concise in a strict 2-level bullet structure:
     ```markdown
     - 概括内容（简短摘要）
       - 细节 1
       - 细节 2
     ```
   - Top-level bullets (`- ...`) must be short, human-readable summaries (no long class lists or symbol dumps) because `.github/workflows/release.yml` and `oronix-tg-webhook` publish **only top-level bullets** to GitHub Releases and Telegram (stripping indented `  - ...` detail lines to avoid Telegram truncation). Keep deep implementation details in indented sub-bullets or `docs/`.
8. **RC Pre-release ("打预发布") & Formal Release ("发正式版") workflow**:
   - Rolling `prerelease` tags are retired; all pre-releases use SemVer RC tags `vX.Y.Z-rcN` targeting the **next** version (e.g., `v1.0.1-rc1` → `v1.0.1`).
   - Increment `android:versionCode` monotonically (+1 on every RC and +1 again on the final release) and set `android:versionName="X.Y.Z-rcN"` in `AndroidManifest.xml`; skip `CHANGELOG.md` (commit-log fallback is automatic) and skip `updates-v1.json` for RCs. Pushing `vX.Y.Z-rcN` publishes a GitHub Pre-release (`--prerelease`) and delivers `#oronix_keyboard #prerelease` to the Telegram dev group.
   - Formal `vX.Y.Z` tags attach `release-manifest.json` to GitHub Release (`Latest`), automatically publish the single-commit orphan `release-meta` branch (with anti-downgrade guard and masked `GITHUB_TOKEN` env auth) for single-hop discovery in `Oronix >= 0.5.10`, deliver to Telegram channel (`#oronix_keyboard #release` + Release APK) & dev group (`#oronix_keyboard #debug` + Debug APK), and print the legacy `updates-v1.json` snippet in Actions Step Summary.

---

## 2. Repository Layout

```text
oronix-keyboard/
├── AndroidManifest.xml                           # Zero-permission companion manifest + PROTOCOL_VERSION=1 meta-data
├── proguard-rules.pro                            # R8 shrinking rules (Manifest components kept via aapt-rules.pro)
├── Makefile                                      # check-arch / check-sync / test / apk / verify-apk / clean
├── assets/icon.svg                               # Oronix KeyBridge branding icon
├── res/                                          # Minimal EN / zh-CN strings, adaptive icon, key_bridge_accessibility.xml
├── java/today/honkai/oronix/
│   ├── core/
│   │   └── CompanionPackageVerifier.java         # [Vendored contract] Exclusive-UID + single-signer SHA-256 verifier
│   ├── input/
│   │   ├── KeyBridgeLogic.java                   # [Vendored contract] Pure-JVM policy, WindowGate, InterceptorState, ModWatermark
│   │   ├── KeyBridgeProtocol.java                # [Vendored contract] Frozen Binder IPC v1 Stub/Proxy + 60B payload
│   │   └── KeyBridgeVerifier.java                # [Vendored contract] Thin wrapper over CompanionPackageVerifier
│   └── keybridge/
│       ├── KeyBridgeAccessibilityService.java    # [Companion] Lockscreen gate, TYPE_WINDOW_STATE_CHANGED, onKeyEvent
│       ├── KeyBridgeHub.java                     # [Companion] Leaf-mutex hub, scope ceiling, anti-stuck-key flushing
│       ├── KeyBridgeIpcService.java              # [Companion] Bound IKeyBridgeService peer-verified service
│       └── KeyBridgeSetupActivity.java           # [Companion] Zero-AndroidX DayNight status & scope-ceiling UI
├── test/today/honkai/oronix/input/
│   └── KeyBridgeLogicTest.java                   # Standalone pure-JVM unit tests (zero android.*, zero JUnit)
├── tools/
│   ├── check-arch.sh                             # 5-point static architecture & manifest/a11y hygiene gate
│   ├── sign-apk.sh                               # Signing chain (env -> ./keystore.properties -> ../wmdroid -> debug)
│   ├── verify-apk.py                             # Pure-Python 7-point binary / DEX / a11y / signer gate
│   ├── gen-release-manifest.py                   # Schema v1 release-meta manifest generator & anti-downgrade guard
│   ├── test_gen_release_manifest.py              # Offline unit tests for release-manifest.json generation
│   └── check-contract-sync.sh                    # Optional byte-level diff check against ../wmdroid
├── .github/
│   ├── actions/setup-android/action.yml          # Composite JDK 21 + Android SDK (no NDK) setup
│   └── workflows/{ci.yml,release.yml}            # CI + tagged RC/stable release w/ release-meta auto-publish
└── docs/                                         # Bilingual security/protocol & building guides (EN + zh-CN)
```

---

## 3. Frozen IPC v1 Contract & Vendored-Contract Sync Workflow

The 4 vendored contract files (`CompanionPackageVerifier.java`, `KeyBridgeLogic.java`, `KeyBridgeProtocol.java`, `KeyBridgeVerifier.java`) are shared with [`Era-Nova/oronix`](https://github.com/Era-Nova/oronix) (`wmdroid/app/java/today/honkai/oronix/{core,input}/`).

- **IPC v1 wire compatibility is frozen**:
  - Do **not** alter `SERVICE_DESCRIPTOR`, `CALLBACK_DESCRIPTOR`, transaction codes (`TX_GET_STATUS`..`TX_UNREGISTER_SESSION`, `TX_CB_KEY_EVENT`, `TX_CB_STATE_CHANGED`), the 60-byte `TX_CB_KEY_EVENT` field layout, bitfield meanings, or `PROTOCOL_VERSION = 1` semantics.
  - Full wire specification: [`docs/security-and-protocol.md`](docs/security-and-protocol.md).
- **Synchronizing non-breaking updates**:
  - Any compatible fix or refinement in the 4 vendored files must be mirrored verbatim into both `wmdroid` and `oronix-keyboard`.
  - Verify byte-for-byte parity with a sibling checkout using `make check-sync` (`./tools/check-contract-sync.sh`, `WMDROID_DIR=../wmdroid`).
- **Breaking protocol changes (future v2)**:
  - Must bump `PROTOCOL_VERSION` in `KeyBridgeLogic.java`, `AndroidManifest.xml` (`today.honkai.oronix.keybridge.PROTOCOL_VERSION`), and `UpdateManifestLogic.HOST_KEYBRIDGE_PROTOCOL_VERSION` in `wmdroid`, coordinated across both releases.

---

## 4. Common Commands

```bash
# 5-point static architecture & manifest hygiene gate
./tools/check-arch.sh

# Pure-JVM unit tests (JDK 11+ only, no android.jar)
make test

# Release manifest generator unit tests
python3 -m unittest tools/test_gen_release_manifest.py -v

# Build release APK (R8 shrunk) + run 7-point binary & signer gate
make apk

# Build release APK without sibling ../wmdroid/build/oronix.apk signer comparison
make apk ORONIX_MAIN_APK=""

# Build debug APK (d8 --debug, unshrunk)
make apk BUILD_TYPE=debug

# Re-run 7-point binary gate on existing build/oronix-keybridge.apk
make verify-apk

# Verify 4 vendored contract files match ../wmdroid byte-for-byte
make check-sync

# Clean build artifacts
make clean
```

---

## 5. Follow-Up Migration Checklist for `wmdroid` (`Era-Nova/oronix`) & `oronix-packages`

To complete the transition from the monorepo `wmdroid/keybridge/` build to standalone `Era-Nova/oronix-keyboard` distribution, execute these follow-up steps in `Era-Nova/oronix` and `Era-Nova/oronix-packages`:

1. **Extend `UpdateManifestLogic` URL allowlist (`Era-Nova/oronix`)**:
   - In `app/java/today/honkai/oronix/core/UpdateManifestLogic.java`, update `validateOfficialUrl()` so `isAllowedOfficialUrl()` and `isAllowedReleaseUrl()` accept `https://github.com/Era-Nova/` and `https://raw.githubusercontent.com/Era-Nova/` alongside legacy `https://github.com/qrzbing/` and `https://raw.githubusercontent.com/qrzbing/`. **Important**: `validateOfficialUrl()` matches against `lower = url.toLowerCase(Locale.ROOT)`, so the prefix constants must be lowercase (`"https://github.com/era-nova/"`, `"https://raw.githubusercontent.com/era-nova/"`).
   - Add unit test coverage in `app/test/today/honkai/oronix/core/UpdateManifestLogicTest.java` confirming `Era-Nova` HTTPS URLs pass while untrusted orgs, `http://`, userinfo, and traversal paths remain rejected.
2. **Update `ComponentsActivity` fallback releases URL (`Era-Nova/oronix`)**:
   - In `app/java/today/honkai/oronix/ui/ComponentsActivity.java`, add a dedicated `FALLBACK_RELEASES_KEYBRIDGE = "https://github.com/Era-Nova/oronix-keyboard/releases"` fallback for `UpdateManifestLogic.ID_KEYBRIDGE` instead of falling back to `FALLBACK_RELEASES_ORONIX` when `updates-v1.json` has no `releaseUrl`.
3. **Read `PROTOCOL_VERSION` metadata in `UpdateHubStore` (`Era-Nova/oronix`)** *(recommended)*:
   - In `app/java/today/honkai/oronix/platform/UpdateHubStore.java`, pass `PackageManager.GET_META_DATA` when inspecting `today.honkai.oronix.keybridge` and extract `today.honkai.oronix.keybridge.PROTOCOL_VERSION` (replacing the current `0` placeholder) so `ComponentHubLogic.InstallState.INCOMPATIBLE_PROTOCOL` checks installed companion APKs statically.
4. **Publish `"keybridge"` in `updates-v1.json` (`Era-Nova/oronix-packages`)**:
   - After tagging `v1.0.0` in `Era-Nova/oronix-keyboard` (and shipping step 1 in `Era-Nova/oronix`), paste the ready-to-use `"keybridge"` JSON block from `.github/workflows/release.yml`'s GitHub Actions Step Summary into `catalog/updates-v1.json`.
5. **Retire `wmdroid/keybridge/` (`Era-Nova/oronix`)**:
   - Once standalone CI/Release builds are green and signed with the official Oronix release keystore:
     - Remove `keybridge/`, the `keybridge-apk` target in `wmdroid/Makefile`, KeyBridge build/upload steps in `wmdroid/.github/workflows/{ci,release}.yml`, and the `keybridge/` section of `wmdroid/tools/check-arch.sh` & `tools/verify-dex-contracts.py`.
     - Retain the 4 shared classes (`CompanionPackageVerifier`, `KeyBridgeLogic`, `KeyBridgeProtocol`, `KeyBridgeVerifier`) plus `KeyBridgeClient` / `KeyBridgeHost` in `wmdroid/app/java/`, and keep them verified against `oronix-keyboard` via `make check-sync`.
     - Update `wmdroid` documentation (`README*.md`, `docs/*/keyboard-and-ime.md`, `docs/*/building.md`, `AGENTS.md`) to link to `https://github.com/Era-Nova/oronix-keyboard`.
