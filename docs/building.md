[← README](../README.md) | English | [简体中文](zh-CN/building.md)

# Building from Source & Testing

Oronix KeyBridge builds its `~42 KB` release APK (`today.honkai.oronix.keybridge`, pure Java 11, zero native `.so`, zero AndroidX) **without Gradle and without Android NDK** using a single [`Makefile`](../Makefile).

---

## Prerequisites

| Target Scope | Required Tools |
| :--- | :--- |
| **Static architecture check & pure-JVM tests** (`make check-arch`, `make test`) | **JDK 11+** (`javac`, `java`), `bash`, `awk`, `python3`, and `make` — **no Android SDK or NDK required** |
| **Android APK build & 7-point binary gate** (`make apk`, `make verify-apk`) | **JDK 21** (or JDK 11+, compiled with `--release 11`), **Android SDK** (`build-tools`: `aapt2`, `d8`, `d8.jar` for R8, `dexdump`, `zipalign`, `apksigner`; `platforms/android-*/android.jar`), and `python3` — **no Gradle and no Android NDK** |
| **Vendored contract sync check** (`make check-sync`) | Sibling checkout of `Era-Nova/oronix` (`../wmdroid`, or override `WMDROID_DIR`) |

---

## Local Build & Testing Commands

[`Makefile`](../Makefile) auto-detects Android SDK and JDK installations under `/nix/store` or standard `ANDROID_SDK_ROOT` / `ANDROID_HOME` paths. On other Linux environments, pass them explicitly via environment or Make variables:

```bash
# 1. Run 5-point static architecture & manifest hygiene gate
./tools/check-arch.sh   # or: make check-arch

# 2. Run standalone pure-JVM KeyBridgeLogicTest (zero android.*, zero JUnit)
make test

# 3. Build, R8-shrink, sign & verify release APK (~42 KB -> build/oronix-keybridge.apk)
make apk \
  ANDROID_SDK_ROOT=/path/to/android-sdk \
  JAVA_HOME=/path/to/jdk-21

# 3b. Build release APK without checking against a sibling main APK
make apk ORONIX_MAIN_APK=""

# 3c. Build debug APK (d8 --debug, unshrunk, unbounded size)
make apk BUILD_TYPE=debug

# 3d. Build release APK without R8 (d8 --release, useful for troubleshooting)
make apk USE_R8=0

# 4. Re-run 7-point binary gate on an existing APK
make verify-apk

# 5. Optional: verify the 4 vendored contract classes match ../wmdroid byte-for-byte
make check-sync

# 6. Install on device (must share the exact signing certificate with Oronix)
adb install -r build/oronix-keybridge.apk

# 7. Clean build outputs
make clean
```

---

## Signing Chain & Keystore Setup

> [!IMPORTANT]
> **Same-certificate requirement**: `today.honkai.oronix` (Oronix) and `today.honkai.oronix.keybridge` (Oronix KeyBridge) enforce mutual single-signer SHA-256 certificate equality on every Binder transaction. Both APKs **must be signed with the exact same sole key**. Never commit `keystore.properties` or `.jks` files.

[`tools/sign-apk.sh`](../tools/sign-apk.sh) resolves signing credentials in strict precedence order:

1. **Explicit environment / Make variables**: `KEYSTORE` (with optional `KEY_ALIAS`, `KEYSTORE_PASS`, `KEY_PASS`) or `KEYSTORE_PROPERTIES`.
2. **Repository-local `./keystore.properties`** *(gitignored)*: standard Java properties (`storeFile`, `keyAlias`, `storePassword`, `keyPassword`). On Nix / home-manager maintainer workstations, `./keystore.properties` is typically symlinked to a local secret file under `~/.config/nix-config/secrets/` so credentials never live inside git.
3. **Sibling monorepo `../wmdroid/keystore.properties`**: automatically reuses the exact same signing key as a sibling `wmdroid` checkout when `./keystore.properties` is absent.
4. **Fallback debug keystore**: automatically generates and uses `~/.android/debug.keystore` (`androiddebugkey`) if none of the above are present.

---

## Build Variables Reference

