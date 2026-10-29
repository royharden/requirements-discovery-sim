"""One SHA-256 manifest implementation for immutable evaluator export bundles.

This module never grants data admission: a matching manifest proves byte identity,
not custody, validity, safety, or authority to execute an evaluation.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
from typing import Any, Mapping


MANIFEST_VERSION = "reqsim-sha256-v1"
_DIGEST = re.compile(r"[0-9a-f]{64}\Z")


class ManifestError(ValueError):
    """Malformed manifest, unsafe path, or unsupported bundle entry."""


def _name(value: str) -> str:
    if not isinstance(value, str) or not value or "\\" in value or ":" in value:
        raise ManifestError("manifest paths must be nonempty POSIX relative paths")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in ("", ".", "..") for part in value.split("/")):
        raise ManifestError(f"unsafe manifest path: {value!r}")
    if any(ord(char) < 32 for char in value):
        raise ManifestError("control characters in manifest path")
    return value


def _root(root: str | Path) -> Path:
    path = Path(root)
    if not path.exists() or _is_reparse(path) or not path.is_dir():
        raise ManifestError("bundle root must be an existing non-reparse directory")
    return path.resolve()


def _is_reparse(path: Path) -> bool:
    junction_check = getattr(path, "is_junction", None)
    return (path.is_symlink()
            or (junction_check is not None and junction_check())
            or bool(getattr(path.lstat(), "st_file_attributes", 0) & 0x400))


def _inventory(root: Path, manifest_name: str) -> dict[str, Path]:
    entries: dict[str, Path] = {}
    pending = [root]
    while pending:
        directory = pending.pop()
        for path in sorted(directory.iterdir()):
            name = _name(path.relative_to(root).as_posix())
            # Check before descending: junctions must never escape inventory root.
            if _is_reparse(path):
                raise ManifestError(f"symlink/junction/reparse entry forbidden: {name}")
            if not path.resolve().is_relative_to(root):
                raise ManifestError(f"resolved bundle entry escapes root: {name}")
            if path.is_dir():
                pending.append(path)
            elif not path.is_file():
                raise ManifestError(f"unsupported bundle entry: {name}")
            elif name != manifest_name:
                entries[name] = path
    return dict(sorted(entries.items()))


def file_sha256(path: str | Path) -> str:
    """Hash a file in bounded chunks; callers choose the permitted input root."""
    digest = sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_manifest(manifest: Mapping[str, Any]) -> dict[str, str]:
    if set(manifest) != {"version", "files"} or manifest["version"] != MANIFEST_VERSION:
        raise ManifestError("unsupported manifest version or fields")
    files = manifest["files"]
    if not isinstance(files, Mapping):
        raise ManifestError("manifest files must be a path-to-SHA256 object")
    result: dict[str, str] = {}
    folded: set[str] = set()
    for name, digest in files.items():
        _name(name)
        if name.casefold() in folded:
            raise ManifestError("case-ambiguous duplicate manifest path")
        folded.add(name.casefold())
        if not isinstance(digest, str) or _DIGEST.fullmatch(digest) is None:
            raise ManifestError(f"invalid SHA256 for {name!r}")
        result[name] = digest
    return result


def build_manifest(
    root: str | Path, *, manifest_name: str = "MANIFEST.sha256"
) -> dict[str, Any]:
    """Hash every regular bundle file except the one exact manifest path."""
    name = _name(manifest_name)
    files = _inventory(_root(root), name)
    manifest = {"version": MANIFEST_VERSION,
                "files": {key: file_sha256(path) for key, path in files.items()}}
    validate_manifest(manifest)
    return manifest


def manifest_json(manifest: Mapping[str, Any]) -> str:
    files = validate_manifest(manifest)
    return json.dumps({"version": MANIFEST_VERSION, "files": files},
                      sort_keys=True, ensure_ascii=True, separators=(",", ":")) + "\n"


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ManifestError(f"duplicate JSON key: {key!r}")
        result[key] = value
    return result


def load_manifest(path: str | Path) -> dict[str, Any]:
    with Path(path).open("r", encoding="utf-8") as stream:
        value = json.load(stream, object_pairs_hook=_unique_object)
    if not isinstance(value, dict):
        raise ManifestError("manifest must be an object")
    validate_manifest(value)
    return value


@dataclass(frozen=True)
class IntegrityIssue:
    code: str  # MISSING_FILE | EXTRA_FILE | HASH_MISMATCH
    path: str
    expected: str | None = None
    actual: str | None = None


@dataclass(frozen=True)
class IntegrityResult:
    issues: tuple[IntegrityIssue, ...]
    checked_files: int

    @property
    def ok(self) -> bool:
        return not self.issues


def verify_manifest(
    root: str | Path,
    manifest: Mapping[str, Any],
    *,
    manifest_name: str = "MANIFEST.sha256",
) -> IntegrityResult:
    """Compare complete inventory and hashes without modifying any input bytes.

    Deleted, unlisted and changed files have distinct codes. Unsafe paths and
    symlinks fail closed with ManifestError rather than being silently ignored.
    """
    name = _name(manifest_name)
    expected = validate_manifest(manifest)
    if name in expected:
        raise ManifestError("manifest cannot include its own file")
    actual = _inventory(_root(root), name)
    issues: list[IntegrityIssue] = []
    for missing in sorted(expected.keys() - actual.keys()):
        issues.append(IntegrityIssue("MISSING_FILE", missing, expected[missing]))
    for extra in sorted(actual.keys() - expected.keys()):
        issues.append(IntegrityIssue("EXTRA_FILE", extra))
    shared = expected.keys() & actual.keys()
    for key in sorted(shared):
        digest = file_sha256(actual[key])
        if digest != expected[key]:
            issues.append(IntegrityIssue("HASH_MISMATCH", key, expected[key], digest))
    return IntegrityResult(tuple(issues), len(shared))
