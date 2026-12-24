#!/usr/bin/env python3
"""Mirror the SimMC squaremap tile layer (and world settings) onto this server.

Run every 5 minutes from cron. Uses HTTP keep-alive + HEAD scans so unchanged
tiles are only compared by ETag, and only changed/new tiles are downloaded.
"""
from __future__ import annotations

import fcntl
import http.client
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

SOURCE_HOST = "texture.simpfun.cn"
SOURCE_PORT = 44565
WORLD = "minecraft_overworld"

BASE_DIR = Path(__file__).resolve().parent
OUT_DIR = BASE_DIR / "mapdata"
TILES_DIR = OUT_DIR / "tiles"
ICONS_DIR = OUT_DIR / "images" / "icon" / "registered"
MANIFEST_PATH = OUT_DIR / "manifest.json"
LOCK_PATH = OUT_DIR / "sync.lock"

MAX_ZOOM = 3
# (start, end) exclusive per zoom; discovered tile inventory fits well inside.
GRIDS = {
    3: (-2, 65),
    2: (-2, 35),
    1: (-2, 19),
    0: (-2, 11),
}
WORKERS = 24
RETRIES = 3

_tls = threading.local()


def log(msg: str) -> None:
    print(time.strftime("%Y-%m-%d %H:%M:%S"), msg, flush=True)


def get_conn() -> http.client.HTTPConnection:
    c = getattr(_tls, "conn", None)
    if c is None:
        c = http.client.HTTPConnection(SOURCE_HOST, SOURCE_PORT, timeout=20)
        _tls.conn = c
    return c


def drop_conn() -> None:
    c = getattr(_tls, "conn", None)
    if c is not None:
        try:
            c.close()
        except Exception:
            pass
    _tls.conn = None


def request(method: str, path: str, retries: int = RETRIES):
    last = None
    for attempt in range(retries):
        try:
            c = get_conn()
            c.request(method, path, headers={
                "User-Agent": "simmc-track-mirror/1.0",
                "Connection": "keep-alive",
            })
            r = c.getresponse()
            body = r.read() if method == "GET" else b""
            if method == "HEAD":
                r.read()
            headers = {k.lower(): v for k, v in r.getheaders()}
            return r.status, headers, body
        except Exception as exc:  # noqa: BLE001
            last = exc
            drop_conn()
            time.sleep(0.4 * (attempt + 1))
    raise last


def head_tile(job):
    z, x, y = job
    rel = f"{WORLD}/{z}/{x}_{y}.png"
    try:
        status, headers, _ = request("HEAD", "/tiles/" + rel)
    except Exception:
        return None
    if status != 200:
        return None
    size = int(headers.get("content-length") or 0)
    if size <= 0:
        return None
    etag = headers.get("etag") or headers.get("last-modified") or str(size)
    return rel, etag, size


def discover():
    jobs = []
    for z, (start, end) in GRIDS.items():
        for x in range(start, end):
            for y in range(start, end):
                jobs.append((z, x, y))
    found = {}
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        for res in ex.map(head_tile, jobs):
            if res is not None:
                rel, etag, size = res
                found[rel] = {"etag": etag, "size": size}
    return found


def download_tile(rel: str, expected_size: int):
    status, _, body = request("GET", "/tiles/" + rel)
    if status != 200 or not body:
        raise RuntimeError(f"GET {rel} -> HTTP {status}, {len(body)} bytes")
    if expected_size and len(body) != expected_size:
        # size may change between HEAD and GET; accept non-empty body but note it
        pass
    dest = TILES_DIR / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    tmp.write_bytes(body)
    os.replace(tmp, dest)
    return len(body)


def sync_json(src_path: str, dest: Path) -> bool:
    try:
        status, _, body = request("GET", src_path)
    except Exception as exc:  # noqa: BLE001
        log(f"WARN settings {src_path}: {exc}")
        return False
    if status != 200 or not body:
        log(f"WARN settings {src_path}: HTTP {status}")
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    tmp.write_bytes(body)
    os.replace(tmp, dest)
    return True


