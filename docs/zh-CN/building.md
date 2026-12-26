[← README](../../README_zh.md) | [English](../building.md) | 简体中文

# 从源码构建与测试

Oronix KeyBridge 通过单个 [`Makefile`](../../Makefile) 实现**免 Gradle、免 Android NDK** 构建，可打包出约 `42 KB` 的纯 Java 11 正式版 APK（`today.honkai.oronix.keybridge`，零原生 `.so`、零 AndroidX）。

---

## 前置依赖

| 目标范围 | 所需工具 |
| :--- | :--- |
| **静态架构检查与纯 JVM 单测**（`make check-arch`、`make test`） | **JDK 11+**（`javac`、`java`）、`bash`、`awk`、`python3` 与 `make`——**无需 Android SDK 或 NDK** |
| **Android APK 构建与 7 项产物门禁**（`make apk`、`make verify-apk`） | **JDK 21**（或 JDK 11+，以 `--release 11` 编译）、**Android SDK**（`build-tools`：`aapt2`、`d8`、R8 所需的 `d8.jar`、`dexdump`、`zipalign`、`apksigner`；`platforms/android-*/android.jar`）与 `python3`——**免 Gradle、免 Android NDK** |
| **共享契约同步检查**（`make check-sync`） | 同级目录存在 `Era-Nova/oronix` 仓库检出（默认 `../wmdroid`，可通过 `WMDROID_DIR` 覆盖） |

---

## 本地构建与测试命令

[`Makefile`](../../Makefile) 会优先自动探测 `/nix/store` 或标准 `ANDROID_SDK_ROOT` / `ANDROID_HOME` 路径；在其他 Linux 环境中可通过环境变量或 Make 参数显式传入：

```bash
# 1. 运行 5 项静态架构与 Manifest 卫生门禁
./tools/check-arch.sh   # 或：make check-arch

# 2. 运行独立纯 JVM 单元测试 KeyBridgeLogicTest（零 android.*、零 JUnit）
make test

# 3. 编译、R8 裁剪、签名并执行 7 项门禁（约 42 KB -> build/oronix-keybridge.apk）
make apk \
  ANDROID_SDK_ROOT=/path/to/android-sdk \
  JAVA_HOME=/path/to/jdk-21

# 3b. 不比对同级主包签名，独立构建正式版 APK
make apk ORONIX_MAIN_APK=""

# 3c. 构建调试版 APK（d8 --debug，不裁剪、不限体积）
make apk BUILD_TYPE=debug

# 3d. 关闭 R8（退回 d8 --release，便于排障对比）
make apk USE_R8=0

# 4. 对已有 APK 单独重跑 7 项产物门禁
make verify-apk

# 5. 可选：字节级校验 4 个共享契约类与 ../wmdroid 是否完全一致
make check-sync

# 6. 安装到设备（必须与 Oronix 主程序使用同一签名证书）
adb install -r build/oronix-keybridge.apk

# 7. 清理构建产物
make clean
```

---

## 签名密钥链与 Keystore 配置

> [!IMPORTANT]
> **同证书强约束**：`today.honkai.oronix`（Oronix 主程序）与 `today.honkai.oronix.keybridge`（Oronix KeyBridge）在每次 Binder 事务中都会双向校验唯一签名证书的 SHA-256 指纹。两款 APK **必须使用完全相同的单个密钥签名**，且严禁将 `keystore.properties` 或 `.jks` 文件提交到仓库。

[`tools/sign-apk.sh`](../../tools/sign-apk.sh) 按以下严格优先级查找签名凭据：

1. **显式环境变量 / Make 参数**：`KEYSTORE`（配合可选 `KEY_ALIAS`、`KEYSTORE_PASS`、`KEY_PASS`）或 `KEYSTORE_PROPERTIES`。
2. **仓库根目录 `./keystore.properties`** *（已列入 `.gitignore`）*：标准 Java 属性格式（`storeFile`、`keyAlias`、`storePassword`、`keyPassword`）。在使用 Nix / home-manager 的维护者开发机上，通常将 `./keystore.properties` 软链指向本地 `~/.config/nix-config/secrets/` 中的私有配置，避免密钥落入仓库。
3. **同级主仓 `../wmdroid/keystore.properties`**：若当前仓库无 `./keystore.properties`，自动复用同级 `wmdroid` 检出的同一份正式签名配置。
4. **兜底调试密钥**：以上均不存在时自动生成并使用 `~/.android/debug.keystore`（`androiddebugkey`）。

---

## 构建变量一览

