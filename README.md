# PySide6-Android-Native

PySide6 6.12.1 and Python 3.14 Android `arm64-v8a` APK/AAB packager for Windows and Linux (Ubuntu, Debian, Fedora, Arch). It packages apps without `buildozer`, `python-for-android`, Kivy toolchains, Hyper-V/VMware, or cross-compiling CPython and Qt from source.

## Comparison with `pyside6-android-deploy` and `buildozer`

`pyside6-android-deploy` is Qt's official Android deployment tool for Qt for Python. As of this writing, it runs on Unix hosts (Linux or macOS), uses official prebuilt PySide6/Shiboken6 Android wheels, and calls `buildozer` + `python-for-android` to build CPython and assemble the APK/AAB. `buildozer` and `python-for-android` are general Python-on-Android packagers that often build CPython, OpenSSL, SQLite, and other native dependencies from source; build time and NDK compatibility depend on the recipes and host OS.

PySide6-Android-Native runs on the native host:

- It uses official prebuilt Qt for Python `android_aarch64` wheels and the prebuilt Chaquopy Python 3.14 `arm64-v8a` runtime.
- It compiles only a small JNI launcher with the Android NDK's CMake/Ninja toolchain, then lets the installed Gradle + Android Gradle Plugin build the APK/AAB.
- It runs directly on Windows 10/11 and Linux without WSL2, a VM, or a Unix-only host.
- Current tradeoffs: only `arm64-v8a` is supported; the runtime is pinned to Python 3.14 / PySide6 6.12.1; you must provide a working JDK, Android SDK/NDK, and Gradle installation.

This project is not affiliated with The Qt Company, Chaquopy, or Google. Choose the tool that matches your host, architecture, and dependencies.

### How PySide6-Android-Native packages an app

| Layer | Source | Role |
| --- | --- | --- |
| **Android Shell (Java)** | `common/templates/BootstrapActivity.java.tmpl` (`QtActivity` subclass) | Shows a dark splash screen (`#181A1F`) with Android 12+ (`values-v31`) splash styling, unpacks `app_code.zip` / `pyside_py.zip` / `python_stdlib.zip` only when `build_stamp.txt` changes, and forwards `ACTION_VIEW`, `ACTION_SEND`, and custom URI schemes to Python. |
| **Native JNI Launcher (C++)** | `common/jni/py_android_main.cpp` (about 120 lines, CMake + Ninja + NDK LLVM) | The only C++ file compiled per build (`lib<app>_arm64-v8a.so`, 16 KiB ELF aligned `-Wl,-z,max-page-size=16384`). Verified with stable NDK r27-r30 releases, including r28c `28.2.13676358` and latest LTS r30 `30.0.16248370`. |
| **Python 3.14 ARM64 Runtime** | Chaquopy `target-3.14.8-0-arm64-v8a.zip` + `stdlib` | Prebuilt `libpython3.14.so`, stdlib, OpenSSL, SQLite, and `lib-dynload/*.so`; downloads use pinned SHA-256 verification. |
| **Qt 6 + PySide6 6.12.1** | Official Qt for Python `android_aarch64` wheels | Transitive ELF scan bundles only the `libQt6*.so` libraries your app uses, plus Android Qt platform/style/SVG/TLS plugins and `.jar` bridges. Core wheel downloads are pinned by SHA-256. |
| **Third-Party Packages & PEP 738 Wheels** | Explicit `--extra-site-package` + `--android-wheel` | Bundles pure-Python packages from your active venv (no implicit default; missing packages and native files fail the build) and precompiled PEP 738 `cp314-android_24_arm64_v8a.whl` wheels (such as `numpy`), preloading shared libs (`RTLD_GLOBAL`) and mapping C extensions via `ext_manifest.json`. Remote wheels must use HTTPS; provide matching `--sha256` digests when available. |
| **Runtime Loader (Python)** | `common/templates/bootstrap_android.py.tmpl` | Custom `MetaPathFinder` loads Android-renamed `libpyext_*.so` / `libpydyn_*.so` extensions directly from `nativeLibraryDir` with bytecode caching enabled (`config.write_bytecode = 1`). |

