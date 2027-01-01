"""Pinned PocketBase release manifest (version + sha256 per platform asset).

Fetched from the GitHub release metadata once and pinned here so the
Download button never pulls an unverified or silently-changed binary.
"""

from __future__ import annotations

import platform
import sys
from typing import Dict, Optional

PB_VERSION = "0.40.6"
PB_TAG = "v0.40.6"
PB_REPO = "pocketbase/pocketbase"

ASSETS: Dict[str, Dict[str, str]] = {
    "windows_amd64": {
        "asset": "pocketbase_0.40.6_windows_amd64.zip",
        "sha256": "33a2a1d255cadded77346fc7f5de37dca21ba4bad0d9cae0235a50b3b703d6d9",
    },
    "windows_arm64": {
        "asset": "pocketbase_0.40.6_windows_arm64.zip",
        "sha256": "7ca50a72b768965f0da194b907d2a1e8865e614cdbebb27fa64ca7ff1d7f5182",
    },
    "darwin_amd64": {
        "asset": "pocketbase_0.40.6_darwin_amd64.zip",
        "sha256": "970464cfdb8faf0ad57e0b6b806fd85e81f99cb78000a1c9f78cdcb1b36d4b7a",
    },
    "darwin_arm64": {
        "asset": "pocketbase_0.40.6_darwin_arm64.zip",
        "sha256": "7f2f7544e9ee5994ab69f84b22a4ab9a3bcfed58c1dad7206d05ebeb753f968b",
    },
    "linux_amd64": {
        "asset": "pocketbase_0.40.6_linux_amd64.zip",
        "sha256": "0e1f609158ed945f809f8a02ae012aa0427129c66ebb63c1aee76f2c0309373f",
    },
    "linux_arm64": {
        "asset": "pocketbase_0.40.6_linux_arm64.zip",
        "sha256": "d22c66ceb67ca92b7d767f36d826e848a276bcfa3c197ead20bf87c42208984f",
    },
    "linux_armv7": {
        "asset": "pocketbase_0.40.6_linux_armv7.zip",
        "sha256": "33f1145b80531df8ecca8f6d90387f6f661e1169e313689fbb070d5ee21621c0",
    },
    "linux_ppc64le": {
        "asset": "pocketbase_0.40.6_linux_ppc64le.zip",
        "sha256": "6578cc6aca9caa1104aab466ee57580ee116b5e0e75bb92a2e93345847b644a4",
    },
    "linux_s390x": {
        "asset": "pocketbase_0.40.6_linux_s390x.zip",
        "sha256": "c6a6fa7b9cef2f8af095270b0e64818d398a02309897536474e9c3c661465bb3",
    },
}


def platform_key(system: Optional[str] = None, machine: Optional[str] = None) -> Optional[str]:
    """Map the running platform to an ASSETS key, or None if unsupported."""
    system = (system or sys.platform).lower()
    machine = (machine or platform.machine()).lower()

    if system.startswith("win"):
        os_name = "windows"
    elif system == "darwin":
        os_name = "darwin"
    elif system.startswith("linux"):
        os_name = "linux"
    else:
        return None

    if machine in ("amd64", "x86_64", "x64"):
        arch = "amd64"
    elif machine in ("arm64", "aarch64"):
        arch = "arm64"
    elif machine in ("armv7l", "armv7", "arm"):
        arch = "armv7"
    elif machine in ("ppc64le", "s390x"):
        arch = machine
    else:
        return None

    key = f"{os_name}_{arch}"
    return key if key in ASSETS else None


def download_url(key: str) -> str:
    return f"https://github.com/{PB_REPO}/releases/download/{PB_TAG}/{ASSETS[key]['asset']}"