| Variable | Default | Behavior |
| :--- | :--- | :--- |
| `BUILD_TYPE` | `release` | `release` (R8 shrinking/obfuscation with `build/mapping.txt`, size cap enforced) or `debug` (`d8 --debug`, unshrunk) |
| `USE_R8` | `1` (`release`) / `0` (`debug`) | Invokes `com.android.tools.r8.R8` from Android SDK's `d8.jar`; set `USE_R8=0` to build with `d8 --release` |
| `ORONIX_MAIN_APK` | `../wmdroid/build/oronix.apk` | When this file exists, `verify-apk.py` verifies exact signer SHA-256 equality with the main Oronix APK; pass `ORONIX_MAIN_APK=""` to skip cross-APK matching |
| `EXPECTED_SIGNER_SHA256` | *(empty)* | Optional 64-hex signing certificate SHA-256 digest enforced by `verify-apk.py` |
| `MAX_APK_BYTES` | `102400` (`release`) / `0` (`debug`) | Maximum release APK size ceiling (`100 KiB`; `0` disables size check) |
| `WMDROID_DIR` | `../wmdroid` | Path to sibling `Era-Nova/oronix` checkout used by `make check-sync` |
| `ANDROID_SDK_ROOT` / `BUILD_TOOLS` / `ANDROID_JAR` / `JAVA_HOME` | Auto-detected | Override SDK/JDK locations when not using `/nix/store` or standard env vars |
| `KEYSTORE_PROPERTIES` | *(auto)* | Explicit path to a `keystore.properties` file |
| `KEYSTORE` / `KEY_ALIAS` / `KEYSTORE_PASS` / `KEY_PASS` | *(auto)* | Explicit signing credentials (overrides `KEYSTORE_PROPERTIES`) |

---

## Static & Binary Verification Gates

### 5-Point Static Gate (`tools/check-arch.sh`)

Run automatically by `make check-arch` and `make test`:

1. **Package-directory consistency & zero wildcard internal imports** across `java/` and `test/`.
2. **Pure-JVM zero-Android boundary** on `KeyBridgeLogic.java` and `test/**` (zero `android.*`).
3. **Zero AndroidX, zero legacy `AlertDialog` / `Spinner`, and zero `KeybindingLogic` references** across all Java sources and tests.
4. **Manifest hygiene**: `package="today.honkai.oronix.keybridge"`, `versionCode >= 27`, `minSdkVersion="29"`, `targetSdkVersion="35"`, **0** `<uses-permission>` / `<permission*>` entries, `<queries>` restricted to `today.honkai.oronix`, hardened `<application>` flags (`allowBackup`, `fullBackupContent`, `extractNativeLibs`, `usesCleartextTraffic` all `"false"`), `PROTOCOL_VERSION="1"` metadata, and exact 3 exported components (`KeyBridgeAccessibilityService` requiring `BIND_ACCESSIBILITY_SERVICE` and referencing `@xml/key_bridge_accessibility`).
5. **Accessibility XML hygiene**: `res/xml/key_bridge_accessibility.xml` declares `canRetrieveWindowContent="false"`, `canRequestFilterKeyEvents="true"`, `accessibilityEventTypes="typeWindowStateChanged"`, `accessibilityFlags="flagRequestFilterKeyEvents"`, and `settingsActivity="today.honkai.oronix.keybridge.KeyBridgeSetupActivity"`.

### 7-Point Binary Gate (`tools/verify-apk.py`)

Run automatically by `make apk` and `make verify-apk` on `build/oronix-keybridge.apk`:

1. **Zero permissions**: `0` `<uses-permission>` / `<permission*>` entries in both `aapt2 dump permissions` and compiled `AndroidManifest.xml`.
2. **Compiled Accessibility XML**: verifies `KeyBridgeAccessibilityService` binds `res/xml/key_bridge_accessibility.xml` via `android.accessibilityservice` metadata, and enforces `canRetrieveWindowContent=false`, `canRequestFilterKeyEvents=true`, `accessibilityEventTypes=0x20`, `accessibilityFlags=0x20`, and `settingsActivity=today.honkai.oronix.keybridge.KeyBridgeSetupActivity`.
3. **Zero native code**: `0` `lib/` or `*.so` ZIP entries, at least one `classes*.dex`, and `0` `NATIVE` methods in DEX (`dexdump`).
4. **Manifest & DEX contracts**: verifies `package="today.honkai.oronix.keybridge"`, `versionCode >= 27`, `minSdk=29` / `targetSdk=35`, `<queries>` only `today.honkai.oronix`, hardened `<application>` attributes, `PROTOCOL_VERSION >= 1`, `BIND_ACCESSIBILITY_SERVICE` on `KeyBridgeAccessibilityService`, all 3 exported Manifest components (`KeyBridgeSetupActivity`, `KeyBridgeAccessibilityService`, `KeyBridgeIpcService`) present in DEX with default `<init>()V`, and both frozen IPC v1 Binder descriptors (`IKeyBridgeService`, `IKeyBridgeCallback`) preserved in the DEX string pool.
5. **DEX purity**: `0` `KeybindingLogic` references (checked across `type_ids`, raw DEX bytes, and `dexdump`), `0` `Landroidx/` / `AlertDialog` / `Spinner`, and `0` unexpected `Ltoday/honkai/oronix/` references outside `keybridge/`, `input/KeyBridge*`, and `core/CompanionPackageVerifier`.
6. **APK size ceiling**: release APK must stay `<= MAX_APK_BYTES` (default `102,400 B` / `100 KiB`; typical R8 release is `~42 KB`).
7. **Single-signer SHA-256 verification**: enforces strictly 1 signer via `apksigner verify --verbose --print-certs` and optionally verifies constant-time equality against `ORONIX_MAIN_APK` and/or `EXPECTED_SIGNER_SHA256`.

