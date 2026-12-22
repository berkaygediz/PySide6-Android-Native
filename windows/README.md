# Windows Native APK Builder

Build `arm64-v8a` **Python 3.14 + PySide6 6.12.1** Android APKs directly on Windows 10/11 without WSL2, Hyper-V/VMware, `buildozer`, or `python-for-android`. Any modern Android NDK (**r27–r30+**) works because CPython and Qt are never cross-compiled from source.

## 1. Prerequisites

- **Python 3.11+** on the host (only used to run `windows\build_apk.py`; standard library only)
- **JDK 17+** (`JAVA_HOME` set, e.g. Eclipse Temurin 17/21)
- **Android SDK** (`%LOCALAPPDATA%\Android\Sdk` or `ANDROID_HOME`):
  - `platform-tools`
  - `platforms;android-36`
  - `build-tools;36.0.0` (or newer)
  - `ndk` (any version `r27`–`r30+`)
  - `cmake` + `ninja` (via Android SDK Manager or `PATH`)
- **Gradle 9.9.4+** (`gradle.bat` on `PATH` or `C:\Gradle\gradle-9.9.4\bin\gradle.bat`) for Android Gradle Plugin `9.5.3`

## 2. Quick Example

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
  --manifest packaging\android\AndroidManifest.xml `
  --version 1.0.0 --abi arm64-v8a `
  --install --launch
```

### Bundling Pure-Python & PEP 738 Compiled Android Wheels

```powershell
python windows\build_apk.py `
  --project-root C:\path\to\your-app\src `
  --build-dir C:\path\to\your-app\build\pyside_android_native `
  --package-name org.example.myapp `
  --app-name MyApp `
  --package-dir myapp `
  --extra-site-package openpyxl `
  --extra-site-package pyqtgraph `
  --android-wheel https://files.pythonhosted.org/.../numpy-...-cp314-cp314-android_24_arm64_v8a.whl `
  --entry myapp.app:main `
  --version 1.0.0 --abi arm64-v8a
```

Default output path: `<project-root>\dist\<AppName>-<version>-android-<abi>-debug.apk`.

## 3. How It Works

1. Downloads and caches official Qt for Python `6.12.1` Android wheels and Chaquopy Python `3.14.8` `arm64-v8a` runtimes once in `%LOCALAPPDATA%\PySide6AndroidNativeCache`.
2. Compiles only the tiny C++ JNI launcher (`common/jni/py_android_main.cpp`) using NDK LLVM (`windows-x86_64`) with 16 KiB ELF page alignment (`-Wl,-z,max-page-size=16384`).
3. Scans transitive Qt `.so` dependencies, renames Python C extensions to Android-loadable `libpyext_*.so` / `libpydyn_*.so` entries, generates an Android 12+ (`values-v31`) ring-free splash theme, and signs a 16 KiB-aligned APK via Gradle + `zipalign.exe` + `apksigner.bat`.
