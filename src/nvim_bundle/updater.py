"""Stable plugin pin updater (stdlib only).

Resolves permitted plugin stable SemVer tags, falling back to the default-branch
commit only when a plugin has no stable tags. All proposals are gathered and
validated before any pin file is written (fail closed).
"""
from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .runtime import BuildError


class PinUpdateError(BuildError):
    """A pin update or check failed before any pin write."""


_SHA40 = re.compile(r"^[0-9a-f]{40}$")
_STABLE_TAG = re.compile(r"^v?(\d+)\.(\d+)(?:\.(\d+))?$")
_GITHUB_REPO = re.compile(r"^https://github\.com/([^/]+)/([^/]+?)(?:\.git)?/?$")

# Exit codes for `update-pins --check` (documented in --help and CONTRIBUTING).
CHECK_CLEAN = 0
CHECK_DRIFT = 2


def parse_stable_semver(tag: str) -> tuple[int, int, int] | None:
    """Parse a stable SemVer tag to (major, minor, patch), else None.

    Rejects prerelease tags (any hyphen suffix) and non-numeric tags.
    Accepts an optional leading ``v`` and two or three numeric components;
    a missing patch defaults to 0. Numeric comparison must be used, never
    lexical ordering.
    """
    if "-" in tag:
        return None
    candidate = tag.strip()
    # Strip build metadata (e.g. +build) without accepting it as stable.
    if "+" in candidate:
        return None
    match = _STABLE_TAG.match(candidate)
    if match is None:
        return None
    major = int(match.group(1))
    minor = int(match.group(2))
    patch = int(match.group(3)) if match.group(3) is not None else 0
    return (major, minor, patch)


def select_highest_stable_tag(tags: list[str]) -> str | None:
    """Select the highest stable SemVer tag using numeric ordering."""
    best: str | None = None
    best_version: tuple[int, int, int] | None = None
    for tag in tags:
        version = parse_stable_semver(tag)
        if version is None:
            continue
        if best_version is None or version > best_version:
            best_version = version
            best = tag
    return best


def parse_lsremote_tags(output: str) -> dict[str, str]:
    """Parse ``git ls-remote --tags`` output to tag -> commit.

    Annotated tags resolve to their peeled commit (``^{}`` lines win over
    the tag-object line). Lightweight tags use their single line.
    """
    peeled: dict[str, str] = {}
    fallback: dict[str, str] = {}
    for line in output.splitlines():
        line = line.strip()
        if not line or "\t" not in line:
            continue
        sha, ref = line.split("\t", 1)
        if not ref.startswith("refs/tags/"):
            continue
        if ref.endswith("^{}"):
            tag = ref[len("refs/tags/") : -len("^{}")]
            peeled[tag] = sha
        else:
            tag = ref[len("refs/tags/") :]
            # Skip the pseudo-ref some servers emit; real tags handled above.
            if tag.endswith("^{}"):
                continue
            fallback.setdefault(tag, sha)
    result = dict(fallback)
    result.update(peeled)
    return result


def _validate_sha40(value: str, context: str) -> str:
    normalized = value.strip().lower()
    if _SHA40.match(normalized) is None:
        raise PinUpdateError(f"Invalid commit SHA for {context}: {value!r}")
    return normalized


def _github_repo_of(src: str) -> tuple[str, str]:
    match = _GITHUB_REPO.match(src.strip())
    if match is None:
        raise PinUpdateError(f"Unrecognized plugin source (expected GitHub): {src!r}")
    return match.group(1), match.group(2)


def _run_lsremote(args: list[str]) -> str:
    try:
        completed = subprocess.run(
            args, check=True, capture_output=True, text=True, timeout=120
        )
    except FileNotFoundError as exc:
        raise PinUpdateError("Required command was not found: git") from exc
    except subprocess.CalledProcessError as exc:
        raise PinUpdateError(f"Command failed (exit {exc.returncode}): {' '.join(args)}") from exc
    except subprocess.TimeoutExpired as exc:
        raise PinUpdateError(f"Timed out running: {' '.join(args)}") from exc
    return completed.stdout


@dataclass(frozen=True)
class PluginProposal:
    name: str
    rev: str
    tag: str | None
    fallback: bool


def _range_bounds(range_text: str) -> tuple[tuple[int, int, int], tuple[int, int, int]] | None:
    """Parse a ``1.0.0 - 2.0.0`` range to (lower, upper) inclusive-lower/exclusive-upper."""
    parts = [p.strip() for p in range_text.split("-")]
    if len(parts) != 2:
        return None
    lower = _dotted_version(parts[0])
    upper = _dotted_version(parts[1])
    if lower is None or upper is None:
        return None
    return (lower, upper)