---

## Contract Sync Verification (`make check-sync`)

Because `oronix-keyboard` is standalone and has zero Gradle subproject coupling, 4 shared IPC/verification classes are vendored under `java/today/honkai/oronix/`:

- `java/today/honkai/oronix/core/CompanionPackageVerifier.java`
- `java/today/honkai/oronix/input/KeyBridgeLogic.java`
- `java/today/honkai/oronix/input/KeyBridgeProtocol.java`
- `java/today/honkai/oronix/input/KeyBridgeVerifier.java`

Run `make check-sync` (invoking [`tools/check-contract-sync.sh`](../tools/check-contract-sync.sh)) whenever modifying these files or updating against a sibling `../wmdroid` checkout to confirm byte-for-byte parity on both sides of the Binder boundary.

---

## CI, Release Workflow & `updates-v1.json` Publishing Checklist

### GitHub Actions Workflows

- **Composite Action ([`.github/actions/setup-android/action.yml`](../.github/actions/setup-android/action.yml))**: sets up Temurin JDK 21 and locates Android SDK `build-tools` (`aapt2`, `d8`, `d8.jar`, `dexdump`, `zipalign`, `apksigner`) and `android.jar` with **zero NDK**.
- **CI ([`.github/workflows/ci.yml`](../.github/workflows/ci.yml))**:
  - Triggers on push/PR to `main` / `master` and `workflow_dispatch`.
  - Runs `./tools/check-arch.sh` and `make test`, builds and verifies both `release` and `debug` APKs (`ORONIX_MAIN_APK=""`, signed with release secrets on non-PR pushes or debug keystore on PRs), and uploads APK artifacts for 14 days.
- **Tagged Release & RC Pre-release ([`.github/workflows/release.yml`](../.github/workflows/release.yml))**:
  - Triggers on `v*` tags: tags containing `-` (such as `v1.0.1-rc1`) automatically publish a GitHub **Pre-release** (`--prerelease`) delivered to the Telegram dev group (`#oronix_keyboard #prerelease`); stable tags (`v1.0.1`) publish the formal Release (`Latest`) delivered to the Telegram channel (`#oronix_keyboard #release`) and dev group (`#oronix_keyboard #debug`).
  - Validates tag vs `AndroidManifest.xml`, verifies signing secrets, runs `./tools/check-arch.sh` + `make test` + `tools/test_gen_release_manifest.py`, builds and verifies `oronix-keybridge-<tag>.apk` and `oronix-keybridge-<tag>-debug.apk`, generates `.sha256` checksums and `release-manifest.json` (`tools/gen-release-manifest.py`), extracts top-level summary bullets from [`CHANGELOG.md`](../CHANGELOG.md) (with grouped commit-log fallback for RCs), publishes the GitHub Release (`Oronix KeyBridge <tag>`) with `release-manifest.json` attached, automatically updates the single-commit orphan `release-meta` branch on stable tags (with anti-downgrade protection), and prints a legacy `updates-v1.json` `"keybridge"` fallback snippet in Step Summary.

### Release & Catalog Publishing Checklist

1. Bump `android:versionCode` (strictly monotonic, starting at `27` > monorepo `26`) and `android:versionName` in `AndroidManifest.xml`.
2. Add a matching `## vX.Y.Z (YYYY-MM-DD)` entry to [`CHANGELOG.md`](../CHANGELOG.md).
3. Run local pre-flight checks:
   ```bash
   ./tools/check-arch.sh && make test && make apk && make check-sync
   ```
4. Tag `vX.Y.Z` and push the tag to trigger `.github/workflows/release.yml` — stable tags automatically publish `release-meta/release-manifest.json` for `Oronix >= 0.5.10`.
5. *(Legacy fallback only, for `Oronix <= v0.5.9`)*: optionally copy the `"keybridge"` JSON block from the GitHub Actions run summary into `Era-Nova/oronix-packages/catalog/updates-v1.json`.
