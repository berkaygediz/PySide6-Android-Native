"""Cross-platform core builder for native PySide6 6.12.1 + Python 3.14 Android APKs."""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path


def _load_package_version() -> str:
    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    if pyproject.is_file():
        import tomllib

        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        ver = data.get("project", {}).get("version")
        if isinstance(ver, str) and ver.strip():
            return ver.strip()
    from importlib.metadata import PackageNotFoundError
    from importlib.metadata import version as dist_version

    try:
        return dist_version("pyside6-android-native")
    except PackageNotFoundError:
        return "0.0.0"


__version__ = _load_package_version()

PYSIDE_VERSION = "6.12.1"
AGP_VERSION = "9.5.3"
MIN_GRADLE_VERSION = (9, 6, 0)
MIN_GRADLE_VERSION_TEXT = "9.6.0"
PREFERRED_GRADLE_VERSION = "9.9.4"
GRADLE_DISTRIBUTION_SHA256 = (
    "b2e9488498a2495d12f499d55c9a16fc48b1961ef051d384e13276e333de9f9b"
)
MAX_COMPILE_SDK = 37

PYSIDE_WHEEL_URL = (
    "https://download.qt.io/official_releases/QtForPython/pyside6/"
    "pyside6-6.12.1-6.12.1-cp310-abi3-android_aarch64.whl"
)
SHIBOKEN_WHEEL_URL = (
    "https://download.qt.io/official_releases/QtForPython/shiboken6/"
    "shiboken6-6.12.1-6.12.1-cp310-abi3-android_aarch64.whl"
)
# SHA-256 digests from the official Qt for Python release .sha256 files:
# https://download.qt.io/official_releases/QtForPython/pyside6/
# https://download.qt.io/official_releases/QtForPython/shiboken6/
PYSIDE_WHEEL_SHA256 = (
    "c6bc0410f327d26508e5ed906ae73b5d0bd665824237a79e7e83eff9da20dae5"
)
SHIBOKEN_WHEEL_SHA256 = (
    "4ebb902c62b73b24785f250b307130061b33af685c461a9c087f170af1c29fce"
)
PYSIDE_WHEEL_X86_64_SHA256 = (
    "2cb2d808a7c9de5dfe265b569201734ae2ecb7da247f68fb502ef37da7a3daa1"
)
SHIBOKEN_WHEEL_X86_64_SHA256 = (
    "203c7cddf05cf5fbd6605140269b159a9344c0e6a178fa0b95fcb8c4247bfc77"
)
OFFICIAL_WHEEL_SHA256 = {
    "pyside6-6.12.1-6.12.1-cp310-abi3-android_aarch64.whl": PYSIDE_WHEEL_SHA256,
    "shiboken6-6.12.1-6.12.1-cp310-abi3-android_aarch64.whl": SHIBOKEN_WHEEL_SHA256,
    "pyside6-6.12.1-6.12.1-cp310-abi3-android_x86_64.whl": PYSIDE_WHEEL_X86_64_SHA256,
    "shiboken6-6.12.1-6.12.1-cp310-abi3-android_x86_64.whl": SHIBOKEN_WHEEL_X86_64_SHA256,
}
CHAQUOPY_TARGET_URL = (
    "https://repo1.maven.org/maven2/com/chaquo/python/target/3.14.8-0/"
    "target-3.14.8-0-arm64-v8a.zip"
)
CHAQUOPY_STDLIB_URL = (
    "https://repo1.maven.org/maven2/com/chaquo/python/target/3.14.8-0/"
    "target-3.14.8-0-stdlib.zip"
)
CHAQUOPY_STDLIB_NAME = "target-3.14.8-0-stdlib.zip"
# SHA-256 digests computed from the official Maven Central artifacts after
# matching their published .sha1 checksums.
CHAQUOPY_TARGET_SHA256 = (
    "13e1b17b2bd52983e13bf830a47317109f51a00ed23ecd91e8bc7d007c3f9033"
)
CHAQUOPY_STDLIB_SHA256 = (
    "ee75692740405f62f4d0ca54e3838d17cf663b76d7f617edaf392d7f0afe1faf"
)

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_ICON_DIMENSION = 4096
DEFAULT_ICON_SIZE = 512
_BUILDER_VERSION_SENTINEL = "__PYSIDE6_ANDROID_NATIVE_BUILDER_VERSION__"
_NATIVE_SITE_SUFFIXES = {".so", ".pyd", ".dll", ".dylib"}

ANDROID_NS = "http://schemas.android.com/apk/res/android"
ET.register_namespace("android", ANDROID_NS)

SIGNING_KS_PASS_ENV = "PYSIDE_ANDROID_KS_PASS"
SIGNING_KEY_PASS_ENV = "PYSIDE_ANDROID_KEY_PASS"

FIXED_ZIP_DATE_TIME = (1980, 1, 1, 0, 0, 0)

ANDROID_BACKUP_DOMAINS = (
    "root",
    "file",
    "database",
    "sharedpref",
    "external",
    "device_root",
    "device_file",
    "device_database",
    "device_sharedpref",
)


def _android_attr(name: str) -> str:
    return f"{{{ANDROID_NS}}}{name}"


@dataclass(frozen=True)
class AbiSpec:
    """Prebuilt runtime and ELF metadata for one supported Android ABI."""

    abi: str
    qt_lib_suffix: str
    chaquopy_target_name: str
    chaquopy_target_url: str
    pyside_wheel_name: str
    pyside_wheel_url: str
    pyside_wheel_sha256: str
    shiboken_wheel_name: str
    shiboken_wheel_url: str
    shiboken_wheel_sha256: str
    chaquopy_target_sha256: str
    llvm_lib_triplet: str
    elf_machine: int


SUPPORTED_ABI_SPECS: dict[str, AbiSpec] = {
    "arm64-v8a": AbiSpec(
        abi="arm64-v8a",
        qt_lib_suffix="arm64-v8a",
        chaquopy_target_name="target-3.14.8-0-arm64-v8a.zip",
        chaquopy_target_url=CHAQUOPY_TARGET_URL,
        pyside_wheel_name="pyside6-6.12.1-6.12.1-cp310-abi3-android_aarch64.whl",
        pyside_wheel_url=PYSIDE_WHEEL_URL,
        pyside_wheel_sha256=PYSIDE_WHEEL_SHA256,
        shiboken_wheel_name="shiboken6-6.12.1-6.12.1-cp310-abi3-android_aarch64.whl",
        shiboken_wheel_url=SHIBOKEN_WHEEL_URL,
        shiboken_wheel_sha256=SHIBOKEN_WHEEL_SHA256,
        chaquopy_target_sha256=CHAQUOPY_TARGET_SHA256,
        llvm_lib_triplet="aarch64-linux-android",
        elf_machine=183,
    ),
}
SUPPORTED_ABIS = tuple(SUPPORTED_ABI_SPECS)


def get_abi_spec(abi: str) -> AbiSpec:
    """Return metadata for a supported ABI or fail with a clear error."""
    spec = SUPPORTED_ABI_SPECS.get(abi)
    if spec is None:
        raise ValueError(
            f"Unsupported ABI {abi!r}; supported ABIs: {', '.join(SUPPORTED_ABIS)}"
        )
    return spec


def validate_abi(abi: str) -> str:
    """Validate and return the canonical ABI tag."""
    return get_abi_spec(abi).abi


ROOT_QT_LIB_BASES = (
    "Qt6Core",
    "Qt6Gui",
    "Qt6Widgets",
    "Qt6Svg",
    "Qt6SvgWidgets",
    "Qt6PrintSupport",
    "Qt6Network",
    "Qt6OpenGL",
    "Qt6OpenGLWidgets",
)


def root_qt_libs(abi: str = "arm64-v8a") -> tuple[str, ...]:
    suffix = get_abi_spec(abi).qt_lib_suffix
    return tuple(f"lib{base}_{suffix}.so" for base in ROOT_QT_LIB_BASES)


ROOT_QT_LIBS = root_qt_libs("arm64-v8a")

QT_PLUGIN_TEMPLATES = (
    "PySide6/Qt/plugins/platforms/libplugins_platforms_qtforandroid_{abi}.so",
    "PySide6/Qt/plugins/styles/libplugins_styles_qandroidstyle_{abi}.so",
    "PySide6/Qt/plugins/iconengines/libplugins_iconengines_qsvgicon_{abi}.so",
    "PySide6/Qt/plugins/imageformats/libplugins_imageformats_qjpeg_{abi}.so",
    "PySide6/Qt/plugins/imageformats/libplugins_imageformats_qgif_{abi}.so",
    "PySide6/Qt/plugins/imageformats/libplugins_imageformats_qsvg_{abi}.so",
    "PySide6/Qt/plugins/imageformats/libplugins_imageformats_qwebp_{abi}.so",
    "PySide6/Qt/plugins/tls/libplugins_tls_qcertonlybackend_{abi}.so",
    "PySide6/Qt/plugins/networkinformation/libplugins_networkinformation_qandroidnetworkinformation_{abi}.so",
)


def qt_plugins(abi: str = "arm64-v8a") -> tuple[str, ...]:
    suffix = get_abi_spec(abi).qt_lib_suffix
    return tuple(template.format(abi=suffix) for template in QT_PLUGIN_TEMPLATES)


QT_PLUGINS = qt_plugins("arm64-v8a")

QT_JARS = (
    "PySide6/jar/Qt6Android.jar",
    "PySide6/jar/Qt6AndroidBindings.jar",
    "PySide6/jar/Qt6AndroidNetwork.jar",
    "PySide6/jar/Qt6AndroidNetworkInformationBackend.jar",
)

PYSIDE_EXTENSION_MODULES = (
    ("shiboken6.Shiboken", "shiboken6/Shiboken.abi3.so"),
    ("PySide6.QtCore", "PySide6/QtCore.abi3.so"),
    ("PySide6.QtGui", "PySide6/QtGui.abi3.so"),
    ("PySide6.QtWidgets", "PySide6/QtWidgets.abi3.so"),
    ("PySide6.QtSvg", "PySide6/QtSvg.abi3.so"),
    ("PySide6.QtSvgWidgets", "PySide6/QtSvgWidgets.abi3.so"),
    ("PySide6.QtPrintSupport", "PySide6/QtPrintSupport.abi3.so"),
    ("PySide6.QtNetwork", "PySide6/QtNetwork.abi3.so"),
    ("PySide6.QtOpenGL", "PySide6/QtOpenGL.abi3.so"),
    ("PySide6.QtOpenGLWidgets", "PySide6/QtOpenGLWidgets.abi3.so"),
)

JAVA_KEYWORDS = frozenset(
    """
    abstract assert boolean break byte case catch char class const continue default
    do double else enum extends final finally float for goto if implements import
    instanceof int interface long native new package private protected public return
    short static strictfp super switch synchronized this throw throws transient try
    void volatile while true false null _
    """.split()  # noqa: SIM905
)

PACKAGE_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+$")
APP_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._+()&\-]{0,63}$")
LIB_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")
ACTIVITY_CLASS_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,99}$")
VERSION_NAME_RE = re.compile(
    r"^[0-9]+(?:\.[0-9]+){0,3}(?:[-+][A-Za-z0-9][A-Za-z0-9.-]{0,31})?$"
)
ENTRY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]*:[A-Za-z_][A-Za-z0-9_]*$")
KS_ALIAS_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
GRADLE_VERSION_RE = re.compile(r"^[A-Za-z0-9._+-]{1,64}$")

_ELF_SO_RE = re.compile(rb"lib[A-Za-z0-9_.+-]+\.so(?:\.[0-9]+)?")
_ZIP_ARTIFACT_SUFFIXES = {".zip", ".whl", ".jar"}


@dataclass(frozen=True)
class HostSpec:
    """Host OS-specific SDK/NDK binary names and prebuilt host triplet."""

    name: str
    llvm_host: str
    exe_suffix: str
    apksigner_name: str
    gradle_name: str
    default_sdk_paths: tuple[Path, ...]
    default_gradle_paths: tuple[Path, ...]
    default_cache_dir: Path
    default_gradle_roots: tuple[Path, ...] = ()
    default_jdk_paths: tuple[Path, ...] = ()
    default_jdk_roots: tuple[Path, ...] = ()