def split_markers(markers_path: Path, out_dir: Path) -> tuple[int, int]:
    """Split markers.json into an index + one small file per layer.

    The default-visible layers are ~67 KB gzip in total, while the full file is
    ~715 KB gzip (hidden layers like resources/terrain make up the rest), so the
    page can paint the main layers much faster and load optional layers on demand.
    """
    try:
        layers = json.loads(markers_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        log(f"WARN split_markers: {exc}")
        return 0, len(json.dumps([], ensure_ascii=False).encode())
    out_dir.mkdir(parents=True, exist_ok=True)
    index = []
    total = 0
    for layer in layers:
        lid = str(layer.get("id") or "")
        if not lid or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-." for ch in lid):
            continue
        markers = layer.get("markers") or []
        meta = {k: v for k, v in layer.items() if k != "markers"}
        meta["count"] = len(markers)
        index.append(meta)
        data = json.dumps(markers, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        total += len(data)
        dest = out_dir / (lid + ".json")
        old = dest.read_bytes() if dest.exists() else None
        if old != data:
            tmp = dest.with_suffix(".json.tmp")
            tmp.write_bytes(data)
            os.replace(tmp, dest)
    idx_bytes = json.dumps(index, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    idx_dest = out_dir / "index.json"
    old = idx_dest.read_bytes() if idx_dest.exists() else None
    if old != idx_bytes:
        tmp = idx_dest.with_suffix(".json.tmp")
        tmp.write_bytes(idx_bytes)
        os.replace(tmp, idx_dest)
    return len(index), total


def collect_icon_names(markers_path: Path) -> set:
    names = set()
    try:
        layers = json.loads(markers_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        log(f"WARN cannot parse markers.json: {exc}")
        return names
    for layer in layers:
        for marker in layer.get("markers", []):
            if marker.get("type") == "icon" and marker.get("icon"):
                names.add(str(marker["icon"]))
        for entry in layer.get("legend") or []:
            if entry.get("icon"):
                names.add(str(entry["icon"]))
    return names


def sync_icons(names: set, old_icons: dict) -> tuple[dict, int, int]:
    ICONS_DIR.mkdir(parents=True, exist_ok=True)
    new_icons = {}
    downloaded = errors = 0
    for name in sorted(names):
        if "/" in name or "\\" in name or ".." in name:
            continue
        dest = ICONS_DIR / (name + ".png")
        try:
            status, headers, body = request("GET", f"/images/icon/registered/{name}.png")
            if status != 200 or not body:
                log(f"WARN icon {name}: HTTP {status}")
                errors += 1
                continue
            etag = headers.get("etag") or str(len(body))
            if old_icons.get(name) != etag or not dest.exists():
                tmp = dest.with_suffix(".png.tmp")
                tmp.write_bytes(body)
                os.replace(tmp, dest)
                downloaded += 1
            new_icons[name] = etag
        except Exception as exc:  # noqa: BLE001
            errors += 1
            log(f"WARN icon {name}: {exc}")
    return new_icons, downloaded, errors


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    TILES_DIR.mkdir(parents=True, exist_ok=True)

    lock_file = open(LOCK_PATH, "w")
    try:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        log("another sync is running, skipping")
        return 0

    try:
        started = time.time()
        old_manifest = {}
        old_icons = {}
        if MANIFEST_PATH.exists():
            try:
                doc = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
                old_manifest = doc.get("tiles", {})
                old_icons = doc.get("icons", {})
            except Exception:
                old_manifest = {}
                old_icons = {}

        # 1) settings + markers files
        sync_json("/tiles/settings.json", TILES_DIR / "settings.json")
        sync_json(f"/tiles/{WORLD}/settings.json", TILES_DIR / WORLD / "settings.json")
        markers_path = TILES_DIR / WORLD / "markers.json"
        markers_ok = sync_json(f"/tiles/{WORLD}/markers.json", markers_path)
        icons_total = icons_new = icons_err = 0
        new_icons = {}
        if markers_ok:
            icon_names = collect_icon_names(markers_path)
            new_icons, icons_new, icons_err = sync_icons(icon_names, old_icons)
            icons_total = len(icon_names)
            log(f"icons: {icons_total} total, {icons_new} updated, {icons_err} errors")
            layer_count, split_bytes = split_markers(markers_path, TILES_DIR / WORLD / "markers")
            log(f"markers split: {layer_count} layers, {split_bytes / 1024:.0f}KB raw")

        # 2) discover existing tiles and diff against manifest
        found = discover()
        log(f"discovered {len(found)} tiles")

        to_download = []
        changed = 0
        for rel, meta in found.items():
            dest = TILES_DIR / rel
            old = old_manifest.get(rel)
            if old is None:
                to_download.append((rel, meta["size"], "new"))
            elif old != meta["etag"] or not dest.exists():
                to_download.append((rel, meta["size"], "changed"))

        # 3) download new/changed tiles
        total_bytes = 0
        errors = 0
        if to_download:
            log(f"downloading {len(to_download)} tile(s)")
            with ThreadPoolExecutor(max_workers=12) as ex:
                futs = {ex.submit(download_tile, rel, size): (rel, size) for rel, size, _ in to_download}
                for fut in as_completed(futs):
                    rel, _ = futs[fut]
                    try:
                        total_bytes += fut.result()
                        changed += 1
                    except Exception as exc:  # noqa: BLE001
                        errors += 1
                        log(f"WARN tile {rel}: {exc}")

        # 4) remove stale tiles that no longer exist upstream
        removed = 0
        stale = [rel for rel in old_manifest if rel not in found]
        for rel in stale:
            p = TILES_DIR / rel
            try:
                if p.exists():
                    p.unlink()
                removed += 1
            except Exception as exc:  # noqa: BLE001
                log(f"WARN remove {rel}: {exc}")

        # 5) save manifest (keep failed downloads out so they retry next run)
        manifest_tiles = {}
        for rel, meta in found.items():
            if (TILES_DIR / rel).exists():
                manifest_tiles[rel] = meta["etag"]
        MANIFEST_PATH.write_text(json.dumps({
            "world": WORLD,
            "updated": int(time.time()),
            "source": f"http://{SOURCE_HOST}:{SOURCE_PORT}",
            "tiles": manifest_tiles,
            "icons": new_icons or old_icons,
        }, ensure_ascii=False, indent=0), encoding="utf-8")

        log(
            f"done in {time.time() - started:.1f}s: tiles={len(found)} downloaded={changed} "
            f"removed={removed} errors={errors} bytes={total_bytes / 1048576:.1f}MB"
        )
        return 0 if errors == 0 else 1
    finally:
        lock_file.close()


if __name__ == "__main__":
    sys.exit(main())
