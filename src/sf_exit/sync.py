"""Mirror an export folder to and from cloud storage: ``sf-exit push`` / ``sf-exit pull``.

Destinations are URLs: ``s3://bucket/acme``, ``gs://bucket/acme``, ``az://container/acme``,
``sftp://host/path``, or a plain folder (a NAS, a synced drive). Cloud schemes go through
fsspec (``pip install "sf-exit[s3]"`` / ``[gcs]`` / ``[azure]``); plain folders need nothing.

Only what changed is transferred. The destination keeps a ``.sf-exit-sync.json`` listing every
file's size and SHA-256; a file whose local size and modification time match the last push is
not even re-hashed, so a nightly push of a large backup uploads tonight's CSVs and nothing else.
``manifest.json`` and the sync listing are written last, so an interrupted push never looks
complete.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import json
import os
import shutil
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

SYNC_FILE = ".sf-exit-sync.json"
SKIP_DIRS = {".sf-exit"}  # the local browse index: rebuilt on demand, machine-specific
LAST = ("manifest.json",)  # written after everything else
EXTRAS = {"s3": "s3", "s3a": "s3", "gs": "gcs", "gcs": "gcs", "az": "azure", "abfs": "azure",
          "abfss": "azure", "adl": "azure"}


class SyncError(Exception):
    pass


@dataclass
class SyncResult:
    transferred: List[str] = field(default_factory=list)
    unchanged: int = 0
    deleted: List[str] = field(default_factory=list)
    bytes: int = 0
    dry_run: bool = False


class _LocalFS:
    """The handful of fsspec calls we use, for plain folders when fsspec isn't installed."""

    def _p(self, path: str) -> Path:
        return Path(path)

    def exists(self, path: str) -> bool:
        return self._p(path).exists()

    def cat_file(self, path: str) -> bytes:
        return self._p(path).read_bytes()

    def pipe_file(self, path: str, data: bytes) -> None:
        p = self._p(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".part")
        tmp.write_bytes(data)
        os.replace(tmp, p)

    def put_file(self, lpath: str, rpath: str) -> None:
        p = self._p(rpath)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".part")
        shutil.copyfile(lpath, tmp)
        os.replace(tmp, p)

    def get_file(self, rpath: str, lpath: str) -> None:
        shutil.copyfile(rpath, lpath)

    def rm_file(self, path: str) -> None:
        self._p(path).unlink(missing_ok=True)

    def find(self, path: str, detail: bool = True) -> Dict[str, Dict]:
        root = self._p(path)
        if not root.exists():
            return {}
        return {str(p): {"size": p.stat().st_size} for p in root.rglob("*") if p.is_file()}


def open_fs(url: str) -> Tuple[object, str]:
    """(filesystem, root path) for a destination URL or folder."""
    scheme = url.split("://", 1)[0].lower() if "://" in url else ""
    if scheme in ("", "file", "local") and not _has_fsspec():
        root = url.split("://", 1)[1] if scheme else url
        return _LocalFS(), str(Path(root).expanduser().resolve())
    try:
        import fsspec
    except ImportError:
        extra = EXTRAS.get(scheme, "cloud")
        raise SyncError(f"{scheme}:// needs fsspec: pip install \"sf-exit[{extra}]\"") from None
    try:
        fs, root = fsspec.core.url_to_fs(url)
    except ImportError as exc:  # fsspec is there but the backend (s3fs, gcsfs, adlfs…) isn't
        extra = EXTRAS.get(scheme, "cloud")
        raise SyncError(f"{scheme}:// needs an extra package ({exc}). "
                        f"Try: pip install \"sf-exit[{extra}]\"") from None
    except ValueError as exc:
        raise SyncError(str(exc)) from None
    return fs, root.rstrip("/")


def _has_fsspec() -> bool:
    try:
        import fsspec  # noqa: F401
    except ImportError:
        return False
    return True


def _join(root: str, rel: str) -> str:
    return f"{root}/{rel}" if root else rel


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def local_files(export: Path) -> Dict[str, Path]:
    out: Dict[str, Path] = {}
    for p in sorted(export.rglob("*")):
        rel = p.relative_to(export).as_posix()
        if not p.is_file() or rel.split("/")[0] in SKIP_DIRS or rel == SYNC_FILE or rel.endswith(".part"):
            continue
        out[rel] = p
    return out


def _read_listing(fs, root: str) -> Dict[str, Dict]:
    path = _join(root, SYNC_FILE)
    try:
        if not fs.exists(path):
            return {}
        data = json.loads(fs.cat_file(path))
    except (OSError, ValueError):
        return {}
    return data.get("files", {}) if isinstance(data, dict) else {}