def _dotted_version(text: str) -> tuple[int, int, int] | None:
    cleaned = text.strip().lstrip("vV")
    match = re.fullmatch(r"(\d+)\.(\d+)(?:\.(\d+))?", cleaned)
    if match is None:
        return None
    return (int(match.group(1)), int(match.group(2)), int(match.group(3) or 0))


def _tag_in_range(tag: str, range_text: str | None) -> bool:
    if range_text is None:
        return True
    bounds = _range_bounds(range_text)
    if bounds is None:
        raise PinUpdateError(f"Unrecognized compatibility range: {range_text!r}")
    version = parse_stable_semver(tag)
    if version is None:
        return False
    lower, upper = bounds
    return lower <= version < upper


def resolve_plugin_pin(
    name: str,
    src: str,
    range_text: str | None,
    *,
    lsremote=_run_lsremote,
) -> PluginProposal:
    """Resolve one plugin to a stable tag commit or default-branch fallback."""
    _github_repo_of(src)
    tags_output = lsremote(["git", "ls-remote", "--tags", src])
    tag_map = parse_lsremote_tags(tags_output)
    candidates = [tag for tag in tag_map if _tag_in_range(tag, range_text)]
    selected = select_highest_stable_tag(candidates)
    if selected is not None:
        rev = _validate_sha40(tag_map[selected], f"{name} tag {selected}")
        return PluginProposal(name=name, rev=rev, tag=selected, fallback=False)
    # Development fallback: default-branch HEAD commit, explicitly not stable.
    head_output = lsremote(["git", "ls-remote", src, "HEAD"])
    head_sha: str | None = None
    for line in head_output.splitlines():
        line = line.strip()
        if not line or "\t" not in line:
            continue
        sha, ref = line.split("\t", 1)
        if ref.strip() == "HEAD":
            head_sha = sha.strip()
            break
    if head_sha is None:
        raise PinUpdateError(f"Could not resolve default-branch HEAD for {name}")
    rev = _validate_sha40(head_sha, f"{name} HEAD")
    return PluginProposal(name=name, rev=rev, tag=None, fallback=True)


def load_lock(root: Path) -> dict:
    path = root / "nvim-pack-lock.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise PinUpdateError("Missing nvim-pack-lock.json") from exc
    except json.JSONDecodeError as exc:
        raise PinUpdateError("Malformed nvim-pack-lock.json") from exc


def render_lock(lock: dict) -> str:
    return json.dumps(lock, indent=2, sort_keys=True) + "\n"


def read_models_text(root: Path) -> str:
    path = root / "src" / "nvim_bundle" / "models.py"
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise PinUpdateError("Missing src/nvim_bundle/models.py") from exc


def render_models(text: str, blink_tag: str | None) -> str:
    if blink_tag is None:
        return text
    updated, count = re.subn(
        r'^DEFAULT_BLINK_VERSION = "[^"]*"$',
        f'DEFAULT_BLINK_VERSION = "{blink_tag}"',
        text,
        count=1,
        flags=re.MULTILINE,
    )
    if count != 1:
        raise PinUpdateError("Could not locate DEFAULT_BLINK_VERSION in models.py")
    return updated


@dataclass(frozen=True)
class PinSummary:
    plugin_changes: dict[str, tuple[str, str]]
    blink_version: str | None
    blink_changed: bool
    fallbacks: tuple[str, ...]


def gather_proposals(
    root: Path,
    *,
    lsremote=_run_lsremote,
) -> tuple[dict[str, PluginProposal], str | None]:
    """Gather and validate every proposal before any pin write."""
    lock = load_lock(root)
    plugins = lock.get("plugins")
    if not isinstance(plugins, dict) or not plugins:
        raise PinUpdateError("nvim-pack-lock.json has no plugins")
    proposals: dict[str, PluginProposal] = {}
    for name in sorted(plugins):
        entry = plugins[name]
        if not isinstance(entry, dict):
            raise PinUpdateError(f"Malformed lock entry for {name}")
        src = entry.get("src")
        if not isinstance(src, str) or not src:
            raise PinUpdateError(f"Missing source for {name}")
        # Preserve the existing source value exactly; resolution uses a copy.
        range_text = entry.get("version")
        if range_text is not None and not isinstance(range_text, str):
            raise PinUpdateError(f"Unrecognized compatibility range for {name}")
        proposal = resolve_plugin_pin(name, src, range_text, lsremote=lsremote)
        proposals[name] = proposal
    blink_entry = plugins.get("blink.cmp")
    blink_tag: str | None = None
    if isinstance(blink_entry, dict):
        blink_proposal = proposals.get("blink.cmp")
        if blink_proposal is None:
            raise PinUpdateError("Missing blink.cmp proposal")
        if blink_proposal.fallback or blink_proposal.tag is None:
            raise PinUpdateError("No stable 1.x blink.cmp release available")
        blink_tag = blink_proposal.tag
    return proposals, blink_tag


