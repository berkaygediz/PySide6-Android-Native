"""Linux (Fedora/Debian/Arch) host entrypoint for PySide6-Android-Native."""

from __future__ import annotations

import sys
from pathlib import Path

KIT_ROOT = Path(__file__).resolve().parents[1]
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from common.builder_core import HostSpec, cli_main

LINUX_HOST = HostSpec(
    name="Linux",
    llvm_host="linux-x86_64",
    exe_suffix="",
    apksigner_name="apksigner",
    gradle_name="gradle",
    default_sdk_paths=(
        Path.home() / "Android" / "Sdk",
        Path("/opt/android-sdk"),
    ),
    default_gradle_paths=(
        Path("/opt/gradle/gradle-9.9.4/bin/gradle"),
        Path("/opt/gradle/gradle-8.9/bin/gradle"),
        Path("/usr/bin/gradle"),
    ),
    default_cache_dir=Path.home() / ".cache" / "pyside6-android-native",
)


if __name__ == "__main__":
    raise SystemExit(cli_main(LINUX_HOST))