@dataclass(frozen=True)
class AppSpec:
    """Application metadata for Android APK packaging."""

    project_root: Path
    package_name: str
    app_name: str
    lib_name: str
    activity_class: str
    package_dirs: tuple[str, ...]
    entry: str
    icon_path: Path | None
    manifest_path: Path | None
    extra_site_packages: tuple[str, ...] = ()
    android_wheels: tuple[str, ...] = ()
    android_wheel_sha256: tuple[str, ...] = ()
    version_name: str = "1.0.0"
    version_code: int = 1
    compile_sdk: int = 36
    target_sdk: int = 36
    min_sdk: int = 26


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_sha256_digest(value: str) -> str:
    """Validate and normalize a 64-character hexadecimal SHA-256 digest."""
    if not isinstance(value, str):
        raise ValueError("SHA-256 digest must be a string")  # noqa: TRY004
    digest = value.strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("SHA-256 digest must be a 64-character hexadecimal string")
    return digest


def validate_zip_member_path(name: str, *, label: str = "ZIP archive") -> str:
    """Reject absolute, backslash, NUL, or traversal ZIP member paths."""
    if not isinstance(name, str) or not name:
        raise ValueError(f"Unsafe empty ZIP member path in {label}")
    if "\x00" in name or "\\" in name:
        raise ValueError(f"Unsafe ZIP member path in {label}: {name!r}")
    if name.startswith("/") or re.match(r"^[A-Za-z]:", name):
        raise ValueError(f"Unsafe absolute ZIP member path in {label}: {name!r}")
    if any(part == ".." for part in name.split("/")):
        raise ValueError(f"Unsafe ZIP path traversal member in {label}: {name!r}")
    return name


def extract_zip_members(
    zf: zipfile.ZipFile,
    dest_dir: Path,
    prefixes: tuple[str, ...],
    *,
    label: str = "ZIP archive",
) -> None:
    """Safely extract only selected ZIP entries after traversal validation."""
    dest_root = dest_dir.resolve()
    dest_dir.mkdir(parents=True, exist_ok=True)
    for info in zf.infolist():
        arc = validate_zip_member_path(info.filename, label=label)
        if not arc.startswith(prefixes):
            continue
        if ((info.external_attr >> 16) & 0o170000) == 0o120000:
            raise ValueError(f"Symlink ZIP member not allowed in {label}: {arc!r}")
        target = (dest_dir / arc).resolve()
        try:
            target.relative_to(dest_root)
        except ValueError:
            raise ValueError(
                f"ZIP member escapes extraction directory in {label}: {arc!r}"
            ) from None
        if info.is_dir() or arc.endswith("/"):
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(info) as src, target.open("wb") as dst:
            shutil.copyfileobj(src, dst, length=1024 * 1024)


def validate_png_bytes(blob: bytes, *, label: str = "Launcher icon") -> tuple[int, int]:
    """Validate PNG signature and IHDR dimensions for a square launcher icon."""
    if len(blob) < 33:
        raise ValueError(f"{label}: truncated PNG header")
    if blob[:8] != PNG_SIGNATURE:
        raise ValueError(f"{label}: invalid PNG signature")
    if struct.unpack_from(">I", blob, 8)[0] != 13 or blob[12:16] != b"IHDR":
        raise ValueError(f"{label}: PNG must start with an IHDR chunk")
    width, height = struct.unpack_from(">II", blob, 16)
    if width < 1 or height < 1:
        raise ValueError(f"{label}: PNG dimensions must be positive, got {width}x{height}")
    if width > MAX_ICON_DIMENSION or height > MAX_ICON_DIMENSION:
        raise ValueError(
            f"{label}: PNG dimensions {width}x{height} exceed maximum "
            f"{MAX_ICON_DIMENSION}x{MAX_ICON_DIMENSION}"
        )
    if width != height:
        raise ValueError(f"{label}: launcher icon must be square, got {width}x{height}")
    return width, height


def validate_png_icon(path: Path) -> tuple[int, int]:
    """Validate an existing icon file as a square PNG within size limits."""
    if not path.is_file():
        raise FileNotFoundError(f"Launcher icon not found: {path}")
    with path.open("rb") as handle:
        header = handle.read(33)
    return validate_png_bytes(header, label=f"Launcher icon {path}")


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(kind + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)


def generate_default_icon_png(size: int = DEFAULT_ICON_SIZE) -> bytes:
    """Generate a deterministic square RGBA launcher icon when --icon is omitted."""
    if size < 16 or size > MAX_ICON_DIMENSION:
        raise ValueError(f"Default icon size must be between 16 and {MAX_ICON_DIMENSION}")
    radius = size * 0.18
    raw = bytearray()
    for y in range(size):
        row = bytearray(size * 4)
        for x in range(size):
            dx = max(radius - x, 0.0, x - (size - 1 - radius))
            dy = max(radius - y, 0.0, y - (size - 1 - radius))
            if dx > 0 and dy > 0 and dx * dx + dy * dy > radius * radius:
                continue
            t = (x + y) / (2 * (size - 1))
            offset = x * 4
            row[offset] = int(20 + 25 * t)
            row[offset + 1] = int(96 + 84 * (1.0 - t))
            row[offset + 2] = int(180 + 60 * t)
            row[offset + 3] = 255
        raw.append(0)
        raw.extend(row)
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (
        PNG_SIGNATURE
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + _png_chunk(b"IEND", b"")
    )


def validate_cached_artifact(
    path: Path,
    *,
    expected_sha256: str | None = None,
    artifact_name: str | None = None,
) -> None:
    """Validate a cached/downloaded artifact, including ZIP CRC integrity."""
    if not path.is_file():
        raise ValueError(f"Artifact does not exist: {path}")
    if path.stat().st_size <= 0:
        raise ValueError(f"Artifact is empty: {path}")
    name = artifact_name if artifact_name is not None else path.name
    if expected_sha256 is not None:
        expected = validate_sha256_digest(expected_sha256)
        actual = _file_sha256(path)
        if not hmac.compare_digest(actual, expected):
            raise ValueError(
                f"SHA-256 mismatch for {name}: expected {expected}, got {actual}"
            )
    if Path(name).suffix.lower() in _ZIP_ARTIFACT_SUFFIXES:
        if not zipfile.is_zipfile(path):
            raise ValueError(f"Artifact is not a valid ZIP archive: {name}")
        try:
            with zipfile.ZipFile(path) as zf:
                for member in zf.namelist():
                    validate_zip_member_path(member, label=name)
                bad_member = zf.testzip()
                if bad_member is not None:
                    raise ValueError(f"Corrupt ZIP member in {name}: {bad_member}")
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f"Invalid ZIP archive {name}: {exc}") from exc


def ensure_cached_file(
    cache_dir: Path,
    filename: str,
    url: str,
    *,
    sha256: str | None = None,
    timeout: float = 60.0,
    retries: int = 3,
    retry_delay: float = 1.0,
) -> Path:
    """Download and cache an artifact with timeout, retries, and integrity checks."""
    if retries < 1:
        raise ValueError("retries must be >= 1")
    if timeout <= 0:
        raise ValueError("timeout must be > 0")
    if not filename or Path(filename).name != filename or filename in {".", ".."}:
        raise ValueError("filename must be a simple file name")
    parsed_url = urllib.parse.urlparse(url)
    if parsed_url.scheme.lower() != "https":
        raise ValueError(f"Refusing non-HTTPS download URL: {url}")
    cache_dir.mkdir(parents=True, exist_ok=True)
    dest = cache_dir / filename
    if dest.is_file():
        try:
            validate_cached_artifact(dest, expected_sha256=sha256, artifact_name=filename)
            return dest
        except ValueError as exc:
            print(f"[cache] Discarding invalid cached {filename}: {exc}")
            dest.unlink(missing_ok=True)

    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        tmp = dest.with_suffix(dest.suffix + ".part")
        tmp.unlink(missing_ok=True)
        print(f"[cache] Downloading {filename} (attempt {attempt}/{retries}) ...")
        try:
            request = urllib.request.Request(
                url, headers={"User-Agent": f"PySide6-Android-Native/{__version__}"}
            )
            with (
                urllib.request.urlopen(request, timeout=timeout) as response,
                tmp.open("wb") as handle,
            ):
                shutil.copyfileobj(response, handle, length=1024 * 1024)
            validate_cached_artifact(tmp, expected_sha256=sha256, artifact_name=filename)
            tmp.replace(dest)
            return dest
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            tmp.unlink(missing_ok=True)
            if attempt < retries and retry_delay > 0:
                time.sleep(min(retry_delay * (2 ** (attempt - 1)), 10.0))
    raise RuntimeError(
        f"Failed to download valid {filename} from {url} after {retries} attempt(s): {last_error}"
    ) from last_error


def validate_package_name(value: str) -> None:
    if not isinstance(value, str) or len(value) > 255 or not PACKAGE_NAME_RE.fullmatch(value):
        raise ValueError(
            f"Invalid Android package name {value!r}; expected dot-separated Java identifiers "
            "such as org.example.app."
        )
    for segment in value.split("."):
        if segment in JAVA_KEYWORDS:
            raise ValueError(f"Invalid Android package name {value!r}: {segment!r} is a Java keyword.")


def validate_app_name(value: str) -> None:
    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or not APP_NAME_RE.fullmatch(value)
    ):
        raise ValueError(
            f"Invalid app name {value!r}; expected 1-64 printable ASCII characters from "
            "letters, digits, spaces, and ._+()&-."
        )


def validate_lib_name(value: str) -> None:
    if not isinstance(value, str) or not LIB_NAME_RE.fullmatch(value):
        raise ValueError(
            f"Invalid native library base name {value!r}; expected a Java/C identifier "
            "starting with a letter, made of letters, digits, or underscores (max 64)."
        )


def validate_activity_class(value: str) -> None:
    if (
        not isinstance(value, str)
        or value in JAVA_KEYWORDS
        or not ACTIVITY_CLASS_RE.fullmatch(value)
    ):
        raise ValueError(
            f"Invalid activity class name {value!r}; expected a Java identifier such as MainPySideActivity."
        )


def validate_version_name(value: str) -> None:
    if not isinstance(value, str) or not VERSION_NAME_RE.fullmatch(value):
        raise ValueError(
            f"Invalid version name {value!r}; expected a numeric dotted version such as "
            "1.0.0 or 1.2.3-beta.1."
        )


