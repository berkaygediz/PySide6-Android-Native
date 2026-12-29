# PySide6-Android-Native

Native Windows and Linux packager for Python 3.14 and PySide6 6.12.1 Android `arm64-v8a` APKs and Play Store AABs. Packages Qt for Python apps without `buildozer`, `python-for-android`, VMs, or cross-compiling CPython and Qt from source.

## Architecture Overview

Unlike `pyside6-android-deploy` (which delegates CPython and packaging to `buildozer` and `python-for-android` on Unix hosts), PySide6-Android-Native runs directly on Windows 10/11 and Linux using prebuilt official Qt for Python `android_aarch64` wheels and the prebuilt Chaquopy Python 3.14 `arm64-v8a` runtime:

| Layer | Component | Responsibility |
| --- | --- | --- |
| **Android Shell** | `common/templates/BootstrapActivity.java.tmpl` | `QtActivity` subclass with Android 12+ (`values-v31`) splash styling, stamp-guarded asset extraction, and `ACTION_VIEW` / `ACTION_SEND` URI forwarding. |
| **Native JNI Launcher** | `common/jni/py_android_main.cpp` | Small C++ entry library compiled with CMake + Ninja + NDK LLVM (`lib<app>_arm64-v8a.so`, 16 KiB ELF page aligned). |
| **Python 3.14 Runtime** | Chaquopy `arm64-v8a` runtime + stdlib | Prebuilt `libpython3.14.so`, OpenSSL, SQLite, and `lib-dynload/*.so` verified by pinned SHA-256 digests. |
| **Qt 6 + PySide6 6.12.1** | Official Qt for Python `android_aarch64` wheels | Transitive ELF scan bundles only required `libQt6*.so` libraries, Android Qt plugins, and `.jar` bridges. |
| **Extra Packages** | `--extra-site-package` & `--android-wheel` | Bundles explicit pure-Python packages and PEP 738 `cp314-android_24_arm64_v8a.whl` binary wheels with `RTLD_GLOBAL` preloading and optional `--sha256` pinning. |
| **Bootstrap Loader** | `common/templates/bootstrap_android.py.tmpl` | `MetaPathFinder` loading Android-renamed `libpyext_*.so` / `libpydyn_*.so` extensions directly from `nativeLibraryDir`. |

**Scope:** Targets `arm64-v8a`, Python 3.14, and PySide6 6.12.1; requires a host JDK, Android SDK/NDK, and Gradle.

## Requirements

- **Host OS:** Windows 10/11 or Linux (Ubuntu, Debian, Fedora, Arch).
- **Host Python:** Python 3.11+ (standard library only; zero third-party runtime dependencies).
- **JDK:** 17-25 (`JAVA_HOME`, `PATH`, or standard install roots).
- **Android SDK:** `platform-tools`, `platforms;android-36` (up to `android-37` via `--compile-sdk`), `build-tools;36.0.0+`, `cmake`, `ninja`, and a stable NDK (`r27`-`r30`, e.g. `30.0.16248370`; preview/beta NDKs are rejected).
- **Gradle:** `9.6.0+` required by Android Gradle Plugin `9.5.3` (`9.9.4` recommended and verified).

Platform setup guides:
- **Windows:** [windows/README.md](windows/README.md)
- **Linux / WSL2:** [linux/README.md](linux/README.md)

## Quick Start

Install the CLI entrypoint (or run `windows/build_apk.py` / `linux/build_apk.py` directly):

```bash
python -m pip install .
pyside6-android-native --version
```

Build and launch a debug APK on a USB device:

```bash
pyside6-android-native \
  --project-root /path/to/your-app \
  --build-dir /path/to/your-app/build/pyside_android_native \
  --package-name org.example.myapp \
  --app-name MyApp \
  --activity-class MyAppActivity \
  --package-dir myapp \
  --entry myapp.__main__:main \
  --icon assets/icon.png \
  --version 1.0.0 --abi arm64-v8a \
  --install --launch
```

## CLI Reference

| Flag | Description |
| --- | --- |
| `--project-root PATH` | Root directory containing packages passed to `--package-dir`. |
| `--build-dir PATH` | Intermediate CMake/Gradle staging directory. |
| `--package-name ID` | Android `applicationId` (e.g. `org.example.myapp`). |
| `--app-name NAME` | Launcher label and splash title. |
| `--lib-name NAME` | Native JNI library base name (default: last segment of `--package-name`). |
| `--activity-class NAME` | Generated `QtActivity` subclass name. |
| `--package-dir DIR` | Repeatable. Python package directory relative to `--project-root`. |
| `--extra-site-package PKG` | Repeatable. Explicit pure-Python package from the active venv (no implicit defaults; native binaries fail the build). |
| `--android-wheel SPEC` | Repeatable. PEP 738 `cp314-android_24_arm64_v8a.whl` local path or HTTPS URL. |
| `--sha256 HEX` | Repeatable. SHA-256 digest matching each `--android-wheel` in order. |
| `--entry MODULE:CALLABLE` | Python entrypoint (e.g. `myapp.__main__:main`). |
| `--icon PATH` | Square PNG launcher icon (512x512 recommended, 1-4096 px). Generates a deterministic 512x512 default icon when omitted. |
| `--manifest PATH` | Optional custom `AndroidManifest.xml` (intent filters, deep links, file types). |
| `--version [STR]` / `--version-code INT` | App `versionName` (default `1.0.0`) and `versionCode`. Pass `--version` with no value (or `--builder-version`) to print the builder version. |
| `--abi ABI` | Target ABI (default and currently supported: `arm64-v8a`). |
| `--compile-sdk N` / `--target-sdk N` / `--min-sdk N` | Android SDK levels (defaults: `36` / `36` / `26`; `compile-sdk` range `31`-`37`). |
| `--sdk PATH` / `--ndk VERSION` | Android SDK root and exact NDK folder name under `<sdk>/ndk`. |
| `--keystore PATH` / `--ks-alias NAME` | Release signing keystore and alias (requires `--aab`). |
| `--ks-pass-env VAR` / `--key-pass-env VAR` | Environment variable names for keystore/key passwords (never passed on CLI). |
| `--aab` | Build an Android App Bundle (`.aab`). Without `--keystore`, outputs a debug-signed AAB for local testing only (not for Play Store upload). |
| `--out PATH` | Custom output path (default: `<project-root>/dist/<AppName>-<version>-android-<abi>-<debug\|release>.<apk\|aab>`). |
| `--install` / `--launch` | Install via `adb install -r` and start immediately (debug APK only). |

## Cache and Integrity

Downloaded Qt, Shiboken6, Chaquopy, and Android wheels are cached and reused across builds:
- **Windows:** `%LOCALAPPDATA%\PySide6AndroidNativeCache`
- **Linux:** `~/.cache/pyside6-android-native`

Core downloads use HTTPS with pinned SHA-256 verification and ZIP CRC / path-traversal checks. Corrupt cached archives are discarded and re-downloaded automatically.

## Testing

```bash
python -m pytest -W error
python -m ruff check .
```

## Documentation & Policies

- Platform guides: [windows/README.md](windows/README.md) · [linux/README.md](linux/README.md)
- Community & governance: [CONTRIBUTING.md](CONTRIBUTING.md) · [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) · [SUPPORT.md](SUPPORT.md) · [SECURITY.md](SECURITY.md)
- Licensing & releases: [LICENSE](LICENSE) · [NOTICE](NOTICE) · [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) · [CHANGELOG.md](CHANGELOG.md)
