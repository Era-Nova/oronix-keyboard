# Changelog

All notable changes to **Oronix KeyBridge** (`today.honkai.oronix.keybridge`) are documented in this file.
Each release entry is automatically extracted by `.github/workflows/release.yml` when pushing a `v*` tag (publishing only top-level `- ...` summary bullets to GitHub Releases and Telegram while keeping indented `  - ...` details here).

## Unreleased

### 中文

#### 优化改进
- 发版流水线支持自动发布去中心化 `release-meta` 清单与防降级校验
  - 新增纯 Python 标准库清单生成器 `tools/gen-release-manifest.py` 与单元测试 `tools/test_gen_release_manifest.py`，严格校验 Schema v1、官方组织 URL 白名单、`id`/`packageName`/`minHostVersionCode` 与 SHA-256
  - `.github/workflows/release.yml` 在每次发版附带 `release-manifest.json` 资产；正式版标签（不含 `-`）使用掩码环境变量鉴权与 `--check-downgrade-against` 防降级检查自动推送单提交孤立分支 `release-meta`，供 `Oronix >= 0.5.10` 单跳直读检查更新

### English

#### Improved
- Auto-publish decentralized `release-meta` manifests with anti-downgrade guard in the release workflow
  - Adds pure-stdlib `tools/gen-release-manifest.py` and offline `tools/test_gen_release_manifest.py` validating Schema v1, official org URL allowlists, `id`/`packageName`/`minHostVersionCode`, and release APK SHA-256
  - Updates `.github/workflows/release.yml` to attach `release-manifest.json` on every release and automatically publish a single-commit orphan `release-meta` branch on stable tags (with masked env auth and `--check-downgrade-against` downgrade protection) for single-hop discovery in `Oronix >= 0.5.10`

## v1.0.0 (2026-12-26)

### 中文

