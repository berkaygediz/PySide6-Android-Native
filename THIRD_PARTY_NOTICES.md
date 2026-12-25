# Third-Party Notices

PySide6-Android-Native is licensed under the Apache License 2.0 (see
[`LICENSE`](LICENSE)). It is a build/packaging tool; it does not include the
binaries listed below in this repository. Builds download or use these
components from the host toolchain and bundle them into generated Android
artifacts, so **you are responsible for reviewing and complying with the
licenses of the exact versions you distribute**.

This summary is informational, not legal advice. Always consult the upstream
license files, notices, and source offers for the versions you ship.

## Components downloaded or bundled during a build

| Component | Typical source | License / terms (verify upstream) |
| --- | --- | --- |
| **PySide6 (Qt for Python)** | Official Qt for Python `pyside6` Android wheel | LGPL-3.0 / GPL-3.0 / commercial Qt license options |
| **Shiboken6** | Official Qt for Python `shiboken6` Android wheel | LGPL-3.0 / GPL-3.0 / commercial Qt license options |
| **Qt 6 libraries, plugins, and Android JAR bridges** | Bundled inside the PySide6 Android wheel | LGPL-3.0 / GPL-3.0 / commercial Qt license options |
| **CPython 3.14 runtime and standard library** | Chaquopy `target-3.14.8-0-*.zip` and `target-3.14.8-0-stdlib.zip` from Maven Central | Python Software Foundation License 2.0 and bundled third-party licenses |
| **Chaquopy runtime packaging** | Chaquopy Maven Central artifacts | Chaquopy project MIT License; archive also contains CPython/OpenSSL/SQLite and other components under their own licenses |
| **OpenSSL / SQLite / Python C extension dependencies** | Bundled in the Chaquopy runtime archive | Apache-2.0 (OpenSSL), public domain (SQLite), and other upstream terms |
| **Android Gradle Plugin / Gradle** | Host Gradle/Android SDK toolchain | Apache-2.0 (Gradle and AGP); Android SDK/NDK terms for SDK components |
| **Android SDK / NDK / command-line tools** | Host Android SDK installation | Android Software Development Kit License Agreement; portions under Apache-2.0 and other open-source licenses |
| **JDK (for example OpenJDK/Temurin)** | Host JDK installation | GPL-2.0 with Classpath Exception or vendor terms |
| **Third-party Python packages you add** | `--extra-site-package`, `--android-wheel` | The license of each package and its native dependencies (for example BSD, MIT, Apache-2.0, LGPL, GPL) |

## Qt / LGPL compliance notes

Qt for Python (PySide6/Shiboken6) and Qt libraries are available under
commercial Qt terms or copyleft licenses including LGPL-3.0. If you distribute
an app built with LGPL components, typical obligations include:

- providing the applicable license texts and notices to recipients;
- allowing recipients to replace/relink the LGPL-covered libraries as required
  by the license;
- providing corresponding source or a valid written source offer where the
  license requires it;
- not imposing terms that forbid reverse engineering or replacement of the
  LGPL-covered libraries.

If you cannot or do not want to comply with LGPL obligations, obtain an
appropriate commercial Qt license. Consult qualified counsel for your
situation. This project does not grant any Qt or third-party license rights
beyond its own Apache-2.0 license.

## Your application and dependencies

- Your application source and any `--extra-site-package` or `--android-wheel`
  files remain under their own licenses; the builder copies them into the
  generated APK/AAB.
- Bundled wheels may contain native libraries and test data with additional
  notices. Check each package's `.dist-info` metadata and license files, and
  include required notices in your app or distribution.
- Android, Google Play, and Qt trademark rules may also apply to your app name,
  icon, and store listing.

## Generated launcher icon

When `--icon` is omitted, the builder generates a simple deterministic PNG
using only the Python standard library. It is original to this project and
may be used under the same Apache-2.0 license as the builder. Icons you supply
with `--icon` remain subject to your own rights and licenses.
