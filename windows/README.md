# Windows Native APK Builder

Build `arm64-v8a` Python 3.14 and PySide6 6.12.1 Android APKs/AABs on Windows 10/11 without WSL2, Hyper-V/VMware, `buildozer`, or `python-for-android`. CPython and Qt are not cross-compiled from source, so stable Android NDKs (`r27`-`r30`, verified with r28c `28.2.13676358` and latest LTS r30 `30.0.16248370`) work.

## 1. Prerequisites

- **Python 3.11+** on the host (only used to run `windows\build_apk.py`; standard library only; CI covers 3.11, 3.12, 3.13, 3.14, and 3.15)
- **JDK 17-25** (`JAVA_HOME`, `PATH`, or standard JDK install directories such as Eclipse Temurin, Microsoft OpenJDK, Zulu, or Android Studio JBR)
- **Android SDK** (`%LOCALAPPDATA%\Android\Sdk` or `ANDROID_HOME`):
  - If Android Studio is not installed, install the latest command-line tools from <https://dl.google.com/android/repository/commandlinetools-win_latest.zip>.
  - `platform-tools`
  - `platforms;android-36` (or up to `android-37` with `--compile-sdk`; AGP 9.5.3 maximum is API 37)
  - `build-tools;36.0.0` (or newer, e.g. `37.0.0`)
  - `ndk` (stable `r27`-`r30`, e.g. latest LTS `30.0.16248370`; preview/beta NDKs are not supported)
  - `cmake` + `ninja` (via Android SDK Manager or `PATH`)
- **Gradle 9.9.4** (preferred and tested; Android Gradle Plugin `9.5.3` requires at least `9.6.0`; auto-detected via `GRADLE_HOME`, `PATH`, or `C:\Gradle\gradle-*`). The builder runs `gradle --version` and rejects older releases.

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

`--icon` must be a square PNG launcher icon (512x512 recommended; validated for PNG signature and dimensions 1-4096 px). If omitted, the builder generates a deterministic 512x512 default icon so the manifest and splash screen references always resolve.

### Bundling Pure-Python Packages and PEP 738 Android Wheels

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
  --sha256 <64-hex-sha256-for-that-wheel> `
  --entry myapp.app:main `
  --icon assets\icon.png `
  --version 1.0.0 --abi arm64-v8a
```

`--extra-site-package` is explicit: there is no hidden default package. Missing packages, duplicates, or packages with native `.so`/`.pyd`/`.dll`/`.dylib` files fail with a clear error; use `--android-wheel` for compiled extensions. Remote `--android-wheel` URLs must use HTTPS; plain `http://` is rejected. Add one `--sha256` per wheel in the same order to verify downloads. Duplicate wheel filenames or library/extension collisions are rejected.

Default output path: `<project-root>\dist\<AppName>-<version>-android-<abi>-debug.apk`. `--abi` defaults to `arm64-v8a` (the only supported ABI; other values fail clearly), and `--compile-sdk` / `--target-sdk` / `--min-sdk` default to `36` / `36` / `26` (`--compile-sdk` is capped at `37`).

## 3. Release Signing and AAB

Release builds require `--keystore`, `--aab`, and `--ks-pass-env`; `--install` / `--launch` are rejected for release and AAB builds. Enter the keystore password at a secure prompt, not on the command line or in shell history:

```powershell
$secure = Read-Host "Keystore password" -AsSecureString
$bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
try {
  $env:ANDROID_KS_PASS = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
} finally {
  [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
  Remove-Variable secure, bstr
}

python windows\build_apk.py `
  --project-root C:\path\to\your-app `
  --build-dir C:\path\to\your-app\build\pyside_android_native `
  --package-name io.github.example.myapp `
  --app-name MyApp `
  --package-dir myapp `
  --entry myapp.__main__:main `
  --icon assets\icon.png `
  --keystore C:\path\to\keys\upload.jks `
  --ks-alias upload `
  --ks-pass-env ANDROID_KS_PASS `
  --aab `
  --version 2.0.0 --version-code 2000000
```

The builder reads passwords from environment variables and passes them to `jarsigner` via `-storepass:env` / `-keypass:env`, never on the command line. It writes signed AABs to a temporary file, verifies them with `jarsigner -verify -strict`, and moves them to the requested output path only on success.

> **Debug-signed AAB warning:** `--aab` without `--keystore` builds `bundleDebug` and signs it with the debug keystore. Use it for local testing only; Google Play requires a release-signed AAB.

## 4. How It Works

1. Downloads and caches official Qt for Python `6.12.1` Android wheels and Chaquopy Python `3.14.8` `arm64-v8a` runtimes once in `%LOCALAPPDATA%\PySide6AndroidNativeCache`. Core downloads use HTTPS with pinned SHA-256 verification; cached ZIP archives are checked for CRC integrity and path traversal.
2. Compiles the single C++ JNI launcher (`common/jni/py_android_main.cpp`) using NDK LLVM (`windows-x86_64`) with 16 KiB ELF page alignment (`-Wl,-z,max-page-size=16384`).
3. Scans transitive Qt `.so` dependencies, renames Python C extensions to Android-loadable `libpyext_*.so` / `libpydyn_*.so` entries, validates staged Android wheels (ELF machine, 16 KiB alignment, duplicate and collision checks), preserves `.dist-info` metadata, validates or generates the launcher PNG, generates an Android 12+ (`values-v31`) splash theme with backup disabled, and writes a pinned Gradle wrapper properties file with `distributionSha256Sum`.
4. Runs Gradle to build the APK/AAB, aligns and signs APKs with `zipalign.exe` + `apksigner.bat` (or signs AABs with `jarsigner`), and verifies each signature before writing the final output. Failed builds clean up temporary files and leave any previous output untouched.