Build time depends on host CPU, Gradle daemon and cache state, NDK/CMake cache state, and whether inputs changed. The first build downloads the Qt/Chaquopy archives into the cache (roughly 100 MB or more); incremental rebuilds reuse those cached downloads and unchanged native/Gradle outputs. Exact timing is not guaranteed.

## Requirements

- **Host OS:** Windows 10/11 or Linux (verified on Ubuntu 26.04 LTS, Fedora 45, Debian 13 trixie, Arch Linux)
- **Host Python:** Python 3.11+ (standard library only; the builder needs no pip packages; CI covers 3.11, 3.12, 3.13, 3.14, and 3.15)
- **JDK:** 17-25 (`JAVA_HOME`, `PATH`, or standard JDK install directories)
- **Android SDK:** `platform-tools`, `platforms;android-36` (up to `android-37` with `--compile-sdk`), `build-tools;36.0.0+` (for example `37.0.0`), `cmake`, `ninja`, and a stable `ndk` release from r27-r30 (verified with r28c `28.2.13676358` and latest LTS r30 `30.0.16248370`; preview/beta NDKs are not supported)
- **Gradle:** `9.6.0+` required by Android Gradle Plugin `9.5.3`; `9.9.4` is preferred and tested. The builder checks `gradle --version` before building. Discovery order: `GRADLE_HOME`, `/opt/gradle/gradle-9.9.4`, standard roots (`/opt/gradle/gradle-*`, `C:\Gradle\gradle-*`), then `PATH`.

## Quick Start

### Windows

See [`windows/README.md`](windows/README.md).

```powershell
python windows\build_apk.py `
  --project-root C:\path\to\your-app `
  --build-dir C:\path\to\your-app\build\pyside_android_native `
  --package-name org.example.myapp `
  --app-name MyApp `
  --activity-class MyAppActivity `
  --package-dir myapp `
  --entry myapp.__main__:main `
  --icon assets\icon.png `
  --version 1.0.0 --abi arm64-v8a `
  --install --launch
```

### Linux (Ubuntu 26.04 / Fedora 45 / Debian 13 / Arch)

See [`linux/README.md`](linux/README.md) for Ubuntu 26.04 LTS, Fedora 45, Debian 13 (trixie), and Arch Linux steps verified in Podman.

```bash
python3 linux/build_apk.py \
  --project-root ~/repos/your-app \
  --build-dir ~/repos/your-app/build/pyside_android_native \
  --package-name org.example.myapp \
  --app-name MyApp \
  --activity-class MyAppActivity \
  --package-dir myapp \
  --entry myapp.__main__:main \
  --icon assets/icon.png \
  --version 1.0.0 --abi arm64-v8a \
  --install --launch
```

### Optional pip installation

Install the repository as a Python package (standard library runtime only) to get the `pyside6-android-native` console entrypoint:

```bash
python -m pip install .
pyside6-android-native --version
```

The scripts `windows/build_apk.py` and `linux/build_apk.py` remain supported.

## CLI Reference

