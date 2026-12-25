"""Windows host entrypoint for PySide6-Android-Native."""

from __future__ import annotations

import os
import sys
from pathlib import Path

KIT_ROOT = Path(__file__).resolve().parents[1]
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from common.builder_core import HostSpec, cli_main

WINDOWS_HOST = HostSpec(
    name="Windows",
    llvm_host="windows-x86_64",
    exe_suffix=".exe",
    apksigner_name="apksigner.bat",
    gradle_name="gradle.bat",
    default_sdk_paths=(
        Path(os.environ.get("LOCALAPPDATA", "")) / "Android" / "Sdk",
    ),
    default_gradle_paths=(),
    default_cache_dir=Path(os.environ.get("LOCALAPPDATA", ".")) / "PySide6AndroidNativeCache",
    default_gradle_roots=(
        Path(r"C:\Gradle"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Gradle",
        Path(os.environ.get("ProgramFiles", "")) / "Gradle",
    ),
    default_jdk_paths=(
        Path(r"C:\Program Files\Android\Android Studio\jbr"),
    ),
    default_jdk_roots=(
        Path(r"C:\Program Files\Java"),
        Path(r"C:\Program Files\Eclipse Adoptium"),
        Path(r"C:\Program Files\Microsoft"),
        Path(r"C:\Program Files\Zulu"),
        Path(r"C:\Program Files\BellSoft"),
        Path(r"C:\Program Files\Amazon Corretto"),
        Path(r"C:\Program Files\Android"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Eclipse Adoptium",
        Path.home() / ".jdks",
    ),
)


if __name__ == "__main__":
    raise SystemExit(cli_main(WINDOWS_HOST))
