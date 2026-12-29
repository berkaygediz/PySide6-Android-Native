# Windows Setup Guide

Setup and signing instructions for `windows\build_apk.py` on Windows 10/11 (no WSL2 or VM required). See [../README.md](../README.md) for the full CLI reference, architecture, and integrity checks.

## 1. Prerequisites

- **Python 3.11+** on the host (standard library only).
- **JDK 17-25** (`JAVA_HOME`, `PATH`, or standard install roots such as Eclipse Temurin or Android Studio JBR).
- **Android SDK** (`%LOCALAPPDATA%\Android\Sdk` or `ANDROID_HOME`):
  - Command-line tools: <https://dl.google.com/android/repository/commandlinetools-win_latest.zip>
  - Packages: `platform-tools`, `platforms;android-36`, `build-tools;37.0.0` (`36.0.0+`), `cmake`, `ninja`, and a stable NDK (`r27`-`r30`, e.g. `30.0.16248370`).
- **Gradle `9.9.4`** (`9.6.0+` required by Android Gradle Plugin `9.5.3`; discovered via `GRADLE_HOME`, `PATH`, or `C:\Gradle\gradle-*`).

## 2. Build a Debug APK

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

Pass `--extra-site-package <pkg>` for pure-Python dependencies and `--android-wheel <url-or-path> --sha256 <hex>` for compiled PEP 738 Android wheels.

## 3. Release Signing & Play Store AAB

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
  --package-name org.example.myapp `
  --app-name MyApp `
  --package-dir myapp `
  --entry myapp.__main__:main `
  --icon assets\icon.png `
  --keystore C:\path\to\keys\upload.jks `
  --ks-alias upload `
  --ks-pass-env ANDROID_KS_PASS `
  --aab `
  --version 1.0.0 --version-code 1000000
```

Passwords are read from the environment variable named by `--ks-pass-env` / `--key-pass-env` and passed to `jarsigner` via `-storepass:env` / `-keypass:env`, never on the command line. Signed AABs are verified with `jarsigner -verify -strict` before moving into place.

> **Debug-signed AAB warning:** `--aab` without `--keystore` builds `bundleDebug` and signs it with the debug keystore. Use it for local testing only; Google Play requires a release-signed AAB.

## 4. How It Works

1. Downloads and caches official Qt for Python `6.12.1` Android wheels and Chaquopy Python `3.14` `arm64-v8a` runtimes once in `%LOCALAPPDATA%\PySide6AndroidNativeCache`. Core downloads use HTTPS with pinned SHA-256 verification; cached ZIP archives are checked for CRC integrity and path traversal.
2. Compiles the single C++ JNI launcher (`common/jni/py_android_main.cpp`) using NDK LLVM (`windows-x86_64`) with 16 KiB ELF page alignment (`-Wl,-z,max-page-size=16384`).
3. Scans transitive Qt `.so` dependencies, renames Python C extensions to Android-loadable `libpyext_*.so` / `libpydyn_*.so` entries, validates staged Android wheels (ELF machine, 16 KiB alignment, duplicate and collision checks), preserves `.dist-info` metadata, validates or generates the launcher PNG, generates an Android 12+ (`values-v31`) splash theme with backup disabled, and writes a pinned Gradle wrapper properties file with `distributionSha256Sum`.
4. Runs Gradle to build the APK/AAB, aligns and signs APKs with `zipalign.exe` + `apksigner.bat` (or signs AABs with `jarsigner`), and verifies each signature before writing the final output. Failed builds clean up temporary files and leave any previous output untouched.
