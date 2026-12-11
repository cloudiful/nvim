from __future__ import annotations

import gzip
import json
import os
import re
import shutil
import tarfile
import tempfile
import zipfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from .download import download_checked
from .models import NVIM_ASSETS, TREE_SITTER_ASSETS
from .runtime import BuildError, append_github_path, host_key, require_tools, run


def _release_asset(repo: str, archive: str, version: str | None) -> tuple[str, str, str]:
    endpoint = "latest"
    if version and version != "latest":
        tag = version if version.startswith("v") else f"v{version}"
        endpoint = "tags/" + quote(tag, safe="")
    url = f"https://api.github.com/repos/{repo}/releases/{endpoint}"
    headers = {
        "User-Agent": "nvim-bundle/0.1",
        "Accept": "application/vnd.github+json",
    }
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with urlopen(Request(url, headers=headers), timeout=60) as response:
            release = json.load(response)
    except HTTPError as exc:
        raise BuildError(f"GitHub release request failed for {repo} (HTTP {exc.code})") from exc
    except (OSError, URLError, ValueError) as exc:
        raise BuildError(f"Could not resolve release for {repo}: {exc}") from exc
    if not isinstance(release, dict) or release.get("draft") or release.get("prerelease"):
        raise BuildError(f"Expected a stable release for {repo}")
    tag = release.get("tag_name")
    assets = release.get("assets")
    if not isinstance(tag, str) or not tag or not isinstance(assets, list):
        raise BuildError(f"Malformed release metadata for {repo}")
    for asset in assets:
        if not isinstance(asset, dict) or asset.get("name") != archive:
            continue
        digest = asset.get("digest")
        download_url = asset.get("browser_download_url")
        if not isinstance(digest, str) or re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest) is None:
            raise BuildError(f"Missing or malformed SHA-256 for {repo}/{tag}/{archive}")
        if not isinstance(download_url, str) or not download_url.startswith(
            f"https://github.com/{repo}/releases/download/"
        ):
            raise BuildError(f"Invalid release asset URL for {repo}/{tag}/{archive}")
        return tag, download_url, digest.removeprefix("sha256:").lower()
    raise BuildError(f"Missing release asset {archive} in {repo}/{tag}")


def _extract_archive(archive: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    if archive.name.endswith(".tar.gz"):
        with tarfile.open(archive, "r:gz") as stream:
            stream.extractall(destination, filter="data")
    elif archive.name.endswith(".zip"):
        with zipfile.ZipFile(archive) as stream:
            stream.extractall(destination)
    else:
        raise BuildError(f"Unsupported archive: {archive.name}")


def _find_binary(root: Path, name: str) -> Path:
    matches = sorted(path for path in root.rglob(name) if path.is_file())
    if len(matches) != 1:
        raise BuildError(f"Expected one {name} under {root}, found {len(matches)}")
    return matches[0]


def install_nvim(root: Path, version: str | None = None) -> Path:
    asset = NVIM_ASSETS.get(host_key())
    if asset is None:
        system, machine = host_key()
        raise BuildError(f"Unsupported Neovim host: {system}/{machine}")
    tag, url, checksum = _release_asset("neovim/neovim", asset.archive, version)

    host_dir = root / ".build" / "host" / "nvim"
    host_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=host_dir.parent) as temporary:
        temporary_path = Path(temporary)
        archive = temporary_path / asset.archive
        download_checked(url, archive, checksum)
        extracted = temporary_path / "extracted"
        _extract_archive(archive, extracted)
        shutil.rmtree(host_dir, ignore_errors=True)
        shutil.copytree(extracted, host_dir)

    binary = _find_binary(host_dir, asset.binary)
    binary.chmod(binary.stat().st_mode | 0o111)
    append_github_path(binary.parent)
    print(f"Installed Neovim {tag} at {binary}")
    result = run([binary, "--version"], capture_output=True)
    print("\n".join(result.stdout.splitlines()[:3]))
    return binary


def install_tree_sitter(version: str | None = None, *, root: Path) -> Path:
    asset = TREE_SITTER_ASSETS.get(host_key())
    if asset is None:
        system, machine = host_key()
        raise BuildError(f"Unsupported Tree-sitter CLI host: {system}/{machine}")
    tag, url, checksum = _release_asset("tree-sitter/tree-sitter", asset.archive, version)

    tools_dir = root / ".build" / "tools"
    tools_dir.mkdir(parents=True, exist_ok=True)
    binary = tools_dir / asset.binary
    with tempfile.TemporaryDirectory(dir=tools_dir) as temporary:
        temporary_path = Path(temporary)
        archive = temporary_path / asset.archive
        download_checked(url, archive, checksum)
        if archive.name.endswith(".gz"):
            with gzip.open(archive, "rb") as source, binary.open("wb") as destination:
                shutil.copyfileobj(source, destination)
        else:
            raise BuildError(f"Unsupported Tree-sitter archive: {archive.name}")

    binary.chmod(binary.stat().st_mode | 0o111)
    append_github_path(tools_dir)
    print(f"Installed Tree-sitter CLI {tag} at {binary}")
    require_tools(str(binary))
    run([binary, "--version"])
    return binary