def validate_version_code(value: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or not (1 <= value <= 2_100_000_000):
        raise ValueError(
            f"Invalid version code {value!r}; expected an integer between 1 and 2100000000."
        )


def validate_sdk_levels(compile_sdk: int, target_sdk: int, min_sdk: int) -> None:
    for name, value in (
        ("compile_sdk", compile_sdk),
        ("target_sdk", target_sdk),
        ("min_sdk", min_sdk),
    ):
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{name} must be an integer, got {value!r}.")  # noqa: TRY004
    if compile_sdk < 31:
        raise ValueError("compile_sdk must be >= 31 to support data extraction rules.")
    if compile_sdk > MAX_COMPILE_SDK:
        raise ValueError(
            f"compile_sdk must be <= {MAX_COMPILE_SDK} "
            f"(Android Gradle Plugin {AGP_VERSION} maximum supported API level)."
        )
    if min_sdk < 24:
        raise ValueError("min_sdk must be >= 24 for the prebuilt Python 3.14 runtime.")
    if min_sdk > target_sdk:
        raise ValueError(f"min_sdk ({min_sdk}) cannot exceed target_sdk ({target_sdk}).")
    if target_sdk > compile_sdk:
        raise ValueError(f"target_sdk ({target_sdk}) cannot exceed compile_sdk ({compile_sdk}).")


def validate_ks_alias(value: str) -> None:
    if not isinstance(value, str) or not KS_ALIAS_RE.fullmatch(value):
        raise ValueError(
            f"Invalid keystore alias {value!r}; expected 1-64 characters from letters, "
            "digits, dots, underscores, and hyphens."
        )


def validate_app_spec(app: AppSpec) -> None:
    """Validate application inputs and project paths before generating build files."""
    validate_package_name(app.package_name)
    validate_app_name(app.app_name)
    validate_lib_name(app.lib_name)
    validate_activity_class(app.activity_class)
    validate_version_name(app.version_name)
    validate_version_code(app.version_code)
    validate_sdk_levels(app.compile_sdk, app.target_sdk, app.min_sdk)
    if not isinstance(app.entry, str) or not ENTRY_RE.fullmatch(app.entry):
        raise ValueError(
            f"Invalid entrypoint {app.entry!r}; expected module:callable such as myapp.__main__:main."
        )
    if not app.package_dirs:
        raise ValueError("At least one --package-dir must be provided.")

    project_root = app.project_root.resolve()
    if not project_root.is_dir():
        raise FileNotFoundError(f"Project root does not exist: {project_root}")
    for package_dir in app.package_dirs:
        rel = Path(package_dir)
        if rel.is_absolute():
            raise ValueError(f"Package directory must be relative to project root: {package_dir!r}")
        resolved = (project_root / rel).resolve()
        try:
            resolved.relative_to(project_root)
        except ValueError:
            raise ValueError(f"Package directory escapes project root: {package_dir!r}") from None
        if not resolved.is_dir():
            raise FileNotFoundError(f"Package directory not found: {resolved}")

    if app.manifest_path is not None:
        if not app.manifest_path.is_file():
            raise FileNotFoundError(f"Android manifest not found: {app.manifest_path}")
        if app.manifest_path.suffix.lower() != ".xml":
            raise ValueError(f"Android manifest must be an .xml file: {app.manifest_path}")
    if app.icon_path is not None:
        if not app.icon_path.is_file():
            raise FileNotFoundError(f"Launcher icon not found: {app.icon_path}")
        if app.icon_path.suffix.lower() != ".png":
            raise ValueError(f"Launcher icon must be a .png file: {app.icon_path}")
        validate_png_icon(app.icon_path)
    for extra in app.extra_site_packages:
        if (
            not isinstance(extra, str)
            or not extra
            or extra in {".", ".."}
            or Path(extra).name != extra
            or "/" in extra
            or "\\" in extra
        ):
            raise ValueError(
                f"Invalid --extra-site-package name {extra!r}; expected a top-level package name."
            )
    if app.android_wheel_sha256:
        if len(app.android_wheel_sha256) != len(app.android_wheels):
            raise ValueError(
                "--sha256 must be provided once per --android-wheel in matching order "
                f"({len(app.android_wheel_sha256)} digest(s) for {len(app.android_wheels)} wheel(s))."
            )
        for digest in app.android_wheel_sha256:
            validate_sha256_digest(digest)


def validate_build_request(
    *,
    app: AppSpec,
    abi: str,
    out_path: Path,
    build_aab: bool,
    keystore: Path | None,
    ks_alias: str,
    ks_pass_env: str,
    key_pass_env: str,
    install_adb: bool,
    launch: bool,
) -> None:
    """Validate CLI/build signing and install constraints before touching disk."""
    get_abi_spec(abi)
    validate_app_spec(app)
    validate_ks_alias(ks_alias)
    if launch and not install_adb:
        raise ValueError("--launch requires --install.")
    suffix = out_path.suffix.lower()
    if build_aab and suffix != ".aab":
        raise ValueError(f"AAB output path must end with .aab: {out_path}")
    if not build_aab and suffix != ".apk":
        raise ValueError(f"APK output path must end with .apk: {out_path}")
    is_release = keystore is not None
    if is_release:
        if not build_aab:
            raise ValueError(
                "Release signing (--keystore) requires --aab; release builds produce an .aab app bundle."
            )
        assert keystore is not None
        if not keystore.is_file():
            raise FileNotFoundError(f"Release keystore not found: {keystore}")
        if not ks_pass_env:
            raise ValueError(
                "Release signing requires --ks-pass-env pointing to a non-empty environment variable."
            )
        if not os.environ.get(ks_pass_env, ""):
            raise ValueError(
                f"Environment variable {ks_pass_env!r} for --ks-pass-env is missing or empty."
            )
        if key_pass_env and not os.environ.get(key_pass_env, ""):
            raise ValueError(
                f"Environment variable {key_pass_env!r} for --key-pass-env is missing or empty."
            )
    if (is_release or build_aab) and (install_adb or launch):
        raise ValueError("--install and --launch are not allowed for release or AAB builds.")


def scan_transitive_qt_libs(pyside_zf: zipfile.ZipFile, initial_libs: tuple[str, ...]) -> list[str]:
    available = {
        Path(entry).name: entry
        for entry in pyside_zf.namelist()
        if entry.startswith("PySide6/Qt/lib/") and entry.endswith(".so")
    }
    missing = [name for name in initial_libs if name not in available]
    if missing:
        raise FileNotFoundError(
            "Required Qt libraries missing from PySide6 wheel: " + ", ".join(missing)
        )
    resolved: list[str] = []
    seen: set[str] = set()
    queue = list(initial_libs)
    while queue:
        name = queue.pop(0)
        if name in seen or name not in available:
            continue
        seen.add(name)
        resolved.append(name)
        blob = pyside_zf.read(available[name])
        for match in _ELF_SO_RE.findall(blob):
            dep = match.decode("ascii", errors="ignore")
            if dep in available and dep not in seen:
                queue.append(dep)
    return resolved


def strip_lib_prefix_suffix(filename: str) -> str:
    if filename.startswith("lib") and filename.endswith(".so"):
        return filename[3:-3]
    return filename


def generate_libs_xml(
    qt_lib_files: list[str],
    bundled_lib_files: list[str],
    *,
    abi: str = "arm64-v8a",
) -> str:
    suffix = get_abi_spec(abi).qt_lib_suffix
    root = ET.Element("resources")

    def add_array(name: str, items: list[str]) -> None:
        arr = ET.SubElement(root, "array", {"name": name})
        for item in items:
            ET.SubElement(arr, "item").text = item

    def add_string(name: str, value: str) -> None:
        ET.SubElement(root, "string", {"name": name}).text = value

    add_array("qt_libs", [f"{suffix};{strip_lib_prefix_suffix(n)}" for n in qt_lib_files])
    add_array(
        "bundled_libs", [f"{suffix};{strip_lib_prefix_suffix(n)}" for n in bundled_lib_files]
    )
    load_local_libs = (
        f"{suffix};libplugins_platforms_qtforandroid_{suffix}.so:"
        f"libplugins_styles_qandroidstyle_{suffix}.so"
    )
    add_array("load_local_libs", [load_local_libs])
    add_array("static_init_classes", [])
    add_string("use_local_qt_libs", "1")
    add_string("bundle_local_qt_libs", "1")
    add_string("system_libs_prefix", "")
    ET.indent(root, space="    ")
    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def generate_splash_xml() -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<layer-list xmlns:android="http://schemas.android.com/apk/res/android">\n'
        '    <item android:drawable="@color/pyside_splash_bg" />\n'
        '    <item android:width="84dp" android:height="84dp" android:gravity="center">\n'
        '        <bitmap android:gravity="fill" android:src="@mipmap/ic_launcher" />\n'
        '    </item>\n'
        '</layer-list>\n'
    )


def generate_splash_icon_xml() -> str:
    """Centered 96dp icon inside a transparent 288dp Android 12+ SplashScreen safe canvas."""
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<layer-list xmlns:android="http://schemas.android.com/apk/res/android">\n'
        '    <item android:width="288dp" android:height="288dp">\n'
        '        <shape android:shape="rectangle">\n'
        '            <solid android:color="@android:color/transparent" />\n'
        '        </shape>\n'
        '    </item>\n'
        '    <item android:width="96dp" android:height="96dp" android:gravity="center">\n'
        '        <bitmap android:gravity="fill" android:src="@mipmap/ic_launcher" />\n'
        '    </item>\n'
        '</layer-list>\n'
    )


def generate_colors_xml() -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<resources>\n'
        '    <color name="pyside_splash_bg">#181A1F</color>\n'
        '</resources>\n'
    )


def generate_styles_xml() -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<resources>\n'
        '    <style name="Theme.PySideAndroid.Splash" '
        'parent="@android:style/Theme.DeviceDefault.NoActionBar">\n'
        '        <item name="android:windowBackground">@drawable/splash_background</item>\n'
        '        <item name="android:windowNoTitle">true</item>\n'
        '    </style>\n'
        '</resources>\n'
    )


def generate_styles_v31_xml() -> str:
    """Android 12+ (API 31+) system splash theme without white circular icon halo."""
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<resources>\n'
        '    <style name="Theme.PySideAndroid.Splash" '
        'parent="@android:style/Theme.DeviceDefault.NoActionBar">\n'
        '        <item name="android:windowBackground">@drawable/splash_background</item>\n'
        '        <item name="android:windowNoTitle">true</item>\n'
        '        <item name="android:windowSplashScreenBackground">@color/pyside_splash_bg</item>\n'
        '        <item name="android:windowSplashScreenAnimatedIcon">@drawable/splash_icon</item>\n'
        '        <item name="android:windowSplashScreenIconBackgroundColor">@android:color/transparent</item>\n'
        '    </style>\n'
        '</resources>\n'
    )


def generate_backup_rules_xml() -> str:
    """Android 11 and older backup rules denying all app data backup."""
    lines = ['<?xml version="1.0" encoding="utf-8"?>', "<full-backup-content>"]
    for domain in ANDROID_BACKUP_DOMAINS:
        lines.append(f'    <exclude domain="{domain}" path="." />')
    lines.append("</full-backup-content>")
    return "\n".join(lines) + "\n"


def generate_data_extraction_rules_xml() -> str:
    """Android 12+ cloud backup and device transfer rules denying all app data."""
    lines = ['<?xml version="1.0" encoding="utf-8"?>', "<data-extraction-rules>"]
    for section in ("cloud-backup", "device-transfer"):
        lines.append(f"    <{section}>")
        for domain in ANDROID_BACKUP_DOMAINS:
            lines.append(f'        <exclude domain="{domain}" path="." />')
        lines.append(f"    </{section}>")
    lines.append("</data-extraction-rules>")
    return "\n".join(lines) + "\n"


def _pretty_xml(root: ET.Element) -> str:
    ET.indent(root, space="    ")
    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def build_default_manifest(app: AppSpec) -> str:
    fqcn = f"{app.package_name}.{app.activity_class}"
    manifest = ET.Element("manifest", {_android_attr("installLocation"): "auto"})
    ET.SubElement(
        manifest,
        "uses-permission",
        {_android_attr("name"): "android.permission.INTERNET"},
    )
    application = ET.SubElement(
        manifest,
        "application",
        {
            _android_attr("name"): "org.qtproject.qt.android.bindings.QtApplication",
            _android_attr("label"): app.app_name,
            _android_attr("icon"): "@mipmap/ic_launcher",
            _android_attr("allowBackup"): "false",
            _android_attr("fullBackupContent"): "@xml/backup_rules",
            _android_attr("dataExtractionRules"): "@xml/data_extraction_rules",
            _android_attr("supportsRtl"): "true",
        },
    )
    activity = ET.SubElement(
        application,
        "activity",
        {
            _android_attr("name"): fqcn,
            _android_attr("theme"): "@style/Theme.PySideAndroid.Splash",
            _android_attr("label"): app.app_name,
            _android_attr("configChanges"): (
                "orientation|uiMode|screenLayout|screenSize|smallestScreenSize|"
                "layoutDirection|locale|fontScale|keyboard|keyboardHidden|navigation|mcc|mnc|density"
            ),
            _android_attr("launchMode"): "singleTask",
            _android_attr("windowSoftInputMode"): "adjustResize",
            _android_attr("exported"): "true",
        },
    )
    intent_filter = ET.SubElement(activity, "intent-filter")
    ET.SubElement(
        intent_filter,
        "action",
        {_android_attr("name"): "android.intent.action.MAIN"},
    )
    ET.SubElement(
        intent_filter,
        "category",
        {_android_attr("name"): "android.intent.category.LAUNCHER"},
    )
    ET.SubElement(
        activity,
        "meta-data",
        {_android_attr("name"): "android.app.lib_name", _android_attr("value"): app.lib_name},
    )
    ET.SubElement(
        activity,
        "meta-data",
        {
            _android_attr("name"): "android.app.extract_android_style",
            _android_attr("value"): "none",
        },
    )
    ET.SubElement(
        activity,
        "meta-data",
        {
            _android_attr("name"): "android.app.background_running",
            _android_attr("value"): "false",
        },
    )
    return _pretty_xml(manifest)


