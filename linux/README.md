# Linux Native APK Builder (Ubuntu 26.04 / Debian 13 / Fedora 45 / Arch / Podman)

Build `arm64-v8a` Python 3.14 and PySide6 6.12.1 Android APKs/AABs on Linux without cross-compiling CPython or Qt, without `buildozer`/`python-for-android`, and without pinning legacy NDK `27c`. Stable Android NDK releases `r27`-`r30` work (verified with r28c `28.2.13676358` and latest LTS r30 `30.0.16248370`); preview and beta NDKs are not supported.

These commands were tested in clean Podman containers against current stable releases:

| Distribution | Container Tag | Verified Python | Verified JDK | CMake / Ninja | ADB | Tests |
| --- | --- | --- | --- | --- | --- | --- |
| **Ubuntu 26.04.1 LTS** | `docker.io/library/ubuntu:latest` | `3.14.4` | OpenJDK `21.0.13.1` | `4.2.3` / `1.13.2` | `1.0.41` | `pytest` passed |
| **Fedora Linux 45** | `registry.fedoraproject.org/fedora:latest` | `3.15.3` | OpenJDK `25.0.5.1` | `4.3.0` / `1.13.2` | `1.0.41` | `pytest` passed |
| **Debian 13 (trixie)** | `docker.io/library/debian:latest` | `3.13.5` | OpenJDK `21.0.13.1` | `3.31.6` / `1.12.1` | `1.0.41` | `pytest` passed |
| **Arch Linux (rolling)** | `docker.io/library/archlinux:latest` | `3.14.10` | OpenJDK `21.0.13.1` | `4.5.2` / `1.13.2` | `1.0.41` | `pytest` passed |

---

## 1. Host Prerequisites

### Ubuntu 26.04 LTS (also 24.04 LTS) / Debian 13 (trixie)

```bash
sudo apt-get update
sudo apt-get install -y \
  python3 openjdk-21-jdk-headless cmake ninja-build adb unzip curl ca-certificates
```

### Fedora 45+

Fedora 45 ships OpenJDK 25 LTS (`java-25-openjdk-devel`); legacy `java-21-openjdk-devel` is no longer in Fedora 45 repos:

```bash
sudo dnf install -y \
  python3 java-25-openjdk-devel cmake ninja-build android-tools unzip curl
```

> On Fedora 41-44, install `java-21-openjdk-devel` (or `java-25-openjdk-devel` where available). Gradle `9.9.4` + AGP `9.5.3` run on JDK 17-25 and target `JavaVersion.VERSION_17` Android bytecode. AGP `9.5.3` requires Gradle `9.6.0+`; the builder checks `gradle --version` and rejects older versions.

### Arch Linux

```bash
sudo pacman -Syu --needed \
  python jdk21-openjdk cmake ninja android-tools unzip curl
```

---

## 2. Gradle 9.6.0+ (9.9.4 preferred for Android Gradle Plugin 9.5.3)

Distro Gradle packages are often older than `9.x`. Android Gradle Plugin `9.5.3` requires Gradle `9.6.0+`. Install official Gradle `9.9.4` in `/opt/gradle/gradle-9.9.4`. `linux/build_apk.py` checks these in order: `/opt/gradle/gradle-9.9.4/bin/gradle`, other `default_gradle_paths` (`/usr/bin/gradle`, `/usr/local/bin/gradle`), `GRADLE_HOME`, numeric `/opt/gradle/gradle-*` roots, then `PATH`. It also runs `gradle --version` and rejects versions older than `9.6.0`:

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

---

## 3. Android SDK (`$HOME/Android/Sdk`)

Without Android Studio, install only the official Android command-line tools:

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
sdkmanager \
  "platform-tools" \
  "platforms;android-36" \
  "build-tools;37.0.0" \
  "ndk;30.0.16248370"
```

`commandlinetools-linux_latest.zip` is Google's rolling latest package; see the Android Studio command-line tools download page for a version-pinned archive. `ndk;30.0.16248370` is the latest LTS stable NDK; NDK r28c (`28.2.13676358`) is also supported.

Add the environment variables to `~/.bashrc` or `~/.zshrc`:

```bash
cat <<'EOF' >> ~/.bashrc
export ANDROID_HOME="$HOME/Android/Sdk"
export PATH="/opt/gradle/gradle-9.9.4/bin:$ANDROID_HOME/cmdline-tools/latest/bin:$ANDROID_HOME/platform-tools:$PATH"
EOF
```

---

## 4. Build and Install an APK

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
  --manifest packaging/android/AndroidManifest.xml \
  --version 1.0.0 --abi arm64-v8a \
  --install --launch
```

The builder writes the signed, 16 KiB-aligned APK to `--out` (default: `<project-root>/dist/<AppName>-<version>-android-<abi>-debug.apk`). `--abi` defaults to `arm64-v8a`, the only supported ABI; other values fail clearly. `--compile-sdk` / `--target-sdk` / `--min-sdk` default to `36` / `36` / `26` (`--compile-sdk` is capped at `37`). `--icon` must be a square PNG (512x512 recommended); the builder validates it and centers it in the Android 12+ splash safe zone, or generates a deterministic default icon if omitted. `--extra-site-package` has no implicit default, and requested packages must exist and contain no native `.so`/`.pyd`/`.dll`/`.dylib` files. Remote `--android-wheel` URLs require HTTPS and can be pinned with repeatable `--sha256` digests.

