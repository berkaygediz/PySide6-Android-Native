# Security Policy

## Supported versions

Security fixes cover the latest 2.x release line of PySide6-Android-Native.

## Reporting a vulnerability

Do not open a public issue for a security vulnerability. Use GitHub's private
vulnerability reporting on the repository (Security > Report a vulnerability) or
contact the maintainers privately through GitHub.

Include the affected builder and version, host platform, Android SDK and NDK
versions, a minimal reproduction, and potential impact. We will acknowledge the
report and coordinate a fix and disclosure timeline with you. Do not include real
keystores, signing passwords, device serials, or private application code in
reports.

## Threat model

### Assets

- Host build machine, active Python environment, and user project files.
- Release keystore files, signing passwords, and resulting APK/AAB outputs
  (including Play Store upload keys).
- Downloaded toolchains, Android wheels, Chaquopy runtimes, and Python
  packages used in the APK/AAB.
- The end-user Android device, app data, and files received via Android
  Intents/deep links.

### Trust boundaries and attacker-controlled inputs

1. **Command-line arguments and project paths.** The builder validates package
   names, app names, library names, activity classes, version strings, ABI/SDK
   levels, and package directories before use. Paths must stay under the
   project root where required. Custom manifests are parsed as XML, not
   interpolated as raw text.
2. **Network downloads.** Core PySide6/Shiboken6/Chaquopy downloads use HTTPS
   and pinned SHA-256 digests. The builder verifies them after download and
   before reuse, and discards and re-downloads corrupt caches. Remote
   `--android-wheel` URLs must use HTTPS and can be pinned with `--sha256`;
   plain `http://` URLs are rejected. This assumes the pinned hashes and the
   host's CA trust store are trustworthy.
3. **Archives and wheels.** The builder CRC-checks ZIP-family artifacts and
   rejects ZIP member paths that are absolute, contain a backslash or NUL, or
   contain `..`. Chaquopy extraction unpacks only expected prefixes into a
   resolved destination directory. Staged Android wheels are checked for ELF
   machine type and 16 KiB segment alignment; duplicate package paths, library
   basenames, and extension mappings are rejected; unsupported native files in
   `--extra-site-package` fail the build. Bundled archive content can still
   contain malicious Python code.
4. **Signing secrets.** The builder reads passwords from the environment
   variables named by `--ks-pass-env`/`--key-pass-env` and passes them to
   `jarsigner`/`apksigner` through environment-based options (`-storepass:env`,
   `-keypass:env`, `--ks-pass env:...`), not command-line arguments. Use a secure
   prompt or CI secret store instead of shell history. Debug keystores are not
   suitable for release signing.
5. **Generated package outputs.** The builder writes APK/AAB outputs to temporary
   files, verifies them (`apksigner verify` + `zipalign -c -P 16 4`, or
   `jarsigner -verify -strict` for AABs), and renames them into place only on
   success. It cleans up temporary files on failure. A debug-signed AAB is a
   testing artifact and should not be published.
6. **On-device runtime.** The generated Java/Python bootstrap validates native
   library names from bundle metadata, limits ZIP entry names and sizes, blocks
   ZIP traversal when unpacking assets, limits opened content URI sizes,
   sanitizes display names, and disables Android backup. Your Python code still
   processes app data exposed through Intents/URIs.

### Out of scope / residual risk

- A compromised or malicious host machine, JDK, Gradle, Android SDK/NDK, or
  Python interpreter can subvert any build.
- Pinned hashes and the host trust store mitigate upstream compromise of
  Qt/Chaquopy/Maven/Google infrastructure only to that extent; verify hashes
  independently if your threat model requires it.
- The build trusts third-party wheels or packages you pass without `--sha256`
  or review. Native libraries run in your app process, and Python packages can
  execute arbitrary code at build time or runtime.
- Custom `AndroidManifest.xml` files and application Python code are trusted
  project inputs; review them as you would source code.
- Physical device compromise, rooted devices, malicious ADB/emulator tooling,
  and Android OS/WebView vulnerabilities are outside this builder's scope.
- This tool does not replace your own security review, license compliance, or
  Google Play policy compliance.
