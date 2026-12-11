from __future__ import annotations

from dataclasses import dataclass


PROFILES = ("core", "full")


@dataclass(frozen=True)
class Target:
    name: str
    rust_triple: str
    blink_extension: str
    blink_library: str
    zig_target: str | None = None
    tool_asset_name: str | None = None

    @property
    def is_linux_musl(self) -> bool:
        return self.name.startswith("linux-") and self.name.endswith("-musl")

    @property
    def is_linux_gnu(self) -> bool:
        return self.name.startswith("linux-") and self.name.endswith("-gnu")

    @property
    def tool_target(self) -> str:
        return self.tool_asset_name or self.name


def validate_profile(value: str) -> str:
    if value not in PROFILES:
        raise ValueError(f"Unsupported bundle profile: {value}")
    return value


TARGETS = {
    "linux-x86_64-musl": Target(
        name="linux-x86_64-musl",
        rust_triple="x86_64-unknown-linux-musl",
        blink_extension=".so",
        blink_library="libblink_cmp_fuzzy.so",
        zig_target="x86_64-linux-musl",
    ),
    "linux-aarch64-musl": Target(
        name="linux-aarch64-musl",
        rust_triple="aarch64-unknown-linux-musl",
        blink_extension=".so",
        blink_library="libblink_cmp_fuzzy.so",
        zig_target="aarch64-linux-musl",
    ),
    "linux-x86_64-gnu": Target(
        name="linux-x86_64-gnu",
        rust_triple="x86_64-unknown-linux-gnu",
        blink_extension=".so",
        blink_library="libblink_cmp_fuzzy.so",
        tool_asset_name="linux-x86_64-musl",
    ),
    "linux-aarch64-gnu": Target(
        name="linux-aarch64-gnu",
        rust_triple="aarch64-unknown-linux-gnu",
        blink_extension=".so",
        blink_library="libblink_cmp_fuzzy.so",
        tool_asset_name="linux-aarch64-musl",
    ),
    "macos-arm64": Target(
        name="macos-arm64",
        rust_triple="aarch64-apple-darwin",
        blink_extension=".dylib",
        blink_library="libblink_cmp_fuzzy.dylib",
    ),
    "windows-x86_64": Target(
        name="windows-x86_64",
        rust_triple="x86_64-pc-windows-msvc",
        blink_extension=".dll",
        blink_library="blink_cmp_fuzzy.dll",
    ),
}

DEFAULT_BLINK_VERSION = "v1.10.2"
DEFAULT_TREE_SITTER_SOURCE = "https://github.com/nvim-treesitter/nvim-treesitter.git"
DEFAULT_BLINK_RELEASE_BASE = "https://github.com/Saghen/blink.cmp/releases/download"


@dataclass(frozen=True)
class HostAsset:
    archive: str
    binary: str


NVIM_ASSETS = {
    ("Linux", "x86_64"): HostAsset("nvim-linux-x86_64.tar.gz", "nvim"),
    ("Linux", "aarch64"): HostAsset("nvim-linux-arm64.tar.gz", "nvim"),
    ("Darwin", "arm64"): HostAsset("nvim-macos-arm64.tar.gz", "nvim"),
    ("Windows", "x86_64"): HostAsset("nvim-win64.zip", "nvim.exe"),
}

TREE_SITTER_ASSETS = {
    ("Linux", "x86_64"): HostAsset("tree-sitter-linux-x64.gz", "tree-sitter"),
    ("Linux", "aarch64"): HostAsset("tree-sitter-linux-arm64.gz", "tree-sitter"),
    ("Darwin", "arm64"): HostAsset("tree-sitter-macos-arm64.gz", "tree-sitter"),
    ("Windows", "x86_64"): HostAsset("tree-sitter-windows-x64.gz", "tree-sitter.exe"),
}