def _is_launcher_activity(activity: ET.Element) -> bool:
    for intent_filter in activity:
        if intent_filter.tag != "intent-filter":
            continue
        has_main = False
        has_launcher = False
        for child in intent_filter:
            name = child.get(_android_attr("name"))
            if child.tag == "action" and name == "android.intent.action.MAIN":
                has_main = True
            if child.tag == "category" and name == "android.intent.category.LAUNCHER":
                has_launcher = True
        if has_main and has_launcher:
            return True
    return False


def _ensure_activity_metadata(activity: ET.Element, lib_name: str) -> None:
    meta_by_name: dict[str, ET.Element] = {}
    for child in activity:
        if child.tag != "meta-data":
            continue
        name = child.get(_android_attr("name"))
        if name:
            meta_by_name[name] = child

    def ensure(name: str, value: str, *, overwrite: bool = False) -> None:
        existing = meta_by_name.get(name)
        if existing is not None:
            if overwrite:
                existing.set(_android_attr("value"), value)
            return
        element = ET.SubElement(
            activity,
            "meta-data",
            {_android_attr("name"): name, _android_attr("value"): value},
        )
        meta_by_name[name] = element

    ensure("android.app.lib_name", lib_name, overwrite=True)
    ensure("android.app.extract_android_style", "none")
    ensure("android.app.background_running", "false")


def adapt_manifest(app: AppSpec) -> str:
    if app.manifest_path is None:
        return build_default_manifest(app)
    if not app.manifest_path.is_file():
        raise FileNotFoundError(f"Android manifest not found: {app.manifest_path}")
    text = app.manifest_path.read_text(encoding="utf-8")
    try:
        root = ET.fromstring(text.encode("utf-8"))
    except ET.ParseError as exc:
        raise ValueError(f"Invalid AndroidManifest.xml {app.manifest_path}: {exc}") from exc
    if root.tag != "manifest":
        raise ValueError("AndroidManifest.xml root element must be <manifest>.")
    root.attrib.pop("package", None)
    for child in list(root):
        if child.tag == "uses-sdk":
            root.remove(child)
    application = root.find("application")
    if application is None:
        raise ValueError("AndroidManifest.xml must contain an <application> element.")
    application.set(_android_attr("icon"), "@mipmap/ic_launcher")
    application.set(_android_attr("allowBackup"), "false")
    application.set(_android_attr("fullBackupContent"), "@xml/backup_rules")
    application.set(_android_attr("dataExtractionRules"), "@xml/data_extraction_rules")

    activities = [child for child in application if child.tag == "activity"]
    if not activities:
        raise ValueError("AndroidManifest.xml must contain at least one <activity>.")
    fqcn = f"{app.package_name}.{app.activity_class}"
    for activity in activities:
        if activity.get(_android_attr("name")) == "org.qtproject.qt.android.bindings.QtActivity":
            activity.set(_android_attr("name"), fqcn)

    target = next((a for a in activities if a.get(_android_attr("name")) == fqcn), None)
    if target is None:
        target = next((a for a in activities if _is_launcher_activity(a)), None)
    if target is None:
        target = activities[0]

    theme_key = _android_attr("theme")
    theme = target.get(theme_key)
    if theme is None or re.fullmatch(r"@style/[A-Za-z0-9_]*LaunchTheme", theme):
        target.set(theme_key, "@style/Theme.PySideAndroid.Splash")
    _ensure_activity_metadata(target, app.lib_name)
    return _pretty_xml(root)


def version_key(name: str) -> tuple[int, ...]:
    """Return a numeric tuple key so 28.10 sorts after 28.9 and 36 after 9."""
    numbers = tuple(int(part) for part in re.findall(r"\d+", name))
    return numbers if numbers else (-1,)


def _sorted_version_dirs(parent: Path) -> list[Path]:
    if not parent.is_dir():
        return []
    return sorted(
        (entry for entry in parent.iterdir() if entry.is_dir()),
        key=lambda entry: (version_key(entry.name), entry.name),
        reverse=True,
    )


def find_sdk_root(host: HostSpec, explicit: str | None = None) -> Path:
    candidates = [
        explicit,
        os.environ.get("ANDROID_HOME"),
        os.environ.get("ANDROID_SDK_ROOT"),
        *(str(p) for p in host.default_sdk_paths),
    ]
    for cand in candidates:
        if cand and Path(cand).is_dir():
            return Path(cand)
    raise FileNotFoundError("Android SDK not found; set ANDROID_HOME or pass --sdk.")


def find_ndk_dir(sdk_root: Path, preferred: str | None = None) -> Path:
    ndk_base = sdk_root / "ndk"
    available = _sorted_version_dirs(ndk_base)
    if preferred:
        pref = Path(preferred)
        if pref.is_absolute():
            candidate = pref
        else:
            candidate = ndk_base / pref
            try:
                candidate.resolve().relative_to(ndk_base.resolve())
            except ValueError:
                raise ValueError(f"Invalid NDK version folder: {preferred!r}") from None
        if candidate.is_dir():
            return candidate
        names = ", ".join(d.name for d in available) or "none"
        raise FileNotFoundError(
            f"Android NDK version {preferred!r} not found under {ndk_base}; available: {names}"
        )
    if available:
        return available[0]
    raise FileNotFoundError(f"Android NDK not found under {ndk_base}")


def _java_in_home(home: Path, java_exes: tuple[str, ...]) -> bool:
    return any((home / "bin" / exe).is_file() for exe in java_exes)


def find_jdk_home(host: HostSpec) -> Path:
    java_exes = tuple(dict.fromkeys(("java" + host.exe_suffix, "java")))
    env_home = os.environ.get("JAVA_HOME")
    if env_home and _java_in_home(Path(env_home), java_exes):
        return Path(env_home)
    for name in ("java" + host.exe_suffix, "java"):
        java_bin = shutil.which(name)
        if java_bin:
            candidate = Path(java_bin).resolve().parent.parent
            if _java_in_home(candidate, java_exes):
                return candidate
    for candidate in host.default_jdk_paths:
        if _java_in_home(candidate, java_exes):
            return candidate
    for root in host.default_jdk_roots:
        candidates: list[Path] = []
        if _java_in_home(root, java_exes):
            candidates.append(root)
        if root.is_dir():
            for child in root.iterdir():
                if child.is_dir() and _java_in_home(child, java_exes):
                    candidates.append(child)
        if candidates:
            candidates.sort(
                key=lambda path: (version_key(path.name), str(path)), reverse=True
            )
            return candidates[0]
    raise FileNotFoundError(
        "JDK 17-25 not found; set JAVA_HOME or install a JDK in a standard location."
    )


def find_cmake_and_ninja(host: HostSpec, sdk_root: Path) -> tuple[Path, Path]:
    cm_name = "cmake" + host.exe_suffix
    nj_name = "ninja" + host.exe_suffix
    cmake_root = sdk_root / "cmake"
    for ver in _sorted_version_dirs(cmake_root):
        cm = ver / "bin" / cm_name
        nj = ver / "bin" / nj_name
        if cm.is_file() and nj.is_file():
            return cm, nj
    cm_w = shutil.which(cm_name) or shutil.which("cmake")
    nj_w = shutil.which(nj_name) or shutil.which("ninja")
    if cm_w and nj_w:
        return Path(cm_w), Path(nj_w)
    raise FileNotFoundError(f"CMake/Ninja not found under {cmake_root} or PATH")


def _gradle_in_home(root: Path, host: HostSpec) -> Path | None:
    for name in dict.fromkeys((host.gradle_name, "gradle", "gradle" + host.exe_suffix)):
        candidate = root / "bin" / name
        if candidate.is_file():
            return candidate
    return None


def find_gradle(host: HostSpec) -> Path:
    env_home = os.environ.get("GRADLE_HOME")
    if env_home:
        candidate = _gradle_in_home(Path(env_home), host)
        if candidate is not None:
            return candidate
    for candidate in host.default_gradle_paths:
        if candidate.is_file():
            return candidate
    for root in host.default_gradle_roots:
        direct = _gradle_in_home(root, host)
        if direct is not None:
            return direct
        for child in _sorted_version_dirs(root):
            candidate = _gradle_in_home(child, host)
            if candidate is not None:
                return candidate
    for name in dict.fromkeys((host.gradle_name, "gradle", "gradle" + host.exe_suffix)):
        found = shutil.which(name)
        if found:
            return Path(found)
    raise FileNotFoundError(
        f"{host.gradle_name} not found via GRADLE_HOME, configured paths, standard dirs, or PATH."
    )


def find_build_tools(host: HostSpec, sdk_root: Path) -> Path:
    bt_dir = sdk_root / "build-tools"
    zipalign_name = "zipalign" + host.exe_suffix
    for ver in _sorted_version_dirs(bt_dir):
        if (ver / zipalign_name).is_file() and (ver / host.apksigner_name).is_file():
            return ver
    raise FileNotFoundError(f"build-tools with {zipalign_name} missing in {bt_dir}")


def write_zip_bytes(
    zf: zipfile.ZipFile,
    arcname: str,
    data: bytes,
    *,
    mode: int = 0o100644,
    compress_type: int = zipfile.ZIP_DEFLATED,
) -> None:
    """Write a deterministic ZIP entry with a fixed timestamp and permissions."""
    info = zipfile.ZipInfo(arcname, date_time=FIXED_ZIP_DATE_TIME)
    info.compress_type = compress_type
    info.create_system = 3
    info.external_attr = mode << 16
    zf.writestr(info, data)


def package_app_zip(app: AppSpec, dest_zip: Path) -> None:
    dest_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for pkg_rel in app.package_dirs:
            pkg_dir = app.project_root / pkg_rel
            if not pkg_dir.is_dir():
                raise FileNotFoundError(f"Package directory not found: {pkg_dir}")
            for path in sorted(pkg_dir.rglob("*")):
                if not path.is_file():
                    continue
                rel = path.relative_to(app.project_root)
                if "__pycache__" in rel.parts or path.suffix in {".pyc", ".pyo"}:
                    continue
                write_zip_bytes(zf, rel.as_posix(), path.read_bytes())


def validate_android_elf(
    blob: bytes,
    *,
    abi: str = "arm64-v8a",
    label: str = "ELF",
    require_16k: bool = True,
) -> None:
    """Validate Android ELF machine type and 16 KiB PT_LOAD segment alignment."""
    spec = get_abi_spec(abi)
    if len(blob) < 64:
        raise ValueError(f"{label}: truncated ELF header")
    if blob[:4] != b"\x7fELF":
        raise ValueError(f"{label}: missing ELF magic")
    if blob[4] != 2:
        raise ValueError(f"{label}: expected 64-bit ELF (EI_CLASS=2), found {blob[4]}")
    if blob[5] != 1:
        raise ValueError(f"{label}: expected little-endian ELF (EI_DATA=1), found {blob[5]}")
    e_type, e_machine = struct.unpack_from("<HH", blob, 16)
    if e_type != 3:
        raise ValueError(f"{label}: expected ET_DYN shared object (e_type=3), found {e_type}")
    if e_machine != spec.elf_machine:
        raise ValueError(
            f"{label}: ELF machine {e_machine} does not match {spec.abi} "
            f"(expected {spec.elf_machine})"
        )
    e_phoff = struct.unpack_from("<Q", blob, 32)[0]
    e_phentsize = struct.unpack_from("<H", blob, 54)[0]
    e_phnum = struct.unpack_from("<H", blob, 56)[0]
    if e_phentsize < 56 or e_phnum == 0:
        raise ValueError(f"{label}: missing ELF program headers")
    if e_phoff + e_phentsize * e_phnum > len(blob):
        raise ValueError(f"{label}: ELF program headers extend past file size")
    load_segments = 0
    for index in range(e_phnum):
        offset = e_phoff + index * e_phentsize
        p_type = struct.unpack_from("<I", blob, offset)[0]
        if p_type != 1:
            continue
        load_segments += 1
        p_offset = struct.unpack_from("<Q", blob, offset + 8)[0]
        p_vaddr = struct.unpack_from("<Q", blob, offset + 16)[0]
        p_align = struct.unpack_from("<Q", blob, offset + 48)[0]
        if require_16k and (
            p_align < 0x4000 or (p_align & (p_align - 1)) != 0
        ):
            raise ValueError(
                f"{label}: PT_LOAD segment {index} p_align=0x{p_align:x} is not "
                "16 KiB aligned (need a power of two >= 0x4000)"
            )
        if require_16k and p_align >= 0x4000 and (p_offset - p_vaddr) % p_align != 0:
            raise ValueError(
                f"{label}: PT_LOAD segment {index} offset/vaddr are not congruent "
                f"modulo p_align=0x{p_align:x}"
            )
    if load_segments == 0:
        raise ValueError(f"{label}: no PT_LOAD segments found")