| 变量 | 默认值 | 说明 |
| :--- | :--- | :--- |
| `BUILD_TYPE` | `release` | `release`（R8 裁剪混淆并输出 `build/mapping.txt`，强制体积上限）或 `debug`（`d8 --debug`，未裁剪） |
| `USE_R8` | `1`（`release`）/ `0`（`debug`） | 直接调用 Android SDK 内置 `d8.jar` 中的 `com.android.tools.r8.R8`；设 `USE_R8=0` 可退回 `d8 --release` |
| `ORONIX_MAIN_APK` | `../wmdroid/build/oronix.apk` | 当该文件存在时，`verify-apk.py` 会比对伴侣包与主包签名 SHA-256 完全一致；传 `ORONIX_MAIN_APK=""` 可跳过跨包比对 |
| `EXPECTED_SIGNER_SHA256` | *（空）* | 可选 64 位十六进制签名证书 SHA-256 指纹，传入后由 `verify-apk.py` 强制校验 |
| `MAX_APK_BYTES` | `102400`（`release`）/ `0`（`debug`） | 正式版 APK 最大字节上限（`100 KiB`；`0` 表示关闭体积校验） |
| `WMDROID_DIR` | `../wmdroid` | `make check-sync` 比对同级 `Era-Nova/oronix` 检出的目录路径 |
| `ANDROID_SDK_ROOT` / `BUILD_TOOLS` / `ANDROID_JAR` / `JAVA_HOME` | 自动探测 | 非 `/nix/store` 或自定义路径时显式覆盖 SDK / JDK 位置 |
| `KEYSTORE_PROPERTIES` | *（自动）* | 显式指定 `keystore.properties` 文件路径 |
| `KEYSTORE` / `KEY_ALIAS` / `KEYSTORE_PASS` / `KEY_PASS` | *（自动）* | 显式传入签名凭据（优先级高于 `KEYSTORE_PROPERTIES`） |

---

## 静态与二进制验证门禁

### 5 项静态门禁（`tools/check-arch.sh`）

随 `make check-arch` 与 `make test` 自动运行：

1. **包路径一致性与零内部通配符导入**：校验 `java/` 与 `test/` 下全部源文件。
2. **纯 JVM 零 Android 边界**：校验 `KeyBridgeLogic.java` 与 `test/**` 零 `android.*` 引用。
3. **零 AndroidX、零过时组件与零 `KeybindingLogic`**：全仓源码与测试禁止 `androidx.*`、`AlertDialog`、`Spinner` 与 `KeybindingLogic`。
4. **Manifest 卫生检查**：校验包名 `today.honkai.oronix.keybridge`、`versionCode >= 27`、`minSdkVersion="29"`、`targetSdkVersion="35"`、**0** 个 `<uses-permission>` / `<permission*>`、`<queries>` 仅含 `today.honkai.oronix`、加固 `<application>` 属性（`allowBackup`、`fullBackupContent`、`extractNativeLibs`、`usesCleartextTraffic` 均为 `"false"`）、`PROTOCOL_VERSION="1"` 元数据以及全部 3 个导出组件（且 `KeyBridgeAccessibilityService` 要求 `BIND_ACCESSIBILITY_SERVICE` 并绑定 `@xml/key_bridge_accessibility`）。
5. **无障碍 XML 卫生检查**：校验 `res/xml/key_bridge_accessibility.xml` 声明 `canRetrieveWindowContent="false"`、`canRequestFilterKeyEvents="true"`、`accessibilityEventTypes="typeWindowStateChanged"`、`accessibilityFlags="flagRequestFilterKeyEvents"` 与 `settingsActivity="today.honkai.oronix.keybridge.KeyBridgeSetupActivity"`。

### 7 项二进制产物门禁（`tools/verify-apk.py`）

随 `make apk` 与 `make verify-apk` 自动校验 `build/oronix-keybridge.apk`：

1. **零权限门禁**：`aapt2 dump permissions` 与已编译 `AndroidManifest.xml` 中均为 0 条 `<uses-permission>` / `<permission*>` 声明。
2. **二进制无障碍配置校验**：验证 `KeyBridgeAccessibilityService` 通过 `android.accessibilityservice` 元数据精确绑定 `res/xml/key_bridge_accessibility.xml`，并强制校验 `canRetrieveWindowContent=false`、`canRequestFilterKeyEvents=true`、`accessibilityEventTypes=0x20`、`accessibilityFlags=0x20` 及正确的 `settingsActivity`。
3. **零原生代码门禁**：APK ZIP 中 0 个 `lib/` 或 `*.so` 条目、至少 1 个 `classes*.dex`，且 `dexdump` 确认 0 个 `NATIVE` 方法。
4. **Manifest 与 DEX 契约校验**：验证包名 `today.honkai.oronix.keybridge`、`versionCode >= 27`、`minSdk=29` / `targetSdk=35`、`<queries>` 仅含 `today.honkai.oronix`、加固 `<application>` 属性、`PROTOCOL_VERSION >= 1`、`KeyBridgeAccessibilityService` 声明 `BIND_ACCESSIBILITY_SERVICE`、全部 3 个导出组件（`KeyBridgeSetupActivity`、`KeyBridgeAccessibilityService`、`KeyBridgeIpcService`）均存在于 DEX 并保留默认无参构造 `<init>()V`，且 DEX 字符串池保留两条冻结 IPC v1 Binder 描述符（`IKeyBridgeService`、`IKeyBridgeCallback`）。
5. **DEX 纯净度校验**：在 `type_ids`、原始 DEX 字节与 `dexdump` 中确保 0 个 `KeybindingLogic`、0 个 `Landroidx/` / `AlertDialog` / `Spinner`，且 0 个超出白名单（`keybridge/`、`input/KeyBridge*`、`core/CompanionPackageVerifier`）的 `Ltoday/honkai/oronix/` 引用。
6. **包体上限门禁**：正式包必须 `<= MAX_APK_BYTES`（默认 `102,400 B` / `100 KiB`，R8 正式包实测约 `42 KB`）。
7. **唯一单签名证书 SHA-256 校验**：通过 `apksigner verify --verbose --print-certs` 拒绝多签名 APK，并按需与 `ORONIX_MAIN_APK` 及/或 `EXPECTED_SIGNER_SHA256` 做常量时间比对。