#### 新增功能
- **从 `qrzbing/oronix`（`Oronix v0.5.9`）独立拆仓发布 `Oronix KeyBridge` 首个独立版本（`versionCode 27`、`versionName 1.0.0`）**：
  - 独立仓库 [`Era-Nova/oronix-keyboard`](https://github.com/Era-Nova/oronix-keyboard) 承接零网络权限、零原生库、零 AndroidX 的实体键盘快捷键伴生 APK（`today.honkai.oronix.keybridge`，`minSdk=29`，`targetSdk=35`），沿用冻结的 **Binder IPC v1** 线缆协议（60 字节零 `Parcelable` `TX_CB_KEY_EVENT`、双向单签名 SHA-256 鉴权、伴侣侧安全上限、锁屏硬门禁、`WindowGate`、27 个永久系统键与 `InterceptorState` / `ModWatermark` 防卡键机制）。
  - `versionCode` 设为 `27`（严格高于原单体仓库末版 `Oronix v0.5.9` 的 `versionCode 26`），配合同一正式签名证书即可无缝覆盖升级，无需卸载或重新解锁「受限设置」与无障碍权限。
- **Manifest 协议元数据与安全加固**：
  - 在 `AndroidManifest.xml` 中新增 `<meta-data android:name="today.honkai.oronix.keybridge.PROTOCOL_VERSION" android:value="1" />`，支持 Oronix 扩展与组件中心在运行时握手前静态校验协议版本；同步加固 `allowBackup="false"`、`fullBackupContent="false"`、`extractNativeLibs="false"` 与 `usesCleartextTraffic="false"`。
- **独立免 Gradle / 免 NDK 构建、7 项二进制门禁与纯 JVM 测试套件**：
  - 配备独立 `Makefile`（R8 裁剪产出约 `42 KB` 正式包，支持 `BUILD_TYPE=debug` 与 `USE_R8=0`）、5 项静态门禁（`tools/check-arch.sh`）、7 项纯 Python 二进制/DEX/无障碍/单签名门禁（`tools/verify-apk.py`）、自动回落同级 `wmdroid` 密钥的签名脚本（`tools/sign-apk.sh`）以及共享契约逐字节比对脚本（`tools/check-contract-sync.sh`）。
  - 提取零 `android.*`、零 `KeybindingLogic`、零 JUnit 依赖的独立纯 JVM 单元测试 `KeyBridgeLogicTest`。
- **独立 CI / 滚动预发布 / 正式发版工作流与双语文档**：
  - 新增免 NDK 组合 Action（`.github/actions/setup-android/action.yml`）、CI 与 `prerelease` 工作流（`.github/workflows/ci.yml`）以及支持自动提取更新日志并生成 `updates-v1.json` `"keybridge"` 片段的 `v*` 发版工作流（`.github/workflows/release.yml`）。
  - 补齐 Oronix 风格中英双语文档：`README.md` / `README_zh.md`、安全架构与冻结 IPC v1 协议规范、从源码构建指南、`AGENTS.md`（含 `wmdroid` `UpdateManifestLogic` 迁移清单）与双授权 `CONTRIBUTING.md`。

### English

#### Added
- **Initial standalone release of Oronix KeyBridge extracted from `qrzbing/oronix` (`Oronix v0.5.9`) (`versionCode 27`, `versionName 1.0.0`)**:
  - Establishes [`Era-Nova/oronix-keyboard`](https://github.com/Era-Nova/oronix-keyboard) as the standalone repository for the zero-network, zero-permission, zero-native-code hardware keyboard companion APK (`today.honkai.oronix.keybridge`, `minSdk=29`, `targetSdk=35`), maintaining 100% wire compatibility with the frozen **Binder IPC v1** protocol (60-byte zero-`Parcelable` `TX_CB_KEY_EVENT`, mutual single-signer SHA-256 peer verification, companion-owned scope ceiling, lockscreen hard gate, `WindowGate`, 27 permanent system keys, and `InterceptorState` / `ModWatermark` anti-stuck-key protection).
  - Sets `versionCode="27"` (strictly `> 26` from monorepo `Oronix v0.5.9`), enabling seamless in-place upgrades over prior monorepo companion installs signed with the same release certificate without re-granting Restricted Settings or Accessibility permissions.
- **Manifest protocol metadata & hardening**:
  - Declares `<meta-data android:name="today.honkai.oronix.keybridge.PROTOCOL_VERSION" android:value="1" />` for static protocol compatibility checks alongside hardened attributes (`allowBackup="false"`, `fullBackupContent="false"`, `extractNativeLibs="false"`, `usesCleartextTraffic="false"`, and zero `<uses-permission>`).
- **Standalone Gradle-free / NDK-free build system, 7-point binary gate & pure-JVM tests**:
  - Adds a dedicated `Makefile` (R8-shrunk `~42 KB` release APK, plus `BUILD_TYPE=debug` and `USE_R8=0`), 5-point static gate (`tools/check-arch.sh`), 7-point pure-Python binary/DEX/a11y/signer gate (`tools/verify-apk.py`), signing resolver (`tools/sign-apk.sh`), and optional byte-level vendored-contract sync verifier (`tools/check-contract-sync.sh`).
  - Extracts standalone pure-JVM `KeyBridgeLogicTest` with zero `android.*`, zero `KeybindingLogic`, and zero JUnit dependencies.
- **Independent CI / Pre-release / Release workflows & bilingual documentation**:
  - Adds NDK-free composite Android SDK action (`.github/actions/setup-android/action.yml`), CI + rolling `prerelease` workflow (`.github/workflows/ci.yml`), and `v*` tag Release workflow (`.github/workflows/release.yml`) with changelog extraction and automatic `updates-v1.json` `"keybridge"` snippet generation in GitHub Actions Step Summary.
  - Ships complete Oronix-style EN / `zh-CN` documentation (`README.md`, `README_zh.md`, `docs/*/security-and-protocol.md`, `docs/*/building.md`, `AGENTS.md` with the `wmdroid` `UpdateManifestLogic` migration checklist, and dual-licensed `CONTRIBUTING.md`).