---

## 5. WSL2 Linux Setup

To build in WSL2 (Ubuntu or Fedora on Windows) instead of native Windows or bare-metal Linux:

1. Keep source files on the Linux filesystem (`~/repos/...`), not `/mnt/c/...`; Gradle and CMake build faster on ext4 than across the 9P bridge.
2. In your WSL2 distribution, follow **Sections 1-3** above to install Python, JDK, CMake, Ninja, Gradle `9.9.4`, and the Linux Android SDK (`$HOME/Android/Sdk`).
3. Build the APK/AAB in WSL2:
   ```bash
   python3 linux/build_apk.py \
     --project-root ~/repos/your-app \
     --build-dir ~/repos/your-app/build/pyside_android_native \
     --package-name io.github.example.myapp \
     --app-name MyApp \
     --package-dir myapp \
     --entry myapp.__main__:main \
     --icon assets/icon.png \
     --version 2.0.0 --abi arm64-v8a
   ```
4. **Deploy to a USB phone from WSL2:**
   - Copy the output `.apk` and install it with host `adb install -r`, or forward USB into WSL2 with [`usbipd-win`](https://github.com/dorssel/usbipd-win):
     ```powershell
     # On Windows host (PowerShell as Administrator)
     usbipd list
     usbipd attach --wsl --busid <BUSID>
     ```
     Then run `adb devices` and pass `--install --launch` in WSL2.

### Release Signing & Google Play AAB

```bash
read -rsp "Keystore password: " ANDROID_KS_PASS; echo
export ANDROID_KS_PASS

python3 linux/build_apk.py \
  --project-root ~/repos/your-app \
  --build-dir ~/repos/your-app/build/pyside_android_native \
  --package-name io.github.example.myapp \
  --app-name MyApp \
  --package-dir myapp \
  --entry myapp.__main__:main \
  --icon assets/icon.png \
  --keystore ~/keys/upload.jks \
  --ks-alias upload \
  --ks-pass-env ANDROID_KS_PASS \
  --aab \
  --version 2.0.0 --version-code 2000000
unset ANDROID_KS_PASS
```

Enter the password at a secure prompt or through CI secret storage, not on the command line or in shell history. Release builds require `--aab` and an `.aab` output path. The builder reads passwords from the environment variables named by `--ks-pass-env` / `--key-pass-env` and passes them to `jarsigner` through `-storepass:env` / `-keypass:env`, never on the command line. It writes signed AABs to a temporary file, verifies them with `jarsigner -verify -strict`, and renames them into place only on success. It rejects `--install` and `--launch` for release and AAB builds.

> **Debug-signed AAB warning:** `--aab` without `--keystore` builds `bundleDebug` and signs it with the debug keystore. Use that output for local testing only; it is not acceptable for Google Play upload. Release builds need `--keystore` with `--ks-pass-env`.

---

## 6. Running Tests in Podman Containers

Run the builder tests in clean Podman containers:

```bash
# Ubuntu latest (26.04 LTS)
podman run --rm -v "$PWD:/work:ro" docker.io/library/ubuntu:latest bash -c '
  set -e
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends \
    python3 python3-pytest openjdk-21-jdk-headless cmake ninja-build adb unzip curl ca-certificates >/dev/null
  pytest -o cache_dir=/tmp/pytest_cache /work/tests/test_builder_core.py
'

# Fedora latest (45)
podman run --rm -v "$PWD:/work:ro" registry.fedoraproject.org/fedora:latest bash -c '
  set -e
  dnf install -y -q --setopt=install_weak_deps=False \
    python3 python3-pytest java-25-openjdk-devel cmake ninja-build android-tools unzip curl
  pytest -o cache_dir=/tmp/pytest_cache /work/tests/test_builder_core.py
'

# Debian latest (13 trixie)
podman run --rm -v "$PWD:/work:ro" docker.io/library/debian:latest bash -c '
  set -e
  apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends \
    python3 python3-pytest openjdk-21-jdk-headless cmake ninja-build adb unzip curl ca-certificates >/dev/null
  pytest -o cache_dir=/tmp/pytest_cache /work/tests/test_builder_core.py
'

# Arch Linux latest (rolling)
podman run --rm -v "$PWD:/work:ro" docker.io/library/archlinux:latest bash -c '
  set -e
  pacman -Sy --noconfirm --needed python python-pytest jdk21-openjdk cmake ninja android-tools unzip curl >/dev/null
  pytest -o cache_dir=/tmp/pytest_cache /work/tests/test_builder_core.py
'
```

---

## 7. Troubleshooting

- **Gradle version mismatch with AGP `9.5.3`:** Make sure `gradle --version` reports at least `9.6.0` (9.9.4 preferred and verified) and `/opt/gradle/gradle-9.9.4/bin` comes before `/usr/bin` on `PATH`. The builder checks this automatically.
- **ADB device not detected:** Check USB debugging and udev rules (`android-udev` / `adb devices`). In a VM, make sure the host OS is not holding an active `adb` server that locks the USB device.