| Flag | Description |
| --- | --- |
| `--project-root PATH` | Root directory containing the Python packages passed to `--package-dir` |
| `--build-dir PATH` | Intermediate CMake/Gradle staging directory (keeps `src/` trees clean) |
| `--package-name ID` | Android `applicationId` (e.g. `com.example.myapp`) |
| `--app-name NAME` | Launcher and splash screen title |
| `--lib-name NAME` | Native JNI library base name (default: last segment of `--package-name`) |
| `--activity-class NAME` | Generated `QtActivity` subclass name |
| `--package-dir DIR` | Repeatable. Python package directory relative to `--project-root` |
| `--extra-site-package PKG` | Repeatable. Explicit pure-Python package copied from the active environment's `site-packages`. There is no implicit default, and missing packages, native `.so`/`.pyd`/`.dll`/`.dylib` files, or duplicates fail the build. |
| `--android-wheel SPEC` | Repeatable. PEP 738 `cp314-android_24_arm64_v8a.whl` HTTPS URL or local path (pure `.py`, `.so` extensions, and `*.libs/*.so` preloads). Plain `http://` URLs are rejected; wheel/library filename collisions fail the build. |
| `--sha256 HEX` | Repeatable. SHA-256 digest for the corresponding `--android-wheel`, in order. Provide one digest per wheel when used. |
| `--entry MODULE:CALLABLE` | Python entrypoint (e.g. `myapp.app:main`) |
| `--icon PATH` | Square PNG launcher icon (512x512 recommended), validated for PNG magic and square dimensions (1-4096 px) and centered in the Android 12+ splash safe zone. If omitted, the builder generates a deterministic 512x512 default PNG. |
| `--manifest PATH` | Optional custom `AndroidManifest.xml` (intent filters, file associations, deep links) |
| `--version [STR]` / `--version-code INT` | Android `versionName` (default `1.0.0`) / `versionCode`. Use `--version` with no value, or `--builder-version`, to print the builder version. |
| `--abi ABI` | Target ABI tag (default: `arm64-v8a`; unsupported ABIs are rejected) |
| `--compile-sdk N` / `--target-sdk N` / `--min-sdk N` | Android SDK levels (defaults: `36` / `36` / `26`). `compile_sdk` must be between `31` and `37` (AGP `9.5.3` maximum API level). |
| `--sdk PATH` / `--ndk VERSION` | Android SDK path and exact NDK version folder under `<sdk>/ndk` (missing versions fail instead of falling back) |
| `--keystore PATH` / `--ks-alias NAME` | Release keystore and alias (release builds require `--aab`) |
| `--ks-pass-env VAR` / `--key-pass-env VAR` | Environment variable names for release keystore/key passwords (never passed on command lines) |
| `--aab` | Build an Android App Bundle (`.aab`) instead of an `.apk`. Without `--keystore`, the AAB is signed with the debug keystore for local testing only; Google Play requires a release-signed AAB. |
| `--out PATH` | Output path (default: `<project-root>/dist/<AppName>-<version>-android-<abi>-<debug\|release>.<apk\|aab>`) |
| `--install` / `--launch` | Install via `adb install -r` and launch immediately (debug APK only; blocked for release/AAB builds) |

### Debug-signed AAB warning

`--aab` without `--keystore` builds `bundleDebug` and signs it with the debug keystore (`~/.android/debug.keystore`). Use it for local testing only; it is not suitable for Google Play upload. Populate the variables named by `--ks-pass-env` (and optionally `--key-pass-env`) through a secure prompt; do not paste passwords into shell history or CI logs.

## Cache and Integrity

The builder caches official PySide6, Shiboken6, Chaquopy, and PEP 738 wheel downloads once and reuses them across builds:

- **Windows:** `%LOCALAPPDATA%\PySide6AndroidNativeCache`
- **Linux:** `~/.cache/pyside6-android-native`

Core downloads use HTTPS and pinned SHA-256 digests (official Qt for Python `.sha256` files and Maven Central artifacts). The builder verifies cached archives again before use, discards corrupt files, and downloads them again. It checks Chaquopy archives for ZIP CRC integrity and path traversal before extraction. Remote `--android-wheel` URLs require HTTPS and can be pinned with `--sha256`.

## Running Tests

```bash
python -m pytest tests/
```

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md), and [SUPPORT.md](SUPPORT.md) before opening an issue or pull request. For security reports, follow [SECURITY.md](SECURITY.md) (including the build/runtime threat model).

## Licensing and Compliance

Licensed under Apache License 2.0; see [`LICENSE`](LICENSE). Builds download and bundle third-party components: Qt/PySide6, Shiboken6, the CPython/Chaquopy runtime, and any packages you add. Qt for Python and Qt libraries are available under LGPLv3 or commercial terms; other components have their own licenses. See [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) for a summary and review the exact license texts for the versions you distribute. You must comply with all third-party licenses and Google Play/Android requirements for your app.

Release history is in [`CHANGELOG.md`](CHANGELOG.md).