---

## 共享契约同步校验（`make check-sync`）

为保持本仓库完全独立且零 Gradle 子工程耦合，以下 4 个跨包契约文件直接内嵌（vendor）于 `java/today/honkai/oronix/`：

- `java/today/honkai/oronix/core/CompanionPackageVerifier.java`
- `java/today/honkai/oronix/input/KeyBridgeLogic.java`
- `java/today/honkai/oronix/input/KeyBridgeProtocol.java`
- `java/today/honkai/oronix/input/KeyBridgeVerifier.java`

每次修改这 4 个文件或同步上游 `../wmdroid` 时，运行 `make check-sync`（调用 [`tools/check-contract-sync.sh`](../../tools/check-contract-sync.sh)）即可执行逐字节比对，确保 Binder 两端零漂移。

---

## CI、发版工作流与 `updates-v1.json` 发布清单

### GitHub Actions 工作流

- **组合 Action（[`.github/actions/setup-android/action.yml`](../../.github/actions/setup-android/action.yml)）**：安装 Temurin JDK 21 并自动定位 Android SDK `build-tools`（`aapt2`、`d8`、`d8.jar`、`dexdump`、`zipalign`、`apksigner`）与 `android.jar`，**零 NDK**。
- **CI 与滚动预发布（[`.github/workflows/ci.yml`](../../.github/workflows/ci.yml)）**：
  - 监听 `main` / `master` 的 push 与 PR 及 `workflow_dispatch`。
  - 执行 `./tools/check-arch.sh` 与 `make test`，并以 `ORONIX_MAIN_APK=""` 同步构建并验签 `release` 与 `debug` APK。
  - 在非 PR 且已配置签名密钥 Secrets（`KEYSTORE_BASE64`、`KEY_ALIAS`、`KEYSTORE_PASS`、可选 `KEY_PASS`、可选仓库变量 `EXPECTED_SIGNER_SHA256`）时使用正式密钥签名，并在 `main`/`master` 上自动更新滚动 `prerelease`（含 `oronix-keybridge-prerelease.apk`、`oronix-keybridge-prerelease-debug.apk` 与 `.sha256`）。
  - 在 PR 或无 Secrets 时使用调试密钥构建两份 APK（`EXPECTED_SIGNER_SHA256=""`）并上传产物保留 14 天。
- **正式 Tag 发版（[`.github/workflows/release.yml`](../../.github/workflows/release.yml)）**：
  - 推送 `v*` 标签触发（支持 `v1.0.0-rc1` 等预发布后缀匹配 `versionName="1.0.0"`）。
  - 校验标签与 `AndroidManifest.xml` 一致性、检查签名 Secrets、运行 `./tools/check-arch.sh` + `make test`、签名构建 `oronix-keybridge-<tag>.apk` 与 `oronix-keybridge-<tag>-debug.apk`、生成 `.sha256`、从 [`CHANGELOG.md`](../../CHANGELOG.md) 提取发版说明（支持提交记录兜底）、发布 GitHub Release（`Oronix KeyBridge <tag>`），并在 Actions Step Summary 中输出可直接粘贴进 `updates-v1.json` 的 `"keybridge"` JSON 片段。

### 发版与目录更新清单

1. 递增 `AndroidManifest.xml` 中的 `android:versionCode`（严格单调递增，首发 `27` > 原单体仓 `26`）与 `android:versionName`。
2. 在 [`CHANGELOG.md`](../../CHANGELOG.md) 添加对应的 `## vX.Y.Z (YYYY-MM-DD)` 节。
3. 执行本地预检：
   ```bash
   ./tools/check-arch.sh && make test && make apk && make check-sync
   ```
4. 打 `vX.Y.Z` 标签并推送，触发 `.github/workflows/release.yml`。
5. 从 GitHub Actions 运行摘要中复制生成的 `"keybridge"` JSON 片段，更新至 `Era-Nova/oronix-packages` 的 `catalog/updates-v1.json`。
   > [!NOTE]
   > 在将 `updates-v1.json` 指向 `https://github.com/Era-Nova/oronix-keyboard/...` 之前，请先确认 `Era-Nova/oronix` 的 `UpdateManifestLogic` 白名单已放行 `https://github.com/Era-Nova/`（详见 [`AGENTS.md`](../../AGENTS.md)）。