def _is_test_archive_path(arc: str, parts: tuple[str, ...]) -> bool:
    dir_parts = parts[:-1]
    if "tests" in dir_parts:
        return True
    return "testing" in dir_parts and arc.endswith(".so")


def stage_android_wheels(
    wheels: tuple[str, ...],
    cache_dir: Path,
    jni_libs: Path,
    ext_manifest: dict[str, str],
    *,
    abi: str = "arm64-v8a",
    sha256s: tuple[str, ...] = (),
) -> tuple[list[tuple[str, bytes]], list[str]]:
    """Stage PEP 738 Android cp314 arm64 wheels (pure .py, C extensions, and *.libs/*.so)."""
    spec = get_abi_spec(abi)
    if sha256s and len(sha256s) != len(wheels):
        raise ValueError(
            "sha256s must contain one digest per wheel in matching order "
            f"({len(sha256s)} digest(s) for {len(wheels)} wheel(s))."
        )
    hashes = [validate_sha256_digest(value) for value in sha256s] if sha256s else None
    jni_libs.mkdir(parents=True, exist_ok=True)
    pure_files: list[tuple[str, bytes]] = []
    preload_libs: list[str] = []
    seen_wheel_names: dict[str, str] = {}
    seen_pure: dict[str, str] = {}
    seen_jni: dict[str, str] = {}

    def claim_jni(filename: str, source: str) -> Path:
        key = filename.lower()
        target = jni_libs / filename
        if key in seen_jni or target.exists():
            origin = seen_jni.get(key, "existing build output")
            raise ValueError(
                f"Native library collision for {filename!r} from {source}; "
                f"already staged by {origin}"
            )
        seen_jni[key] = source
        return target

    def add_pure(arc: str, source: str, blob: bytes) -> None:
        if arc in seen_pure:
            raise ValueError(
                f"Duplicate wheel file path {arc!r} from {source}; "
                f"already provided by {seen_pure[arc]}"
            )
        seen_pure[arc] = source
        pure_files.append((arc, blob))

    for index, wheel_spec in enumerate(wheels):
        expected_sha = hashes[index] if hashes is not None else None
        if wheel_spec.startswith(("http://", "https://")):
            parsed = urllib.parse.urlparse(wheel_spec)
            if parsed.scheme.lower() == "http":
                raise ValueError(
                    f"Plain HTTP is not allowed for Android wheels; use HTTPS: {wheel_spec}"
                )
            fname = Path(parsed.path).name
            if not fname or not fname.lower().endswith(".whl"):
                raise ValueError(f"Android wheel URL must point to a .whl file: {wheel_spec}")
            wheel_key = fname.lower()
            if wheel_key in seen_wheel_names:
                raise ValueError(
                    f"Duplicate Android wheel filename {fname!r}: "
                    f"{seen_wheel_names[wheel_key]} and {wheel_spec}"
                )
            seen_wheel_names[wheel_key] = wheel_spec
            whl_path = ensure_cached_file(
                cache_dir, fname, wheel_spec, sha256=expected_sha
            )
        else:
            if "://" in wheel_spec:
                raise ValueError(f"Unsupported Android wheel URL scheme: {wheel_spec}")
            whl_path = Path(wheel_spec).resolve()
            if not whl_path.is_file():
                raise FileNotFoundError(f"Android wheel not found: {whl_path}")
            if whl_path.suffix.lower() != ".whl":
                raise ValueError(f"Android wheel must be a .whl file: {whl_path}")
            wheel_key = whl_path.name.lower()
            if wheel_key in seen_wheel_names:
                raise ValueError(
                    f"Duplicate Android wheel filename {whl_path.name!r}: "
                    f"{seen_wheel_names[wheel_key]} and {wheel_spec}"
                )
            seen_wheel_names[wheel_key] = wheel_spec
            validate_cached_artifact(whl_path, expected_sha256=expected_sha)
        with zipfile.ZipFile(whl_path) as wzf:
            for arc in sorted(wzf.namelist()):
                if arc.endswith("/"):
                    continue
                validate_zip_member_path(arc, label=f"wheel {whl_path.name}")
                if arc.startswith("/") or "\\" in arc or ".." in arc.split("/"):
                    raise ValueError(f"Unsafe path in wheel {whl_path.name}: {arc!r}")
                parts = tuple(arc.split("/"))
                if not parts or not parts[0]:
                    continue
                top = parts[0]
                source = whl_path.name
                if top.endswith(".dist-info"):
                    add_pure(arc, source, wzf.read(arc))
                    continue
                if top.endswith(".data"):
                    continue
                if _is_test_archive_path(arc, parts):
                    continue
                if top.endswith(".libs") and (
                    arc.endswith(".so") or ".so." in Path(arc).name
                ):
                    blob = wzf.read(arc)
                    validate_android_elf(
                        blob, abi=spec.abi, label=f"{whl_path.name}:{arc}"
                    )
                    libname = Path(arc).name
                    claim_jni(libname, f"{source}:{arc}").write_bytes(blob)
                    if libname not in preload_libs:
                        preload_libs.append(libname)
                    continue
                if arc.endswith(".so"):
                    base = Path(arc).name
                    if "_tests." in base:
                        continue
                    blob = wzf.read(arc)
                    validate_android_elf(
                        blob, abi=spec.abi, label=f"{whl_path.name}:{arc}"
                    )
                    mod_leaf = base.split(".", 1)[0]
                    dotted = ".".join((*parts[:-1], mod_leaf))
                    if dotted in ext_manifest:
                        raise ValueError(
                            f"Extension module collision for {dotted!r} from {source}:{arc}; "
                            f"already mapped to {ext_manifest[dotted]}"
                        )
                    renamed = f"libpyext_{dotted.replace('.', '_')}.so"
                    claim_jni(renamed, f"{source}:{arc}").write_bytes(blob)
                    ext_manifest[dotted] = renamed
                    continue
                if "__pycache__" in parts or arc.endswith(
                    (".pyc", ".pyo", ".a", ".h", ".hpp")
                ):
                    continue
                add_pure(arc, source, wzf.read(arc))
    # Ensure libc++_shared-* loads before BLAS/OpenBLAS helper libs
    preload_libs.sort(key=lambda n: (0 if "c++_shared" in n else 1, n))
    return pure_files, preload_libs


def package_pyside_py_zip(
    shiboken_zf: zipfile.ZipFile,
    pyside_zf: zipfile.ZipFile,
    dest_zip: Path,
    extra_dirs: tuple[str, ...],
    site_packages_dir: Path | None = None,
    wheel_pure_files: list[tuple[str, bytes]] | None = None,
) -> None:
    if extra_dirs and site_packages_dir is None:
        raise ValueError(
            "site_packages_dir is required when --extra-site-package entries are requested"
        )
    extra_files: list[tuple[str, bytes]] = []
    if extra_dirs:
        assert site_packages_dir is not None
        site_root = site_packages_dir.resolve()
        seen_extras: set[str] = set()
        for extra in extra_dirs:
            if (
                not isinstance(extra, str)
                or not extra
                or extra in {".", ".."}
                or Path(extra).name != extra
                or "/" in extra
                or "\\" in extra
            ):
                raise ValueError(
                    f"Invalid --extra-site-package name {extra!r}; expected a top-level package name."
                )
            if extra in seen_extras:
                raise ValueError(f"Duplicate --extra-site-package entry: {extra!r}")
            seen_extras.add(extra)
            extra_dir = site_root / extra
            extra_file = site_root / f"{extra}.py"
            extra_base = site_root
            if not extra_dir.is_dir() and not extra_file.is_file():
                for pth in sorted(site_root.glob("*.pth")):
                    try:
                        lines = pth.read_text(encoding="utf-8", errors="ignore").splitlines()
                    except OSError:
                        continue
                    for raw_line in lines:
                        entry = raw_line.strip()
                        if not entry or entry.startswith(("#", "import ")):
                            continue
                        cand_root = Path(entry)
                        if not cand_root.is_absolute():
                            cand_root = (site_root / cand_root).resolve()
                        if (cand_root / extra).is_dir():
                            extra_dir = cand_root / extra
                            extra_base = cand_root
                            break
                        if (cand_root / f"{extra}.py").is_file():
                            extra_file = cand_root / f"{extra}.py"
                            extra_base = cand_root
                            break
                    if extra_dir.is_dir() or extra_file.is_file():
                        break
            if extra_dir.is_dir():
                for path in sorted(extra_dir.rglob("*")):
                    if not path.is_file():
                        continue
                    rel = path.relative_to(extra_base)
                    if "__pycache__" in rel.parts:
                        continue
                    if path.suffix.lower() in _NATIVE_SITE_SUFFIXES:
                        raise ValueError(
                            f"--extra-site-package {extra!r} contains unsupported native file "
                            f"{rel.as_posix()!r}; use --android-wheel for compiled extensions."
                        )
                    if "tests" in rel.parts or path.suffix in {".pyc", ".pyo"}:
                        continue
                    extra_files.append((rel.as_posix(), path.read_bytes()))
            elif extra_file.is_file():
                extra_files.append((extra_file.name, extra_file.read_bytes()))
            else:
                raise FileNotFoundError(
                    f"Requested --extra-site-package {extra!r} not found in {site_root} "
                    f"(expected {extra}/ or {extra}.py)."
                )
    dest_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arc in sorted(shiboken_zf.namelist()):
            if arc.startswith("shiboken6/") and arc.endswith((".py", ".pyi")):
                write_zip_bytes(zf, arc, shiboken_zf.read(arc))
        for arc in sorted(pyside_zf.namelist()):
            if arc.startswith("PySide6/") and arc.endswith(".py"):
                write_zip_bytes(zf, arc, pyside_zf.read(arc))
        for arc, blob in extra_files:
            write_zip_bytes(zf, arc, blob)
        for arc, blob in sorted(wheel_pure_files or ()):
            write_zip_bytes(zf, arc, blob)


def stage_pyside_wheel_contents(
    shiboken_zf: zipfile.ZipFile,
    pyside_zf: zipfile.ZipFile,
    *,
    jni_libs: Path,
    libs_jar_dir: Path,
    ext_manifest: dict[str, str],
    abi: str = "arm64-v8a",
) -> list[str]:
    """Copy required PySide6/Shiboken6 files from official wheels, failing if any are absent."""
    spec = get_abi_spec(abi)

    def require_member(zf: zipfile.ZipFile, arc: str, label: str) -> bytes:
        try:
            return zf.read(arc)
        except KeyError:
            raise FileNotFoundError(f"Required {label} missing from wheel: {arc}") from None

    (jni_libs / "libshiboken6.abi3.so").write_bytes(
        require_member(shiboken_zf, "shiboken6/libshiboken6.abi3.so", "Shiboken library")
    )
    (jni_libs / "libpyside6.abi3.so").write_bytes(
        require_member(pyside_zf, "PySide6/libpyside6.abi3.so", "PySide6 library")
    )
    qt_lib_files = scan_transitive_qt_libs(pyside_zf, root_qt_libs(spec.abi))
    for libname in qt_lib_files:
        (jni_libs / libname).write_bytes(
            require_member(pyside_zf, f"PySide6/Qt/lib/{libname}", "Qt library")
        )
    for plugin_arc in qt_plugins(spec.abi):
        blob = require_member(pyside_zf, plugin_arc, "Qt plugin")
        (jni_libs / Path(plugin_arc).name).write_bytes(blob)
    for jar_arc in QT_JARS:
        blob = require_member(pyside_zf, jar_arc, "Qt JAR")
        (libs_jar_dir / Path(jar_arc).name).write_bytes(blob)
    for mod_name, arc in PYSIDE_EXTENSION_MODULES:
        zf = shiboken_zf if arc.startswith("shiboken6/") else pyside_zf
        blob = require_member(zf, arc, "PySide6 extension")
        renamed = f"libpyext_{mod_name.replace('.', '_')}.so"
        (jni_libs / renamed).write_bytes(blob)
        ext_manifest[mod_name] = renamed
    return qt_lib_files


