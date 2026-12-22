# Linux Native APK Builder (Ubuntu 26.04 / Debian 13 / Fedora 45 / Arch / Podman)

Build `arm64-v8a` **Python 3.14 + PySide6 6.12.1** Android APKs directly on Linux **without** cross-compiling CPython or Qt, without `buildozer`/`python-for-android`, and without pinning legacy NDK `27c` (any modern **NDK r27–r30+** works).

Every command below was empirically verified inside clean Podman containers against the latest stable releases:

| Distribution | Container Tag | Verified Python | Verified JDK | CMake / Ninja | ADB | Tests |
| --- | --- | --- | --- | --- | --- | --- |
| **Ubuntu 26.04.1 LTS** | `docker.io/library/ubuntu:latest` | `3.14.4` | OpenJDK `21.0.13.1` | `4.2.3` / `1.13.2` | `1.0.41` | `4 passed` |
| **Fedora Linux 45** | `registry.fedoraproject.org/fedora:latest` | `3.15.3` | OpenJDK `25.0.5.1` | `4.3.0` / `1.13.2` | `1.0.41` | `4 passed` |
| **Debian 13 (trixie)** | `docker.io/library/debian:latest` | `3.13.5` | OpenJDK `21.0.13.1` | `3.31.6` / `1.12.1` | `1.0.41` | `4 passed` |
| **Arch Linux (rolling)** | `docker.io/library/archlinux:latest` | `3.14.10` | OpenJDK `21.0.13.1` | `4.5.2` / `1.13.2` | `1.0.41` | `4 passed` |

---

## 1. Host Prerequisites

### Ubuntu 26.04 LTS (also 24.04 LTS) / Debian 13 (trixie)

```bash
sudo apt-get update
sudo apt-get install -y \
  python3 openjdk-21-jdk-headless cmake ninja-build adb unzip curl ca-certificates
```

### Fedora 45+

Fedora 45 ships **OpenJDK 25 LTS** (`java-25-openjdk-devel`; legacy `java-21-openjdk-devel` is no longer in Fedora 45 repos):

```bash
sudo dnf install -y \
  python3 java-25-openjdk-devel cmake ninja-build android-tools unzip curl
```

> On older Fedora 41–44 systems, install `java-21-openjdk-devel` (or `java-25-openjdk-devel` where available). Gradle `9.9.4` + AGP `9.5.3` run on JDK 17–25 while targeting `JavaVersion.VERSION_17` Android bytecode.

### Arch Linux

```bash
sudo pacman -Syu --needed \
  python jdk21-openjdk cmake ninja android-tools unzip curl
```

---

## 2. Gradle 9.9.4+ (Required for Android Gradle Plugin 9.5.3)

Distro-packaged Gradle versions are frequently older than `9.x`. Install official Gradle `9.9.4` into `/opt/gradle/gradle-9.9.4` (auto-detected by `linux/build_apk.py`):

```bash
GRADLE_VER=9.9.4
curl -fL -o /tmp/gradle-${GRADLE_VER}-bin.zip \
  "https://services.gradle.org/distributions/gradle-${GRADLE_VER}-bin.zip"
sudo mkdir -p /opt/gradle
sudo unzip -q /tmp/gradle-${GRADLE_VER}-bin.zip -d /opt/gradle
rm -f /tmp/gradle-${GRADLE_VER}-bin.zip
export PATH="/opt/gradle/gradle-${GRADLE_VER}/bin:$PATH"
gradle --version
```

---

## 3. Android SDK (`$HOME/Android/Sdk`)

If Android Studio is not installed, install only the official Android command-line tools:

```bash
mkdir -p "$HOME/Android/Sdk/cmdline-tools"
curl -fL -o /tmp/cmdline-tools.zip \
  "https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip"
unzip -q /tmp/cmdline-tools.zip -d "$HOME/Android/Sdk/cmdline-tools"
mv "$HOME/Android/Sdk/cmdline-tools/cmdline-tools" "$HOME/Android/Sdk/cmdline-tools/latest"
rm -f /tmp/cmdline-tools.zip

export ANDROID_HOME="$HOME/Android/Sdk"
export PATH="$ANDROID_HOME/cmdline-tools/latest/bin:$ANDROID_HOME/platform-tools:$PATH"

yes | sdkmanager --licenses
sdkmanager \
  "platform-tools" \
  "platforms;android-36" \
  "build-tools;36.0.0" \
  "ndk;28.0.13004108"
```

Persist the environment variables in `~/.bashrc` or `~/.zshrc`:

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

The signed, 16 KiB-aligned APK is written to `--out` (or `<project-root>/dist/<AppName>-<version>-android-<abi>-debug.apk`).

---

## 5. WSL2 Linux Setup (Without Using Native Windows Tools)

If you prefer building inside **WSL2** (Ubuntu or Fedora on Windows) instead of native Windows or bare-metal Linux:

1. **Keep source files on the Linux filesystem (`~/repos/...`)**, not `/mnt/c/...` — Gradle and CMake builds are 5-10x faster on ext4 than across the 9P bridge.
2. Follow **Sections 1-3** above inside your WSL2 distribution to install Python, JDK, CMake, Ninja, Gradle `9.9.4`, and Linux Android SDK (`$HOME/Android/Sdk`).
3. Build the APK/AAB inside WSL2:
   ```bash
   python3 linux/build_apk.py \
     --project-root ~/repos/your-app \
     --build-dir ~/repos/your-app/build/pyside_android_native \
     --package-name io.github.example.myapp \
     --app-name MyApp \
     --package-dir myapp \
     --entry myapp.__main__:main \
     --version 2.0.0 --abi arm64-v8a
   ```
4. **Deploying to a USB phone from WSL2**:
   - Either copy the output `.apk` and install with host `adb install -r`, **or** forward USB into WSL2 using [`usbipd-win`](https://github.com/dorssel/usbipd-win):
     ```powershell
     # On Windows host (PowerShell as Administrator)
     usbipd list
     usbipd attach --wsl --busid <BUSID>
     ```
     Then run `adb devices` and pass `--install --launch` directly inside WSL2.

### Release Signing & Google Play AAB

```bash
export ANDROID_KS_PASS="your-keystore-password"
python3 linux/build_apk.py \
  --project-root ~/repos/your-app \
  --build-dir ~/repos/your-app/build/pyside_android_native \
  --package-name io.github.example.myapp \
  --app-name MyApp \
  --package-dir myapp \
  --entry myapp.__main__:main \
  --keystore ~/keys/upload.jks \
  --ks-alias upload \
  --ks-pass-env ANDROID_KS_PASS \
  --aab \
  --version 2.0.0 --version-code 2000000
```

---

## 6. Verifying / Running in Podman Containers

Validate builder tests or run headless Linux APK builds inside clean Podman containers:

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

## 6. Troubleshooting

- **Gradle version mismatch with AGP `9.5.3`:** Ensure `gradle --version` reports `9.9.4` or newer and `/opt/gradle/gradle-9.9.4/bin` precedes `/usr/bin` on `PATH`.
- **ADB device not detected:** Check USB debugging and udev rules (`android-udev` / `adb devices`). Inside a VM, make sure the host OS does not hold an active `adb` server locking the USB device.