def _lock_with_proposals(lock: dict, proposals: dict[str, PluginProposal]) -> dict:
    updated: dict = {"plugins": {}}
    for name in sorted(lock["plugins"]):
        entry = dict(lock["plugins"][name])
        proposal = proposals[name]
        entry["rev"] = proposal.rev
        updated["plugins"][name] = entry
    # Preserve any top-level lock keys beyond "plugins" deterministically.
    for key in sorted(lock):
        if key != "plugins":
            updated[key] = lock[key]
    # Reorder so "plugins" stays first for the established file layout.
    ordered: dict = {}
    if "plugins" in updated:
        ordered["plugins"] = updated.pop("plugins")
    ordered.update(updated)
    return ordered


def update_pins(
    root: Path,
    *,
    lsremote=_run_lsremote,
) -> PinSummary:
    """Resolve, validate, then write deterministic pin files."""
    proposals, blink_tag = gather_proposals(root, lsremote=lsremote)
    lock = load_lock(root)
    models_text = read_models_text(root)
    new_models = render_models(models_text, blink_tag)
    blink_changed = new_models != models_text
    new_lock_text = render_lock(_lock_with_proposals(lock, proposals))
    old_lock_text = (root / "nvim-pack-lock.json").read_text(encoding="utf-8")

    plugin_changes: dict[str, tuple[str, str]] = {}
    for name, proposal in proposals.items():
        old_rev = str(lock["plugins"][name].get("rev", ""))
        if old_rev.lower() != proposal.rev.lower():
            plugin_changes[name] = (old_rev, proposal.rev)
        _validate_sha40(proposal.rev, proposal.name)
    json.loads(new_lock_text)
    compile(new_models, "models.py", "exec")

    if new_lock_text != old_lock_text:
        (root / "nvim-pack-lock.json").write_text(new_lock_text, encoding="utf-8")
    if blink_changed:
        (root / "src" / "nvim_bundle" / "models.py").write_text(new_models, encoding="utf-8")

    return PinSummary(
        plugin_changes=plugin_changes,
        blink_version=blink_tag,
        blink_changed=blink_changed,
        fallbacks=tuple(sorted(n for n, p in proposals.items() if p.fallback)),
    )


def check_pins(
    root: Path,
    *,
    lsremote=_run_lsremote,
) -> tuple[bool, str]:
    """Report drift without writing. Returns (in_sync, report)."""
    proposals, blink_tag = gather_proposals(root, lsremote=lsremote)
    lock = load_lock(root)
    models_text = read_models_text(root)
    new_models = render_models(models_text, blink_tag)
    new_lock_text = render_lock(_lock_with_proposals(lock, proposals))
    old_lock_text = (root / "nvim-pack-lock.json").read_text(encoding="utf-8")
    details: list[str] = []
    if new_models != models_text:
        details.append(f"models.py needs Blink native version {blink_tag}")
    for name, proposal in sorted(proposals.items()):
        old_rev = str(lock["plugins"][name].get("rev", ""))
        if old_rev.lower() != proposal.rev.lower():
            if proposal.fallback:
                details.append(f"{name}: {old_rev[:12]} -> {proposal.rev[:12]} (default-branch fallback)")
            elif proposal.tag is not None:
                details.append(f"{name}: {old_rev[:12]} -> {proposal.rev[:12]} ({proposal.tag})")
            else:
                details.append(f"{name}: {old_rev[:12]} -> {proposal.rev[:12]}")
    if new_lock_text != old_lock_text and not details:
        details.append("nvim-pack-lock.json needs deterministic rewrite")
    if not details:
        return True, "pins are in sync"
    lines = ["pin drift detected:"] + [f"- {item}" for item in details]
    if any(p.fallback for p in proposals.values()):
        lines.append("note: fallback entries track default-branch commits, not stable tags")
    return False, "\n".join(lines)