def generate_settings_gradle(app: AppSpec) -> str:
    return (
        f"pluginManagement {{ repositories {{ google(); mavenCentral(); gradlePluginPortal() }} }}\n"
        f"dependencyResolutionManagement {{ repositoriesMode.set(RepositoriesMode.PREFER_PROJECT); "
        f"repositories {{ google(); mavenCentral() }} }}\nrootProject.name = '{app.app_name}'\ninclude ':app'\n"
    )


def generate_root_build_gradle() -> str:
    return (
        "plugins {\n"
        f"    id 'com.android.application' version '{AGP_VERSION}' apply false\n"
        "}\n"
    )


def generate_gradle_properties() -> str:
    return "org.gradle.jvmargs=-Xmx2048m\nandroid.nonTransitiveRClass=true\n"


def generate_local_properties(sdk_root: Path) -> str:
    sdk_prop = str(sdk_root).replace("\\", "\\\\")
    return f"sdk.dir={sdk_prop}\n"


def generate_gradle_wrapper_properties(
    *,
    gradle_version: str = PREFERRED_GRADLE_VERSION,
    distribution_sha256: str = GRADLE_DISTRIBUTION_SHA256,
) -> str:
    """Generate pinned Gradle wrapper properties including distribution SHA-256."""
    if not GRADLE_VERSION_RE.fullmatch(gradle_version):
        raise ValueError(f"Invalid Gradle wrapper version: {gradle_version!r}")
    digest = validate_sha256_digest(distribution_sha256)
    return (
        "distributionBase=GRADLE_USER_HOME\n"
        "distributionPath=wrapper/dists\n"
        f"distributionUrl=https\\://services.gradle.org/distributions/gradle-{gradle_version}-bin.zip\n"
        f"distributionSha256Sum={digest}\n"
        "networkTimeout=10000\n"
        "validateDistributionUrl=true\n"
        "zipStoreBase=GRADLE_USER_HOME\n"
        "zipStorePath=wrapper/dists\n"
    )


def parse_gradle_version(output: str) -> tuple[int, ...]:
    """Parse the numeric version from ``gradle --version`` output."""
    match = re.search(
        r"(?im)^\s*Gradle\s+([0-9]+(?:\.[0-9]+)+)\s*$",
        output or "",
    )
    if not match:
        raise ValueError("Could not determine Gradle version from `gradle --version` output.")
    return tuple(int(part) for part in match.group(1).split("."))


def _version_at_least(version: tuple[int, ...], minimum: tuple[int, ...]) -> bool:
    width = max(len(version), len(minimum))
    padded_version = version + (0,) * (width - len(version))
    padded_minimum = minimum + (0,) * (width - len(minimum))
    return padded_version >= padded_minimum


def validate_gradle_version_output(output: str) -> tuple[int, ...]:
    """Validate that Gradle meets the minimum required by the pinned AGP."""
    version = parse_gradle_version(output)
    if not _version_at_least(version, MIN_GRADLE_VERSION):
        found = ".".join(str(part) for part in version)
        raise ValueError(
            f"Gradle {found} is too old for Android Gradle Plugin {AGP_VERSION}; "
            f"Gradle {MIN_GRADLE_VERSION_TEXT} or newer is required."
        )
    return version


def check_gradle_version(
    gradle_cmd: Path,
    *,
    env: dict[str, str] | None = None,
) -> tuple[int, ...]:
    """Run the discovered Gradle executable and enforce the AGP minimum version."""
    result = subprocess.run(
        [str(gradle_cmd), "--version"],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"Failed to run {gradle_cmd} --version (exit code {result.returncode})."
        )
    output = f"{result.stdout or ''}\n{result.stderr or ''}"
    try:
        return validate_gradle_version_output(output)
    except ValueError as exc:
        raise RuntimeError(str(exc)) from exc


def _validate_gradle_version(value: str, label: str) -> str:
    if not GRADLE_VERSION_RE.fullmatch(value):
        raise ValueError(f"Invalid {label} version string: {value!r}")
    return value


def generate_app_build_gradle(
    app: AppSpec,
    *,
    abi: str,
    build_tools_version: str,
    ndk_version: str,
) -> str:
    abi = validate_abi(abi)
    build_tools_version = _validate_gradle_version(build_tools_version, "build-tools")
    ndk_version = _validate_gradle_version(ndk_version, "NDK")
    return (
        f"plugins {{ id 'com.android.application' }}\nandroid {{\n"
        f"  namespace = '{app.package_name}'\n"
        f"  compileSdk = {app.compile_sdk}\n"
        f"  buildToolsVersion = '{build_tools_version}'\n"
        f"  ndkVersion = '{ndk_version}'\n"
        f"  enableKotlin = false\n"
        f"  defaultConfig {{ applicationId = '{app.package_name}'; minSdk = {app.min_sdk}; "
        f"targetSdk = {app.target_sdk}; versionCode = {app.version_code}; "
        f"versionName = '{app.version_name}'; ndk {{ abiFilters.addAll(['{abi}']) }} }}\n"
        "  compileOptions { sourceCompatibility = JavaVersion.VERSION_17; "
        "targetCompatibility = JavaVersion.VERSION_17 }\n"
        "  packaging { jniLibs { useLegacyPackaging = true } }\n"
        "  androidResources { noCompress.addAll(['zip']) }\n"
        "  buildTypes { debug { minifyEnabled = false }; release { minifyEnabled = false } }\n}\n"
        "dependencies { implementation fileTree(dir: 'libs', include: ['*.jar']) }\n"
    )


def generate_activity_java(template: str, app: AppSpec) -> str:
    return (
        template.replace("@PACKAGE_NAME@", app.package_name)
        .replace("@ACTIVITY_CLASS@", app.activity_class)
        .replace("@APP_NAME@", app.app_name)
    )


def default_output_path(
    project_root: Path,
    app_name: str,
    version_name: str,
    abi: str,
    build_tag: str,
    suffix: str,
) -> Path:
    abi = validate_abi(abi)
    return (
        project_root
        / "dist"
        / f"{app_name}-{version_name}-android-{abi}-{build_tag}.{suffix}"
    )


