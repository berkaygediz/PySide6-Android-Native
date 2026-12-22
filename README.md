# PySide6-Android-Native

PySide6 6.12.1 and Python 3.14 Android `arm64-v8a` APK packager for Windows and Linux (Ubuntu, Debian, Fedora, Arch). It packages apps without `buildozer`, `python-for-android`, Kivy toolchains, Hyper-V/VMware, or cross-compiling CPython and Qt from source.

## Comparison with `pyside6-android-deploy` and `buildozer`

Other Python-on-Android packagers compile CPython, OpenSSL, SQLite, and the Qt/PySide6 bindings from source with a Linux NDK toolchain. That usually takes 30 to 60 minutes or more, can break with newer NDKs, and is not supported on Windows hosts.

PySide6-Android-Native does not cross-compile CPython or Qt:

| Layer | Source | Role |
| --- | --- | --- |
| **Android Shell (Java)** | `common/templates/BootstrapActivity.java.tmpl` (`QtActivity` subclass) | Shows a dark splash screen (`#181A1F`) with Android 12+ (`values-v31`) splash styling, unpacks `app_code.zip` / `pyside_py.zip` / `python_stdlib.zip` only when `build_stamp.txt` changes, and forwards `ACTION_VIEW`, `ACTION_SEND`, and custom URI schemes to Python. |
| **Native JNI Launcher (C++)** | `common/jni/py_android_main.cpp` (about 120 lines, CMake + Ninja + NDK LLVM) | The only C++ file compiled per build (`lib<app>_arm64-v8a.so`, 16 KiB ELF aligned `-Wl,-z,max-page-size=16384`). Works with NDK `r27`-`r30+`. |
| **Python 3.14 ARM64 Runtime** | Chaquopy `target-3.14.8-0-arm64-v8a.zip` + `stdlib` | Prebuilt `libpython3.14.so`, stdlib, OpenSSL, SQLite, and `lib-dynload/*.so`. |
| **Qt 6 + PySide6 6.12.1** | Official Qt for Python `android_aarch64` wheels | Transitive ELF scan bundles only the `libQt6*.so` libraries your app uses, plus Android Qt platform/style/SVG/TLS plugins and `.jar` bridges. |
| **Third-Party Packages & PEP 738 Wheels** | `--extra-site-package` + `--android-wheel` | Bundles pure-Python packages from your active venv and precompiled PEP 738 `cp314-android_24_arm64_v8a.whl` wheels (such as `numpy`), preloading shared libs (`RTLD_GLOBAL`) and mapping C extensions via `ext_manifest.json`. |
| **Runtime Loader (Python)** | `common/templates/bootstrap_android.py.tmpl` | Custom `MetaPathFinder` loads Android-renamed `libpyext_*.so` / `libpydyn_*.so` extensions directly from `nativeLibraryDir` with bytecode caching enabled (`config.write_bytecode = 1`). |

Incremental rebuilds usually take about 7 to 15 seconds.

## Requirements

- **Host OS:** Windows 10/11 or Linux (verified on Ubuntu 26.04 LTS, Fedora 45, Debian 13 trixie, Arch Linux)
- **Host Python:** Python 3.11+ (standard library only; the builder itself needs no pip packages)
- **JDK:** 17-25 (`JAVA_HOME`)
- **Android SDK:** `platform-tools`, `platforms;android-36`, `build-tools;36.0.0+`, `ndk` (`r27`-`r30+`), `cmake`, `ninja`
- **Gradle:** `9.9.4+` (uses Android Gradle Plugin `9.5.3`)

## Quick Start

### Windows

See [`windows/README.md`](windows/README.md) for full details.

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

See [`linux/README.md`](linux/README.md) for Ubuntu 26.04 LTS, Fedora 45, Debian 13 (trixie), and Arch Linux instructions verified in Podman.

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

## CLI Reference

| Flag | Description |
| --- | --- |
| `--project-root PATH` | Root directory containing your `--package-dir` Python package(s) |
| `--build-dir PATH` | Intermediate CMake/Gradle staging directory (keeps `src/` trees clean) |
| `--package-name ID` | Android `applicationId` (e.g. `com.example.myapp`) |
| `--app-name NAME` | User-visible launcher and splash screen title |
| `--lib-name NAME` | Native JNI library base name (default: last segment of `--package-name`) |
| `--activity-class NAME` | Generated `QtActivity` subclass name |
| `--package-dir DIR` | Repeatable. Python package directory relative to `--project-root` |
| `--extra-site-package PKG` | Repeatable. Pure-Python package copied from the active Python environment's `site-packages` |
| `--android-wheel SPEC` | Repeatable. PEP 738 `cp314-android_24_arm64_v8a.whl` URL or local path (pure `.py`, `.so` extensions, and `*.libs/*.so` preloads) |
| `--entry MODULE:CALLABLE` | Python entrypoint (e.g. `myapp.app:main`) |
| `--icon PATH` | Square transparent-corner PNG icon (512×512 recommended); automatically centered in Android 12+ splash safe zone |
| `--manifest PATH` | Optional custom `AndroidManifest.xml` (intent filters, file associations, deep links) |
| `--version STR` / `--version-code INT` | Android `versionName` / `versionCode` |
| `--out PATH` | Output APK path (default: `<project-root>/dist/<AppName>-<version>-android-<abi>-debug.apk`) |
| `--install` / `--launch` | Install via `adb install -r` and launch immediately |

## Cache Locations

Official PySide6, Shiboken6, Chaquopy, and PEP 738 wheel downloads are cached once and reused across builds:

- **Windows:** `%LOCALAPPDATA%\PySide6AndroidNativeCache`
- **Linux:** `~/.cache/pyside6-android-native`

## Running Tests

```bash
python -m pytest tests/
```

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md),
and [SUPPORT.md](SUPPORT.md) before opening an issue or pull request. Security
reports follow [SECURITY.md](SECURITY.md).

## License

Apache License 2.0. See [`LICENSE`](LICENSE). Release history is in
[`CHANGELOG.md`](CHANGELOG.md).