def _write_listing(fs, root: str, files: Dict[str, Dict]) -> None:
    body = {"tool": "sf-exit", "updated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "files": dict(sorted(files.items()))}
    fs.pipe_file(_join(root, SYNC_FILE), json.dumps(body, indent=1).encode())


def _put(fs, lpath: str, rpath: str) -> None:
    parent = rpath.rsplit("/", 1)[0]
    if parent and hasattr(fs, "makedirs"):
        with contextlib.suppress(OSError):
            fs.makedirs(parent, exist_ok=True)  # local and SFTP need it; object stores ignore it
    fs.put_file(lpath, rpath)


def _ordered(paths: List[str]) -> Tuple[List[str], List[str]]:
    first = [p for p in paths if p not in LAST]
    return first, [p for p in paths if p in LAST]


def _run(jobs: List[str], work: Callable[[str], None], workers: int,
         on_file: Optional[Callable[[str], None]]) -> None:
    if not jobs:
        return
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {pool.submit(work, j): j for j in jobs}
        for fut in as_completed(futures):
            fut.result()
            if on_file:
                on_file(futures[fut])


def push(export: Path, url: str, delete: bool = False, dry_run: bool = False, workers: int = 8,
         on_file: Optional[Callable[[str], None]] = None,
         on_plan: Optional[Callable[[int, int], None]] = None) -> SyncResult:
    """Upload what changed in ``export`` since the last push to ``url``."""
    export = Path(export)
    if not (export / "manifest.json").exists():
        raise SyncError(f"{export} doesn't look like an sf-exit export (no manifest.json)")
    fs, root = open_fs(url)
    remote = _read_listing(fs, root)
    local = local_files(export)
    res = SyncResult(dry_run=dry_run)
    listing: Dict[str, Dict] = {}
    todo: List[str] = []
    for rel, p in local.items():
        st = p.stat()
        prev = remote.get(rel)
        if prev and prev.get("size") == st.st_size and prev.get("mtime_ns") == st.st_mtime_ns:
            listing[rel] = prev
            res.unchanged += 1
            continue
        digest = _sha256(p)
        entry = {"size": st.st_size, "sha256": digest, "mtime_ns": st.st_mtime_ns}
        listing[rel] = entry
        if prev and prev.get("sha256") == digest:
            res.unchanged += 1  # touched but identical: just remember the new mtime
            continue
        todo.append(rel)
        res.bytes += st.st_size
    if delete:
        existing = set(remote)
        with contextlib.suppress(OSError):
            existing |= {_rel(root, k) for k in fs.find(root, detail=True)}
        res.deleted = sorted(r for r in existing - set(local) - {SYNC_FILE} if r and not r.endswith(".part"))
    if on_plan:
        on_plan(len(todo), res.bytes)
    first, last = _ordered(todo)
    res.transferred = first + last
    if dry_run:
        return res
    _run(first, lambda rel: _put(fs, str(local[rel]), _join(root, rel)), workers, on_file)
    _run(last, lambda rel: _put(fs, str(local[rel]), _join(root, rel)), 1, on_file)
    for rel in res.deleted:
        fs.rm_file(_join(root, rel))
    _write_listing(fs, root, listing)
    return res


def _rel(root: str, path: str) -> str:
    path = path.replace("\\", "/")
    r = root.replace("\\", "/").rstrip("/")
    return path[len(r) + 1:] if path.startswith(r + "/") else path


def pull(url: str, export: Path, delete: bool = False, dry_run: bool = False, workers: int = 8,
         on_file: Optional[Callable[[str], None]] = None,
         on_plan: Optional[Callable[[int, int], None]] = None) -> SyncResult:
    """Download what differs from ``url`` into ``export`` (a fresh folder or an older copy)."""
    export = Path(export)
    fs, root = open_fs(url)
    remote = _read_listing(fs, root)
    if not remote:
        try:
            found = fs.find(root, detail=True)
        except (OSError, FileNotFoundError):
            found = {}
        remote = {_rel(root, k): {"size": v.get("size")} for k, v in found.items()}
        remote.pop(SYNC_FILE, None)
    if "manifest.json" not in remote:
        raise SyncError(f"no sf-exit export at {url} (no manifest.json)")
    res = SyncResult(dry_run=dry_run)
    todo: List[str] = []
    for rel, entry in remote.items():
        if rel.split("/")[0] in SKIP_DIRS or ".." in rel.split("/"):
            continue
        p = export / rel
        if (p.exists() and p.stat().st_size == entry.get("size")
                and (not entry.get("sha256") or _sha256(p) == entry["sha256"])):
            res.unchanged += 1
            continue
        todo.append(rel)
        res.bytes += entry.get("size") or 0
    if delete and export.exists():
        res.deleted = sorted(set(local_files(export)) - set(remote))
    if on_plan:
        on_plan(len(todo), res.bytes)
    first, last = _ordered(todo)
    res.transferred = first + last
    if dry_run:
        return res

    def get(rel: str) -> None:
        dest = export / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".part")
        fs.get_file(_join(root, rel), str(tmp))
        sha = remote[rel].get("sha256")
        if sha and _sha256(tmp) != sha:
            tmp.unlink(missing_ok=True)
            raise SyncError(f"{rel}: checksum mismatch after download")
        os.replace(tmp, dest)

    _run(first, get, workers, on_file)
    _run(last, get, 1, on_file)
    for rel in res.deleted:
        (export / rel).unlink(missing_ok=True)
    return res