def _remove_managed_path(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def prepare_build_dir(work_dir: Path) -> Path:
    """Recreate managed work directories so stale plugins/JARs/extensions cannot linger."""
    work_dir.mkdir(parents=True, exist_ok=True)
    for name in ("py_stage", "gradle_project"):
        _remove_managed_path(work_dir / name)
    for path in work_dir.glob("cmake_*"):
        _remove_managed_path(path)
    return work_dir


def jarsigner_command(
    *,
    jarsigner: Path,
    keystore: Path,
    alias: str,
    target: Path,
) -> list[str]:
    return [
        str(jarsigner),
        "-sigalg",
        "SHA256withRSA",
        "-digestalg",
        "SHA-256",
        "-keystore",
        str(keystore),
        "-storepass:env",
        SIGNING_KS_PASS_ENV,
        "-keypass:env",
        SIGNING_KEY_PASS_ENV,
        str(target),
        alias,
    ]


def jarsigner_verify_command(*, jarsigner: Path, target: Path) -> list[str]:
    """Build a strict jarsigner verification command for a signed AAB."""
    return [
        str(jarsigner),
        "-verify",
        "-strict",
        "-verbose",
        "-certs",
        str(target),
    ]


def sign_aab_with_jarsigner(
    *,
    jarsigner: Path,
    keystore: Path,
    alias: str,
    raw_aab: Path,
    out_aab: Path,
    env: dict[str, str],
) -> None:
    """Sign and verify an AAB via a temp file, replacing the output only on success."""
    out_aab.parent.mkdir(parents=True, exist_ok=True)
    tmp_aab = out_aab.with_name(f"{out_aab.stem}.tmp{out_aab.suffix}")
    tmp_aab.unlink(missing_ok=True)
    try:
        shutil.copy2(raw_aab, tmp_aab)
        subprocess.run(
            jarsigner_command(
                jarsigner=jarsigner,
                keystore=keystore,
                alias=alias,
                target=tmp_aab,
            ),
            env=env,
            check=True,
        )
        subprocess.run(
            jarsigner_verify_command(jarsigner=jarsigner, target=tmp_aab),
            env=env,
            check=True,
        )
        tmp_aab.replace(out_aab)
    except BaseException:
        tmp_aab.unlink(missing_ok=True)
        raise


def apksigner_sign_command(
    *,
    apksigner: Path,
    keystore: Path,
    alias: str,
    input_apk: Path,
    output_apk: Path,
) -> list[str]:
    return [
        str(apksigner),
        "sign",
        "--ks",
        str(keystore),
        "--ks-key-alias",
        alias,
        "--ks-pass",
        f"env:{SIGNING_KS_PASS_ENV}",
        "--key-pass",
        f"env:{SIGNING_KEY_PASS_ENV}",
        "--out",
        str(output_apk),
        str(input_apk),
    ]


def keytool_debug_command(*, keytool: Path, keystore: Path) -> list[str]:
    return [
        str(keytool),
        "-genkeypair",
        "-v",
        "-keystore",
        str(keystore),
        "-storepass:env",
        SIGNING_KS_PASS_ENV,
        "-alias",
        "androiddebugkey",
        "-keypass:env",
        SIGNING_KEY_PASS_ENV,
        "-keyalg",
        "RSA",
        "-keysize",
        "2048",
        "-validity",
        "10000",
        "-dname",
        "CN=Android Debug,O=Android,C=US",
    ]


def apk_verification_commands(
    host: HostSpec,
    build_tools: Path,
    out_apk: Path,
) -> list[list[str]]:
    zipalign = build_tools / ("zipalign" + host.exe_suffix)
    apksigner = build_tools / host.apksigner_name
    return [
        [str(apksigner), "verify", "--verbose", str(out_apk)],
        [str(zipalign), "-c", "-P", "16", "4", str(out_apk)],
    ]


def verify_signed_apk(
    host: HostSpec,
    build_tools: Path,
    out_apk: Path,
    *,
    env: dict[str, str] | None = None,
) -> None:
    for command in apk_verification_commands(host, build_tools, out_apk):
        subprocess.run(command, env=env, check=True)


def sign_and_verify_apk(
    *,
    host: HostSpec,
    build_tools: Path,
    raw_apk: Path,
    out_apk: Path,
    keystore: Path,
    alias: str,
    env: dict[str, str],
) -> None:
    """Align, sign, and verify a debug APK via temp files; clean up on failure."""
    out_apk.parent.mkdir(parents=True, exist_ok=True)
    aligned_tmp = out_apk.with_name(f"{out_apk.stem}.aligned{out_apk.suffix}")
    signed_tmp = out_apk.with_name(f"{out_apk.stem}.signed{out_apk.suffix}")
    temp_paths = (aligned_tmp, signed_tmp)
    for path in temp_paths:
        path.unlink(missing_ok=True)
    zipalign = build_tools / ("zipalign" + host.exe_suffix)
    apksigner = build_tools / host.apksigner_name
    try:
        subprocess.run(
            [str(zipalign), "-f", "-P", "16", "4", str(raw_apk), str(aligned_tmp)],
            check=True,
        )
        subprocess.run(
            apksigner_sign_command(
                apksigner=apksigner,
                keystore=keystore,
                alias=alias,
                input_apk=aligned_tmp,
                output_apk=signed_tmp,
            ),
            env=env,
            check=True,
        )
        verify_signed_apk(host, build_tools, signed_tmp, env=env)
        signed_tmp.replace(out_apk)
    except BaseException:
        for path in temp_paths:
            path.unlink(missing_ok=True)
        Path(f"{signed_tmp}.idsig").unlink(missing_ok=True)
        raise
    finally:
        for path in temp_paths:
            path.unlink(missing_ok=True)
        Path(f"{signed_tmp}.idsig").unlink(missing_ok=True)


def build_apk(
    *,
    kit_root: Path,
    host: HostSpec,
    app: AppSpec,
    cache_dir: Path,
    sdk_root: Path,
    ndk_dir: Path,
    out_apk: Path,
    build_dir: Path | None = None,
    keystore: Path | None = None,
    ks_alias: str = "androiddebugkey",
    ks_pass_env: str = "",
    key_pass_env: str = "",
    build_aab: bool = False,
    install_adb: bool = False,
    launch: bool = False,
    abi: str = "arm64-v8a",
) -> Path:
    abi_spec = get_abi_spec(abi)
    validate_build_request(
        app=app,
        abi=abi,
        out_path=out_apk,
        build_aab=build_aab,
        keystore=keystore,
        ks_alias=ks_alias,
        ks_pass_env=ks_pass_env,
        key_pass_env=key_pass_env,
        install_adb=install_adb,
        launch=launch,
    )
    manifest_xml = adapt_manifest(app)
    jdk_home = find_jdk_home(host)
    cmake_exe, ninja_exe = find_cmake_and_ninja(host, sdk_root)
    gradle_cmd = find_gradle(host)
    build_tools = find_build_tools(host, sdk_root)
    if not ndk_dir.is_dir():
        raise FileNotFoundError(f"Android NDK directory not found: {ndk_dir}")
    gradle_env = os.environ.copy()
    gradle_env["JAVA_HOME"] = str(jdk_home)
    check_gradle_version(gradle_cmd, env=gradle_env)

    work_dir = (
        build_dir.resolve()
        if build_dir is not None
        else app.project_root / "build" / "pyside_android_native"
    )
    prepare_build_dir(work_dir)
    py_stage = work_dir / "py_stage"
    gradle_dir = work_dir / "gradle_project"
    app_dir = gradle_dir / "app"
    main_dir = app_dir / "src" / "main"
    jni_libs = main_dir / "jniLibs" / abi_spec.abi
    assets_dir = main_dir / "assets"
    libs_jar_dir = app_dir / "libs"
    pkg_rel = Path(*app.package_name.split("."))
    java_dir = main_dir / "java" / pkg_rel
    res_drawable = main_dir / "res" / "drawable"
    res_values = main_dir / "res" / "values"
    res_values_v31 = main_dir / "res" / "values-v31"
    res_xml = main_dir / "res" / "xml"
    res_mipmap = main_dir / "res" / "mipmap-xxxhdpi"
    for directory in (
        py_stage,
        jni_libs,
        assets_dir,
        libs_jar_dir,
        java_dir,
        res_drawable,
        res_values,
        res_values_v31,
        res_xml,
        res_mipmap,
    ):
        directory.mkdir(parents=True, exist_ok=True)

    pyside_whl = ensure_cached_file(
        cache_dir,
        abi_spec.pyside_wheel_name,
        abi_spec.pyside_wheel_url,
        sha256=abi_spec.pyside_wheel_sha256,
    )
    shiboken_whl = ensure_cached_file(
        cache_dir,
        abi_spec.shiboken_wheel_name,
        abi_spec.shiboken_wheel_url,
        sha256=abi_spec.shiboken_wheel_sha256,
    )
    chaquopy_arm64 = ensure_cached_file(
        cache_dir,
        abi_spec.chaquopy_target_name,
        abi_spec.chaquopy_target_url,
        sha256=abi_spec.chaquopy_target_sha256,
    )
    chaquopy_stdlib = ensure_cached_file(
        cache_dir,
        CHAQUOPY_STDLIB_NAME,
        CHAQUOPY_STDLIB_URL,
        sha256=CHAQUOPY_STDLIB_SHA256,
    )

    with zipfile.ZipFile(chaquopy_arm64) as czf:
        extract_zip_members(
            czf,
            py_stage,
            ("include/", f"jniLibs/{abi_spec.abi}/"),
            label=chaquopy_arm64.name,
        )
        py_inc = py_stage / "include" / "python3.14"
        py_lib = py_stage / "jniLibs" / abi_spec.abi / "libpython3.14.so"
        if not py_inc.is_dir():
            raise FileNotFoundError(f"Python include directory missing from runtime: {py_inc}")
        if not py_lib.is_file():
            raise FileNotFoundError(f"Python shared library missing from runtime: {py_lib}")
        for src_so in sorted((py_stage / "jniLibs" / abi_spec.abi).glob("*.so")):
            shutil.copy2(src_so, jni_libs / src_so.name)
        ext_manifest: dict[str, str] = {}
        dyn_prefix = f"lib-dynload/{abi_spec.abi}/"
        for member in sorted(czf.namelist()):
            if member.startswith(dyn_prefix) and member.endswith(".so"):
                mod_name = Path(member).name.split(".", 1)[0]
                renamed = f"libpydyn_{mod_name}.so"
                (jni_libs / renamed).write_bytes(czf.read(member))
                ext_manifest[mod_name] = renamed

    libcpp = (
        ndk_dir
        / "toolchains"
        / "llvm"
        / "prebuilt"
        / host.llvm_host
        / "sysroot"
        / "usr"
        / "lib"
        / abi_spec.llvm_lib_triplet
        / "libc++_shared.so"
    )
    if not libcpp.is_file():
        raise FileNotFoundError(f"NDK libc++_shared.so not found: {libcpp}")
    shutil.copy2(libcpp, jni_libs / "libc++_shared.so")

    with zipfile.ZipFile(shiboken_whl) as szf, zipfile.ZipFile(pyside_whl) as pzf:
        qt_lib_files = stage_pyside_wheel_contents(
            szf,
            pzf,
            jni_libs=jni_libs,
            libs_jar_dir=libs_jar_dir,
            ext_manifest=ext_manifest,
            abi=abi_spec.abi,
        )
        core_qt = tuple(
            f"lib{name}_{abi_spec.qt_lib_suffix}.so"
            for name in ("Qt6Core", "Qt6Gui", "Qt6Widgets")
        )
        ordered_qt = (
            ["libc++_shared.so"]
            + [x for x in core_qt if x in qt_lib_files]
            + [x for x in qt_lib_files if x not in core_qt]
        )
        wheel_pure_files, wheel_preload_libs = stage_android_wheels(
            app.android_wheels,
            cache_dir,
            jni_libs,
            ext_manifest,
            abi=abi_spec.abi,
            sha256s=app.android_wheel_sha256,
        )
        import sysconfig

        site_pkg = Path(sysconfig.get_paths()["purelib"])
        package_pyside_py_zip(
            szf,
            pzf,
            assets_dir / "pyside_py.zip",
            app.extra_site_packages,
            site_packages_dir=site_pkg,
            wheel_pure_files=wheel_pure_files,
        )

    jni_src = kit_root / "common" / "jni"
    if not jni_src.is_dir():
        raise FileNotFoundError(f"JNI source directory not found: {jni_src}")
    cmake_build = work_dir / f"cmake_{abi_spec.abi}"
    cmake_build.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            str(cmake_exe),
            "-G",
            "Ninja",
            f"-DCMAKE_MAKE_PROGRAM={ninja_exe}",
            f"-DCMAKE_TOOLCHAIN_FILE={ndk_dir / 'build' / 'cmake' / 'android.toolchain.cmake'}",
            f"-DANDROID_ABI={abi_spec.abi}",
            f"-DANDROID_PLATFORM=android-{app.min_sdk}",
            "-DANDROID_STL=c++_shared",
            "-DCMAKE_BUILD_TYPE=Release",
            f"-DAPP_LIB_NAME={app.lib_name}",
            f"-DPYTHON_INCLUDE_DIR={py_inc}",
            f"-DPYTHON_LIBRARY={py_lib}",
            "-S",
            str(jni_src),
            "-B",
            str(cmake_build),
        ],
        check=True,
    )
    subprocess.run(
        [str(cmake_exe), "--build", str(cmake_build), "--config", "Release"], check=True
    )
    out_so = cmake_build / f"lib{app.lib_name}_{abi_spec.abi}.so"
    if not out_so.is_file():
        raise FileNotFoundError(f"CMake native library output not found: {out_so}")
    shutil.copy2(out_so, jni_libs / out_so.name)

    shutil.copy2(chaquopy_stdlib, assets_dir / "python_stdlib.zip")
    package_app_zip(app, assets_dir / "app_code.zip")
    bootstrap_src = kit_root / "common" / "templates" / "bootstrap_android.py.tmpl"
    if not bootstrap_src.is_file():
        raise FileNotFoundError(f"Bootstrap template not found: {bootstrap_src}")
    shutil.copy2(bootstrap_src, assets_dir / "bootstrap_android.py")
    (assets_dir / "ext_manifest.json").write_text(
        json.dumps(ext_manifest, indent=2, sort_keys=True), encoding="utf-8"
    )
    (assets_dir / "app_meta.json").write_text(
        json.dumps(
            {
                "app_name": app.app_name,
                "entry": app.entry,
                "preload_libs": wheel_preload_libs,
            },
            indent=2,
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    stamp = hashlib.sha256(
        (assets_dir / "app_code.zip").read_bytes()
        + (assets_dir / "pyside_py.zip").read_bytes()
        + (assets_dir / "python_stdlib.zip").read_bytes()
        + (assets_dir / "bootstrap_android.py").read_bytes()
        + (assets_dir / "ext_manifest.json").read_bytes()
        + (assets_dir / "app_meta.json").read_bytes()
    ).hexdigest()[:16]
    (assets_dir / "build_stamp.txt").write_text(stamp + "\n", encoding="utf-8")

    bundled_libs = [
        "libsqlite3_python.so",
        "libcrypto_python.so",
        "libssl_python.so",
        "libpython3.14.so",
        "libpython3.so",
        "libshiboken6.abi3.so",
        "libpyside6.abi3.so",
    ]
    (res_values / "libs.xml").write_text(
        generate_libs_xml(ordered_qt, bundled_libs, abi=abi_spec.abi), encoding="utf-8"
    )
    (res_values / "colors.xml").write_text(generate_colors_xml(), encoding="utf-8")
    (res_drawable / "splash_background.xml").write_text(
        generate_splash_xml(), encoding="utf-8"
    )
    (res_drawable / "splash_icon.xml").write_text(
        generate_splash_icon_xml(), encoding="utf-8"
    )
    (res_values / "styles.xml").write_text(generate_styles_xml(), encoding="utf-8")
    (res_values_v31 / "styles.xml").write_text(
        generate_styles_v31_xml(), encoding="utf-8"
    )
    (res_xml / "backup_rules.xml").write_text(generate_backup_rules_xml(), encoding="utf-8")
    (res_xml / "data_extraction_rules.xml").write_text(
        generate_data_extraction_rules_xml(), encoding="utf-8"
    )
    (main_dir / "AndroidManifest.xml").write_text(manifest_xml, encoding="utf-8")

    act_tmpl_path = kit_root / "common" / "templates" / "BootstrapActivity.java.tmpl"
    if not act_tmpl_path.is_file():
        raise FileNotFoundError(f"Activity template not found: {act_tmpl_path}")
    act_tmpl = act_tmpl_path.read_text(encoding="utf-8")
    act_java = generate_activity_java(act_tmpl, app)
    (java_dir / f"{app.activity_class}.java").write_text(act_java, encoding="utf-8")
    if app.icon_path is not None:
        shutil.copy2(app.icon_path, res_mipmap / "ic_launcher.png")
    else:
        (res_mipmap / "ic_launcher.png").write_bytes(generate_default_icon_png())

    (gradle_dir / "settings.gradle").write_text(
        generate_settings_gradle(app), encoding="utf-8"
    )
    (gradle_dir / "build.gradle").write_text(generate_root_build_gradle(), encoding="utf-8")
    (gradle_dir / "gradle.properties").write_text(
        generate_gradle_properties(), encoding="utf-8"
    )
    wrapper_dir = gradle_dir / "gradle" / "wrapper"
    wrapper_dir.mkdir(parents=True, exist_ok=True)
    (wrapper_dir / "gradle-wrapper.properties").write_text(
        generate_gradle_wrapper_properties(), encoding="utf-8"
    )
    (gradle_dir / "local.properties").write_text(
        generate_local_properties(sdk_root), encoding="utf-8"
    )
    (app_dir / "build.gradle").write_text(
        generate_app_build_gradle(
            app,
            abi=abi_spec.abi,
            build_tools_version=build_tools.name,
            ndk_version=ndk_dir.name,
        ),
        encoding="utf-8",
    )

    is_release = keystore is not None
    genv = os.environ.copy()
    genv["JAVA_HOME"] = str(jdk_home)
    genv["ANDROID_HOME"] = str(sdk_root)
    genv["ANDROID_SDK_ROOT"] = str(sdk_root)
    genv["ANDROID_NDK_HOME"] = str(ndk_dir)
    if is_release:
        assert keystore is not None
        if not keystore.is_file():
            raise FileNotFoundError(f"Release keystore not found: {keystore}")
        ks = keystore
        alias = ks_alias
        ks_pass = os.environ.get(ks_pass_env, "")
        key_pass = (os.environ.get(key_pass_env) if key_pass_env else "") or ks_pass
        if not ks_pass:
            raise ValueError(
                "Release signing requires --ks-pass-env pointing to a non-empty environment variable."
            )
    else:
        ks = Path.home() / ".android" / "debug.keystore"
        ks_pass = "android"
        key_pass = "android"
        alias = "androiddebugkey"
        if not ks.is_file():
            ks.parent.mkdir(parents=True, exist_ok=True)
            keytool = jdk_home / "bin" / ("keytool" + host.exe_suffix)
            keytool_env = genv.copy()
            keytool_env[SIGNING_KS_PASS_ENV] = ks_pass
            keytool_env[SIGNING_KEY_PASS_ENV] = key_pass
            subprocess.run(
                keytool_debug_command(keytool=keytool, keystore=ks),
                env=keytool_env,
                check=True,
            )
    sign_env = genv.copy()
    sign_env[SIGNING_KS_PASS_ENV] = ks_pass
    sign_env[SIGNING_KEY_PASS_ENV] = key_pass

    out_apk.parent.mkdir(parents=True, exist_ok=True)
    if build_aab:
        if not is_release:
            print(
                "[WARN] --aab without --keystore signs the bundle with the debug keystore. "
                "Debug-signed AABs are for local testing only and are not accepted by Google Play; "
                "use --keystore, --ks-pass-env, and --aab for release uploads."
            )
        gradle_task = "bundleRelease" if is_release else "bundleDebug"
        subprocess.run(
            [str(gradle_cmd), gradle_task, "--no-daemon"],
            env=genv,
            cwd=gradle_dir,
            check=True,
        )
        variant = "release" if is_release else "debug"
        raw_aab = app_dir / "build" / "outputs" / "bundle" / variant / f"app-{variant}.aab"
        if not raw_aab.is_file():
            raise FileNotFoundError(f"Gradle AAB output not found: {raw_aab}")
        jarsigner = jdk_home / "bin" / ("jarsigner" + host.exe_suffix)
        sign_aab_with_jarsigner(
            jarsigner=jarsigner,
            keystore=ks,
            alias=alias,
            raw_aab=raw_aab,
            out_aab=out_apk,
            env=sign_env,
        )
        print(f"[AAB READY] {out_apk} ({out_apk.stat().st_size / (1024 * 1024):.1f} MB)")
        return out_apk

    subprocess.run(
        [str(gradle_cmd), "assembleDebug", "--no-daemon"],
        env=genv,
        cwd=gradle_dir,
        check=True,
    )
    raw_apk = app_dir / "build" / "outputs" / "apk" / "debug" / "app-debug.apk"
    if not raw_apk.is_file():
        raise FileNotFoundError(f"Gradle APK output not found: {raw_apk}")
    sign_and_verify_apk(
        host=host,
        build_tools=build_tools,
        raw_apk=raw_apk,
        out_apk=out_apk,
        keystore=ks,
        alias=alias,
        env=sign_env,
    )
    print(f"[APK READY] {out_apk} ({out_apk.stat().st_size / (1024 * 1024):.1f} MB)")

    if install_adb:
        adb = sdk_root / "platform-tools" / ("adb" + host.exe_suffix)
        if not adb.is_file():
            raise FileNotFoundError(f"adb not found: {adb}")
        subprocess.run([str(adb), "install", "-r", str(out_apk)], check=True)
        if launch:
            subprocess.run([str(adb), "shell", "am", "force-stop", app.package_name], check=False)
            subprocess.run(
                [
                    str(adb),
                    "shell",
                    "am",
                    "start",
                    "-n",
                    f"{app.package_name}/{app.package_name}.{app.activity_class}",
                ],
                check=True,
            )
    return out_apk


def _wants_builder_version(argv: list[str]) -> bool:
    if "--builder-version" in argv:
        return True
    for index, arg in enumerate(argv):
        if arg == "--version" and (
            index + 1 >= len(argv) or argv[index + 1].startswith("-")
        ):
            return True
    return False


def cli_main(host: HostSpec, argv: list[str] | None = None) -> int:
    kit_root = Path(__file__).resolve().parents[1]
    effective_argv = list(sys.argv[1:] if argv is None else argv)
    if _wants_builder_version(effective_argv):
        print(f"PySide6-Android-Native {__version__}")
        return 0
    parser = argparse.ArgumentParser(description=f"Build PySide6 Android APK natively on {host.name}.")
    parser.add_argument("--project-root", required=True, help="Target Python application root directory")
    parser.add_argument("--package-name", required=True, help="Android applicationId (e.g. org.example.app)")
    parser.add_argument("--app-name", required=True, help="Human-readable application label")
    parser.add_argument("--lib-name", default=None, help="Native shared library base name (default: last segment)")
    parser.add_argument("--activity-class", default="MainPySideActivity", help="Java activity class name")
    parser.add_argument("--package-dir", action="append", dest="package_dirs", required=True, help="Python source dir under project root")
    parser.add_argument(
        "--extra-site-package",
        action="append",
        dest="extra_site_packages",
        default=None,
        help="Explicit pure-Python site-package to bundle from the active environment (missing or native packages fail; no implicit defaults)",
    )
    parser.add_argument(
        "--android-wheel",
        action="append",
        dest="android_wheels",
        default=[],
        help="PEP 738 cp314 arm64-v8a Android wheel HTTPS URL or local path",
    )
    parser.add_argument(
        "--sha256",
        action="append",
        dest="android_wheel_sha256",
        default=[],
        metavar="HEX",
        help="SHA-256 digest for the corresponding --android-wheel (repeatable, same order)",
    )
    parser.add_argument("--entry", required=True, help="Python entrypoint module:callable (e.g. myapp.__main__:main)")
    parser.add_argument(
        "--icon",
        default=None,
        help="Square PNG launcher icon path relative to project root or absolute; a default icon is generated if omitted",
    )
    parser.add_argument("--manifest", default=None, help="Optional custom AndroidManifest.xml path")
    parser.add_argument(
        "--version",
        default="1.0.0",
        help="App versionName (default: 1.0.0); omit the value to print the builder version",
    )
    parser.add_argument("--builder-version", action="store_true", help="Print the builder version and exit")
    parser.add_argument("--version-code", type=int, default=1_000_000, help="Android versionCode")
    parser.add_argument("--abi", default="arm64-v8a", help="Target ABI tag (default: arm64-v8a; supported: arm64-v8a)")
    parser.add_argument("--compile-sdk", type=int, default=36, help="Android compileSdk (31-37; default: 36)")
    parser.add_argument("--target-sdk", type=int, default=36, help="Android targetSdk (default: 36)")
    parser.add_argument("--min-sdk", type=int, default=26, help="Android minSdk (default: 26)")
    parser.add_argument("--sdk", default=None, help="Android SDK path")
    parser.add_argument("--ndk", default=None, help="Android NDK version folder under <sdk>/ndk (or absolute path)")
    parser.add_argument("--cache-dir", default=str(host.default_cache_dir), help="Download cache directory")
    parser.add_argument("--build-dir", default=None, help="Intermediate Gradle/CMake work directory")
    parser.add_argument("--keystore", default=None, help="Release keystore path (.jks / .keystore); requires --aab")
    parser.add_argument("--ks-alias", default="release", help="Release key alias inside --keystore")
    parser.add_argument("--ks-pass-env", default="", help="Env var name holding keystore password")
    parser.add_argument("--key-pass-env", default="", help="Env var name holding key password (defaults to --ks-pass-env)")
    parser.add_argument(
        "--aab",
        action="store_true",
        help="Build an Android App Bundle (.aab) instead of .apk; without --keystore it is debug-signed for testing only",
    )
    parser.add_argument("--out", default=None, help="Output APK or AAB path")
    parser.add_argument("--install", action="store_true", help="Install APK via adb")
    parser.add_argument("--launch", action="store_true", help="Launch activity via adb after install")
    args = parser.parse_args(effective_argv)

    proj = Path(args.project_root).resolve()
    lib_name = args.lib_name or args.package_name.rsplit(".", 1)[-1]
    icon_p = (
        (proj / args.icon)
        if args.icon and not Path(args.icon).is_absolute()
        else (Path(args.icon) if args.icon else None)
    )
    manifest_p = (
        (proj / args.manifest)
        if args.manifest and not Path(args.manifest).is_absolute()
        else (Path(args.manifest) if args.manifest else None)
    )
    extra_pkgs = tuple(args.extra_site_packages or ())
    app = AppSpec(
        project_root=proj,
        package_name=args.package_name,
        app_name=args.app_name,
        lib_name=lib_name,
        activity_class=args.activity_class,
        package_dirs=tuple(args.package_dirs),
        entry=args.entry,
        icon_path=icon_p,
        manifest_path=manifest_p,
        extra_site_packages=extra_pkgs,
        android_wheels=tuple(args.android_wheels or ()),
        android_wheel_sha256=tuple(args.android_wheel_sha256 or ()),
        version_name=args.version,
        version_code=args.version_code,
        compile_sdk=args.compile_sdk,
        target_sdk=args.target_sdk,
        min_sdk=args.min_sdk,
    )
    try:
        abi = validate_abi(args.abi)
        validate_app_spec(app)
    except (ValueError, FileNotFoundError) as exc:
        parser.error(str(exc))

    suffix = "aab" if args.aab else "apk"
    build_tag = "release" if args.keystore else "debug"
    out_apk = (
        Path(args.out)
        if args.out
        else default_output_path(
            proj, app.app_name, app.version_name, abi, build_tag, suffix
        )
    )
    keystore = Path(args.keystore).resolve() if args.keystore else None
    try:
        validate_build_request(
            app=app,
            abi=abi,
            out_path=out_apk,
            build_aab=args.aab,
            keystore=keystore,
            ks_alias=args.ks_alias,
            ks_pass_env=args.ks_pass_env,
            key_pass_env=args.key_pass_env,
            install_adb=args.install,
            launch=args.launch,
        )
    except (ValueError, FileNotFoundError) as exc:
        parser.error(str(exc))

    try:
        sdk_root = find_sdk_root(host, args.sdk)
        ndk_dir = find_ndk_dir(sdk_root, args.ndk)
    except (ValueError, FileNotFoundError) as exc:
        parser.error(str(exc))
    build_apk(
        kit_root=kit_root,
        host=host,
        app=app,
        cache_dir=Path(args.cache_dir),
        sdk_root=sdk_root,
        ndk_dir=ndk_dir,
        out_apk=out_apk,
        build_dir=Path(args.build_dir) if args.build_dir else None,
        keystore=keystore,
        ks_alias=args.ks_alias,
        ks_pass_env=args.ks_pass_env,
        key_pass_env=args.key_pass_env,
        build_aab=args.aab,
        install_adb=args.install,
        launch=args.launch,
        abi=abi,
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    """Console entrypoint selecting the host implementation for the current OS."""
    kit_root = Path(__file__).resolve().parents[1]
    if str(kit_root) not in sys.path:
        sys.path.insert(0, str(kit_root))
    if os.name == "nt":
        from windows.build_apk import WINDOWS_HOST

        return cli_main(WINDOWS_HOST, argv)
    from linux.build_apk import LINUX_HOST

    return cli_main(LINUX_HOST, argv)


if __name__ == "__main__":
    raise SystemExit(main())
