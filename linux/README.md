# Linux Setup Guide

Setup and signing instructions for `linux/build_apk.py` on Ubuntu, Debian, Fedora, Arch Linux, and WSL2. See [../README.md](../README.md) for the full CLI reference, architecture, and integrity checks.

## 1. Host Packages

### Ubuntu / Debian

```bash
sudo apt-get update
sudo apt-get install -y \
  python3 openjdk-21-jdk-headless cmake ninja-build adb unzip curl ca-certificates
```

### Fedora 45+

```bash
sudo dnf install -y \
  python3 java-25-openjdk-devel cmake ninja-build android-tools unzip curl
```

*(On Fedora 41-44, install `java-21-openjdk-devel`.)*

### Arch Linux

```bash
sudo pacman -Syu --needed \
  python jdk21-openjdk cmake ninja android-tools unzip curl
```

## 2. Gradle (`9.6.0+`, `9.9.4` Recommended)

Android Gradle Plugin `9.5.3` requires Gradle `9.6.0+`. Install Gradle `9.9.4` into `/opt/gradle`:

```bash
GRADLE_VER=9.9.4
curl -fL -o /tmp/gradle-${GRADLE_VER}-bin.zip \
  "https://services.gradle.org/distributions/gradle-${GRADLE_VER}-bin.zip"
echo "b2e9488498a2495d12f499d55c9a16fc48b1961ef051d384e13276e333de9f9b  /tmp/gradle-${GRADLE_VER}-bin.zip" | sha256sum -c -
sudo mkdir -p /opt/gradle
sudo unzip -q /tmp/gradle-${GRADLE_VER}-bin.zip -d /opt/gradle
rm -f /tmp/gradle-${GRADLE_VER}-bin.zip
export PATH="/opt/gradle/gradle-${GRADLE_VER}/bin:$PATH"
gradle --version
```

## 3. Android SDK (`$HOME/Android/Sdk`)

```bash
mkdir -p "$HOME/Android/Sdk/cmdline-tools"
curl -fL -o /tmp/cmdline-tools.zip \
  "https://dl.google.com/android/repository/commandlinetools-linux_latest.zip"
unzip -q /tmp/cmdline-tools.zip -d "$HOME/Android/Sdk/cmdline-tools"
mv "$HOME/Android/Sdk/cmdline-tools/cmdline-tools" "$HOME/Android/Sdk/cmdline-tools/latest"
rm -f /tmp/cmdline-tools.zip

export ANDROID_HOME="$HOME/Android/Sdk"
export PATH="$ANDROID_HOME/cmdline-tools/latest/bin:$ANDROID_HOME/platform-tools:$PATH"

yes | sdkmanager --licenses
sdkmanager "platform-tools" "platforms;android-36" "build-tools;37.0.0" "ndk;30.0.16248370"
```

Stable NDK releases `r27`-`r30` are supported (`30.0.16248370` LTS recommended). Persist `ANDROID_HOME` and `PATH` in `~/.bashrc` or `~/.zshrc`.

## 4. Build Debug APK & Release AAB

```bash
# Debug APK (install & launch over ADB)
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

```bash
# Signed Play Store AAB (password passed via environment variable only)
read -rsp "Keystore password: " ANDROID_KS_PASS; echo
export ANDROID_KS_PASS

python3 linux/build_apk.py \
  --project-root ~/repos/your-app \
  --build-dir ~/repos/your-app/build/pyside_android_native \
  --package-name org.example.myapp \
  --app-name MyApp \
  --package-dir myapp \
  --entry myapp.__main__:main \
  --icon assets/icon.png \
  --keystore ~/keys/upload.jks \
  --ks-alias upload \
  --ks-pass-env ANDROID_KS_PASS \
  --aab \
  --version 1.0.0 --version-code 1000000
unset ANDROID_KS_PASS
```

> **Debug-signed AAB warning:** `--aab` without `--keystore` builds a debug-signed bundle for local testing only; Play Store uploads require `--keystore` and `--ks-pass-env`.

## 5. WSL2 Notes

- Keep project sources on the Linux filesystem (`~/repos/...`) instead of `/mnt/c/...` for faster Gradle/CMake I/O.
- Deploy to a USB phone using host `adb install -r` or attach USB into WSL2 with `usbipd attach --wsl --busid <BUSID>`.

## 6. Running Tests on Linux

Install `pytest` and run the test suite directly on your Linux host:

```bash
# Ubuntu / Debian
sudo apt-get install -y python3-pytest
python3 -m pytest -W error

# Fedora
sudo dnf install -y python3-pytest
python3 -m pytest -W error

# Arch Linux
sudo pacman -S --needed python-pytest
python3 -m pytest -W error
```

## 7. Troubleshooting

- **Gradle version mismatch with AGP `9.5.3`:** Make sure `gradle --version` reports at least `9.6.0` (`9.9.4` preferred and verified) and `/opt/gradle/gradle-9.9.4/bin` comes before `/usr/bin` on `PATH`. The builder validates this automatically before running Gradle.
- **ADB device not detected:** Verify USB debugging and udev rules (`android-udev` / `adb devices`). Inside a VM or WSL2, ensure the host OS is not holding an active `adb` server locking the USB interface.
- **Preview/beta NDK rejected:** Install a stable NDK (`r27`-`r30`, e.g. `30.0.16248370`) via `sdkmanager` and pass `--ndk 30.0.16248370` if multiple NDKs are installed.
