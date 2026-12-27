#!/usr/bin/env python3
"""
Disk Temizleyici - Yerel Arka Uç Sunucusu
Pure Python 3 standard library ThreadingHTTPServer bound to 127.0.0.1.
"""

import argparse
import hashlib
import hmac
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HOME = os.path.realpath(os.path.expanduser("~"))
RESOURCES_DIR = os.path.dirname(os.path.realpath(__file__))
TRASH_DIR = os.path.join(HOME, ".Trash")

IMG_EXTS = {
    ".jpg", ".jpeg", ".png", ".heic", ".webp", ".gif", ".tiff",
    ".tif", ".bmp", ".svg", ".psd", ".raw", ".cr2", ".nef", ".dng",
}
VID_EXTS = {
    ".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".flv",
    ".wmv", ".mpg", ".mpeg", ".3gp", ".mts",
}

SCAN_ROOTS = [
    "Documents", "Downloads", "Desktop", "Movies", "Pictures",
    "Music", "wordle", "dev", "orca", ".gemini/antigravity/scratch",
]

SKIP_DIR_NAMES = {
    "node_modules", ".git", ".venv", "venv", ".venv-harita", ".venv-tts",
    ".venv-hizala", "Pods", ".dart_tool", ".next", "dist", "build",
    "worktrees", ".claude", "__pycache__", "Library", ".local",
    ".vscode", ".antigravity",
}
SKIP_DIR_SUFFIXES = (
    ".app", ".framework", ".xcframework", ".xcassets", ".imageset", ".bundle"
)

PROTECTED_EXACT_PATHS = {
    HOME,
    os.path.realpath(os.path.join(HOME, "Documents")),
    os.path.realpath(os.path.join(HOME, "Downloads")),
    os.path.realpath(os.path.join(HOME, "Desktop")),
    os.path.realpath(os.path.join(HOME, "Library")),
    os.path.realpath(os.path.join(HOME, "Pictures")),
    os.path.realpath(os.path.join(HOME, "Movies")),
    os.path.realpath(os.path.join(HOME, "Music")),
    os.path.realpath(os.path.join(HOME, ".ssh")),
    os.path.realpath(os.path.join(HOME, ".Trash")),
    os.path.realpath(os.path.join(HOME, "Library/Keychains")),
    os.path.realpath(os.path.join(HOME, "Library/Application Support")),
    os.path.realpath(os.path.join(HOME, "Library/Containers")),
    os.path.realpath(os.path.join(HOME, "Library/Group Containers")),
    os.path.realpath(os.path.join(HOME, "Library/Preferences")),
}

# Kişiye özel klasör adları koda yazılmaz; isteğe bağlı ~/.disk_temizleyici.json dosyasından okunur (README).
try:
    with open(os.path.join(HOME, ".disk_temizleyici.json"), encoding="utf-8") as _f:
        AYAR = json.load(_f)
except FileNotFoundError:
    AYAR = {}
ALBUM_FOLDERS_BOTH = set(AYAR.get("album_hepsi", []))
ALBUM_FOLDERS_IMAGES = set(AYAR.get("album_gorsel", []))
ALBUM_FOLDERS_VIDEOS = set(AYAR.get("album_video", []))
CURATED_VIDEO_FILES = {tuple(x) for x in AYAR.get("tek_videolar", [])}

APP_TOKEN = ""
SCAN_LOCK = threading.Lock()
SCAN_STATE = {
    "running": False,
    "phase": "Hazır",
    "percent": 0,
    "error": None,
    "last_scan": None,
    "results": None,
}


def get_disk_usage():
    target = "/System/Volumes/Data" if os.path.exists("/System/Volumes/Data") else HOME
    st = os.statvfs(target)
    total = st.f_blocks * st.f_frsize
    avail = st.f_bavail * st.f_frsize
    used = (st.f_blocks - st.f_bfree) * st.f_frsize
    denom = used + avail
    percent = round((used / denom) * 100, 1) if denom > 0 else 0.0
    return {
        "path": target,
        "total": total,
        "used": used,
        "free": avail,
        "percent": percent,
    }


def parse_top_mem(s):
    """top'un MEM değeri: 1715M, 812K, 2G, sonunda + ya da - olabilir."""
    s = s.rstrip("+-")
    mult = {"B": 1, "K": 1024, "M": 1024 ** 2, "G": 1024 ** 3, "T": 1024 ** 4}
    return int(float(s[:-1]) * mult[s[-1]]) if s[-1] in mult else int(s)


def app_name(comm):
    """Yardımcı süreçler ana uygulamanın adında toplanır."""
    for part in comm.split("/"):
        if part.endswith(".app"):
            return part[:-4]
    return os.path.basename(comm)


def get_ram_usage(limit=30):
    # ps'nin RSS değeri sıkıştırılmış belleği saymaz; top, Etkinlik Monitörü ile aynı ölçüyü verir.
    def run(*cmd):
        return subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=20, check=True).stdout

    names = {}
    for line in run("/bin/ps", "-axo", "pid=,comm=").splitlines():
        pid, _, comm = line.strip().partition(" ")
        names[pid] = comm.strip()
    groups = defaultdict(lambda: [0, 0])
    for line in run("/usr/bin/top", "-l", "1", "-stats", "pid,mem,command").splitlines():
        cols = line.split(None, 2)
        if len(cols) < 3 or not cols[0].rstrip("*").isdigit():
            continue
        pid = cols[0].rstrip("*")
        g = groups[app_name(names.get(pid) or cols[2].strip())]
        g[0] += parse_top_mem(cols[1])
        g[1] += 1
    apps = [{"name": n, "bytes": b, "count": c} for n, (b, c) in groups.items()]
    apps.sort(key=lambda a: a["bytes"], reverse=True)
    return {"total": int(run("/usr/sbin/sysctl", "-n", "hw.memsize")), "apps": apps[:limit]}


def get_path_size(path):
    if not os.path.exists(path):
        return 0
    if os.path.isfile(path) or os.path.islink(path):
        try:
            return os.path.getsize(path)
        except Exception:
            return 0
    total = 0
    for root, dirs, files in os.walk(path):
        for f in files:
            fp = os.path.join(root, f)
            if not os.path.islink(fp):
                try:
                    total += os.path.getsize(fp)
                except Exception:
                    pass
    return total


def fast_hash(fp, sz):
    h = hashlib.md5()
    with open(fp, "rb") as f:
        h.update(f.read(65536))
        if sz > 131072:
            f.seek(sz // 2)
            h.update(f.read(65536))
            f.seek(max(0, sz - 65536))
            h.update(f.read(65536))
    return h.hexdigest()


def full_hash(fp):
    h = hashlib.md5()
    with open(fp, "rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def score_keep_path(path):
    score = 0
    low = path.lower()
    fname = os.path.basename(low)

    if "/Documents/Antigravity/" in path:
        score += 500
    elif "/Documents/" in path:
        score += 200

    if "/.gemini/antigravity/scratch/" in path:
        score -= 1000
    if "/.codex-session-backups/" in path:
        score -= 900
    if "/Downloads/" in path:
        score -= 400
    if "/arsiv/" in low or "/backup/" in low or "yedek" in low:
        score -= 450
    for parca, puan in AYAR.get("kopya_puani", {}).items():
        if parca in path:
            score += puan
    if ".orig" in fname or ".bak" in fname:
        score -= 500
    if " copy" in fname or " (1)" in fname or " (2)" in fname or " (3)" in fname:
        score -= 350
    if "kopya" in fname or "eski" in fname:
        score -= 250

    score -= len(path) * 0.01
    return score


def scan_caches():
    items = []

    def add_if_exists(path, label, group, category="guvenli", checked=True):
        if not os.path.exists(path):
            return
        sz = get_path_size(path)
        if sz >= 1024 * 1024:  # >= 1 MB
            items.append({
                "path": path,
                "name": label,
                "group": group,
                "category": category,
                "checked": checked,
                "size_bytes": sz,
            })

    cache_targets = [
        "ms-playwright", "ms-playwright-go", "BraveSoftware",
        "com.brave.Browser", "Google", "CocoaPods", "com.spotify.client",
        "pnpm", "orca-updater", "pip", "com.operasoftware.Opera",
        "antigravity-updater", "Firefox", "com.adobe.PremiereProBeta.26",
        "typescript", "Homebrew", "ReactNative", "electron", "Adobe",
        "node-gyp", "Jedi", "Codex",
    ]
    for ct in cache_targets:
        add_if_exists(
            os.path.join(HOME, "Library/Caches", ct),
            f"Library Cache: {ct}",
            "Tarayıcı & Uygulama Önbellekleri",
        )

    dev_safe = [
        (os.path.join(HOME, "Library/Developer/Xcode/DerivedData"), "Xcode DerivedData", "Xcode & Geliştirici"),
        (os.path.join(HOME, "Library/Developer/Xcode/iOS DeviceSupport"), "Xcode iOS DeviceSupport", "Xcode & Geliştirici"),
        (os.path.join(HOME, "Library/Developer/CoreSimulator/Caches"), "CoreSimulator Caches", "Xcode & Geliştirici"),
        (os.path.join(HOME, ".npm/_cacache"), "NPM Cache (_cacache)", "Paket Yöneticileri"),
        (os.path.join(HOME, ".npm/_npx"), "NPM _npx Cache", "Paket Yöneticileri"),
        (os.path.join(HOME, "Library/pnpm/store"), "PNPM Store", "Paket Yöneticileri"),
        (os.path.join(HOME, ".cache/uv"), "uv Python Cache", "Paket Yöneticileri"),
        (os.path.join(HOME, ".pub-cache"), "Dart/Flutter Pub Cache", "Paket Yöneticileri"),
        (os.path.join(HOME, ".gradle/caches"), "Gradle Caches", "Paket Yöneticileri"),
        (os.path.join(HOME, ".expo/ios-simulator-app-cache"), "Expo Simulator Cache", "Xcode & Geliştirici"),
        (os.path.join(HOME, ".codex/cache"), "Codex Cache", "Uygulama Önbellekleri"),
        (os.path.join(HOME, "Library/Application Support/Claude/Cache"), "Claude Desktop Cache", "Uygulama Önbellekleri"),
        (os.path.join(HOME, "Library/Application Support/Claude/Code Cache"), "Claude Desktop Code Cache", "Uygulama Önbellekleri"),
        (os.path.join(HOME, "Library/Logs"), "Sistem & Uygulama Logları", "Sistem Logları"),
        (os.path.join(HOME, "Library/Application Support/Caches"), "Application Support Caches", "Uygulama Önbellekleri"),
    ]
    for path, label, grp in dev_safe:
        add_if_exists(path, label, grp)

    capcut_cache = os.path.join(HOME, "Movies/CapCut/User Data/Cache")
    if os.path.isdir(capcut_cache):
        for d in sorted(os.listdir(capcut_cache)):
            add_if_exists(
                os.path.join(capcut_cache, d),
                f"CapCut Cache: {d}",
                "Medya & Render Önbellekleri",
            )

    claude_versions = os.path.join(HOME, ".local/share/claude/versions")
    if os.path.isdir(claude_versions):
        keep_names = set()
        claude_bin = os.path.join(HOME, ".local/bin/claude")
        if os.path.exists(claude_bin):
            target = os.path.realpath(claude_bin)
            if os.path.dirname(target) == os.path.realpath(claude_versions):
                keep_names.add(os.path.basename(target))
        entries = sorted(os.listdir(claude_versions))
        if entries:
            def _ver_key(name):
                return [(0, int(p)) if p.isdigit() else (1, p) for p in name.split(".")]
            keep_names.add(max(entries, key=_ver_key))
        for entry in entries:
            if entry not in keep_names:
                add_if_exists(
                    os.path.join(claude_versions, entry),
                    f"Eski Claude CLI ({entry})",
                    "Eski CLI Sürümleri",
                )

    for root, dirs, _ in os.walk(HOME, topdown=True):
        if root.startswith(os.path.join(HOME, "Library")) or root.startswith(TRASH_DIR):
            dirs[:] = []
            continue
        if "node_modules" in dirs:
            dirs.remove("node_modules")
        if ".git" in dirs:
            dirs.remove(".git")
        if root.endswith("/.claude/worktrees"):
            for d in dirs:
                nm = os.path.join(root, d, "node_modules")
                if os.path.isdir(nm):
                    add_if_exists(nm, f"Worktree node_modules ({d})", "Worktree Geçici Dosyaları")
            dirs[:] = []

    kalem_dir = os.path.join(HOME, AYAR.get("onbellek_kok", ""))
    if AYAR.get("onbellek_kok") and os.path.isdir(kalem_dir):
        for root, dirs, _ in os.walk(kalem_dir, topdown=True):
            if "node_modules" in dirs:
                dirs.remove("node_modules")
            if ".git" in dirs:
                dirs.remove(".git")
            if "_onbellek" in dirs:
                op = os.path.join(root, "_onbellek")
                rel = os.path.relpath(op, kalem_dir)
                add_if_exists(op, f"Animasyon _onbellek ({rel})", "Medya & Render Önbellekleri")
                dirs.remove("_onbellek")

    # Geliştirici / Sistem Düzeyinde Opsiyonel Kalemler (varsayılan olarak işaretsiz)
    optional_heavy = [
        (os.path.join(HOME, "Library/Application Support/Claude/vm_bundles"), "Claude Desktop VM Bundles", "Geliştirici / VM (Opsiyonel)"),
        (os.path.join(HOME, "Library/Containers/com.docker.docker/Data/vms"), "Docker Sanal Disk / VM Verisi", "Geliştirici / VM (Opsiyonel)"),
        (os.path.join(HOME, "Library/Containers/com.docker.docker/Data/log"), "Docker Logları", "Geliştirici / VM (Opsiyonel)"),
        (os.path.join(HOME, ".gradle/wrapper"), "Gradle Wrapper Dağıtımları", "Geliştirici / VM (Opsiyonel)"),
    ]
    for path, label, grp in optional_heavy:
        add_if_exists(path, label, grp, category="gelistirici", checked=False)

    items.sort(key=lambda x: x["size_bytes"], reverse=True)
    return items


def collect_downloads_media():
    downloads = os.path.join(HOME, "Downloads")
    dest_root = os.path.join(downloads, "Drive_Yuklenecek_Medya")
    dest_images = os.path.join(dest_root, "Gorseller")
    dest_videos = os.path.join(dest_root, "Videolar")
    moves = []
    planned = set()
    cleanup_dirs = []

    def nfc(s):
        return unicodedata.normalize("NFC", s)

    def unique_dest(target):
        if not os.path.exists(target) and target not in planned:
            return target
        base, ext = os.path.splitext(target)
        idx = 1
        while True:
            cand = f"{base}_{idx}{ext}"
            if not os.path.exists(cand) and cand not in planned:
                return cand
            idx += 1

    if os.path.isdir(downloads):
        for entry in sorted(os.listdir(downloads)):
            sp = os.path.join(downloads, entry)
            if os.path.islink(sp):
                continue
            entry_nfc = nfc(entry)
            if os.path.isfile(sp):
                ext = os.path.splitext(entry)[1].lower()
                sz = os.path.getsize(sp)
                if ext in IMG_EXTS:
                    dst = unique_dest(os.path.join(dest_images, entry))
                    planned.add(dst)
                    moves.append((sp, dst, "image", sz))
                elif ext in VID_EXTS:
                    dst = unique_dest(os.path.join(dest_videos, entry))
                    planned.add(dst)
                    moves.append((sp, dst, "video", sz))
                continue

            if not os.path.isdir(sp) or entry == "Drive_Yuklenecek_Medya" or entry.endswith(".app"):
                continue

            if entry_nfc in ALBUM_FOLDERS_BOTH:
                cleanup_dirs.append(sp)
                for r, _, files in os.walk(sp):
                    for f in sorted(files):
                        fp = os.path.join(r, f)
                        if os.path.islink(fp):
                            continue
                        ext = os.path.splitext(f)[1].lower()
                        sz = os.path.getsize(fp)
                        if ext in IMG_EXTS:
                            dst = unique_dest(os.path.join(dest_images, entry_nfc, f))
                            planned.add(dst)
                            moves.append((fp, dst, "image", sz))
                        elif ext in VID_EXTS:
                            dst = unique_dest(os.path.join(dest_videos, entry_nfc, f))
                            planned.add(dst)
                            moves.append((fp, dst, "video", sz))
            elif entry_nfc in ALBUM_FOLDERS_IMAGES:
                cleanup_dirs.append(sp)
                for r, _, files in os.walk(sp):
                    for f in sorted(files):
                        fp = os.path.join(r, f)
                        if os.path.islink(fp):
                            continue
                        ext = os.path.splitext(f)[1].lower()
                        if ext in IMG_EXTS:
                            sz = os.path.getsize(fp)
                            dst = unique_dest(os.path.join(dest_images, entry_nfc, f))
                            planned.add(dst)
                            moves.append((fp, dst, "image", sz))
            elif entry_nfc in ALBUM_FOLDERS_VIDEOS:
                cleanup_dirs.append(sp)
                for r, _, files in os.walk(sp):
                    for f in sorted(files):
                        fp = os.path.join(r, f)
                        if os.path.islink(fp):
                            continue
                        ext = os.path.splitext(f)[1].lower()
                        if ext in VID_EXTS or ext == ".srt":
                            sz = os.path.getsize(fp)
                            dst = unique_dest(os.path.join(dest_videos, entry_nfc, f))
                            planned.add(dst)
                            moves.append((fp, dst, "video" if ext in VID_EXTS else "subtitle", sz))
            else:
                for fk, fname in CURATED_VIDEO_FILES:
                    if entry_nfc == fk:
                        fp = os.path.join(sp, fname)
                        if os.path.isfile(fp) and not os.path.islink(fp):
                            sz = os.path.getsize(fp)
                            dst = unique_dest(os.path.join(dest_videos, entry_nfc, fname))
                            planned.add(dst)
                            moves.append((fp, dst, "video", sz))

    return moves, cleanup_dirs, dest_root, dest_images, dest_videos


def summarize_downloads_media():
    moves, _, dest_root, dest_images, dest_videos = collect_downloads_media()
    imgs = [m for m in moves if m[2] == "image"]
    vids = [m for m in moves if m[2] == "video"]
    subs = [m for m in moves if m[2] == "subtitle"]
    return {
        "image_count": len(imgs),
        "image_bytes": sum(m[3] for m in imgs),
        "video_count": len(vids),
        "video_bytes": sum(m[3] for m in vids),
        "subtitle_count": len(subs),
        "total_count": len(moves),
        "total_bytes": sum(m[3] for m in moves),
        "dest_root": dest_root,
        "dest_exists": os.path.isdir(dest_root),
        "dest_images_bytes": get_path_size(dest_images) if os.path.isdir(dest_images) else 0,
        "dest_videos_bytes": get_path_size(dest_videos) if os.path.isdir(dest_videos) else 0,
        "sample_files": [
            {"src": m[0], "name": os.path.basename(m[0]), "category": m[2], "size_bytes": m[3]}
            for m in sorted(moves, key=lambda x: x[3], reverse=True)[:40]
        ],
    }


def run_full_scan():
    try:
        with SCAN_LOCK:
            SCAN_STATE["phase"] = "Önbellekler kontrol ediliyor..."
            SCAN_STATE["percent"] = 10
        caches = scan_caches()

        with SCAN_LOCK:
            SCAN_STATE["phase"] = "Kullanıcı dosyaları, videolar ve büyük dosyalar taranıyor..."
            SCAN_STATE["percent"] = 30

        size_map = defaultdict(list)
        videos = []
        large_files = []
        seen_inodes = set()

        for rel in SCAN_ROOTS:
            base = os.path.join(HOME, rel)
            if not os.path.exists(base):
                continue
            for root, dirs, files in os.walk(base, topdown=True):
                dirs[:] = [
                    d for d in dirs
                    if d not in SKIP_DIR_NAMES and not d.endswith(SKIP_DIR_SUFFIXES)
                ]
                for f in files:
                    fp = os.path.join(root, f)
                    if os.path.islink(fp):
                        continue
                    try:
                        st = os.stat(fp)
                        sz = st.st_size
                        mtime = st.st_mtime
                    except Exception:
                        continue
                    ext = os.path.splitext(f)[1].lower()
                    if ext in VID_EXTS and sz >= 10 * 1024 * 1024:
                        videos.append({
                            "path": fp,
                            "name": f,
                            "ext": ext,
                            "size_bytes": sz,
                            "mtime": int(mtime),
                            "checked": False,
                        })
                    if sz >= 50 * 1024 * 1024:
                        large_files.append({
                            "path": fp,
                            "name": f,
                            "ext": ext or "(uzantısız)",
                            "size_bytes": sz,
                            "mtime": int(mtime),
                            "checked": False,
                        })
                    if sz >= 1 * 1024 * 1024:
                        inode_key = (st.st_dev, st.st_ino)
                        if inode_key not in seen_inodes:
                            seen_inodes.add(inode_key)
                            size_map[sz].append(fp)

        with SCAN_LOCK:
            SCAN_STATE["phase"] = "Tekrar eden dosyalar (MD5) karşılaştırılıyor..."
            SCAN_STATE["percent"] = 65

        dup_groups = []
        candidates_total = sum(1 for paths in size_map.values() if len(paths) >= 2)
        processed = 0
        for sz, paths in size_map.items():
            if len(paths) < 2:
                continue
            processed += 1
            if candidates_total > 0 and processed % 25 == 0:
                with SCAN_LOCK:
                    SCAN_STATE["percent"] = min(88, 65 + int((processed / candidates_total) * 23))
            fh_map = defaultdict(list)
            for p in paths:
                try:
                    fh_map[fast_hash(p, sz)].append(p)
                except Exception:
                    pass
            for _, cand_list in fh_map.items():
                if len(cand_list) < 2:
                    continue
                md5_map = defaultdict(list)
                for p in cand_list:
                    try:
                        md5_map[full_hash(p)].append(p)
                    except Exception:
                        pass
                for md5_hex, identical in md5_map.items():
                    if len(identical) >= 2:
                        ranked = sorted(identical, key=score_keep_path, reverse=True)
                        dup_groups.append({
                            "id": f"{sz}_{md5_hex[:10]}",
                            "size_bytes": sz,
                            "wasted_bytes": sz * (len(ranked) - 1),
                            "md5": md5_hex[:12],
                            "files": [
                                {
                                    "path": p,
                                    "name": os.path.basename(p),
                                    "keep_recommended": (idx == 0),
                                    "checked": (idx != 0),
                                }
                                for idx, p in enumerate(ranked)
                            ],
                        })

        dup_groups.sort(key=lambda g: g["wasted_bytes"], reverse=True)
        videos.sort(key=lambda x: x["size_bytes"], reverse=True)
        large_files.sort(key=lambda x: x["size_bytes"], reverse=True)

        with SCAN_LOCK:
            SCAN_STATE["phase"] = "Downloads medyaları analiz ediliyor..."
            SCAN_STATE["percent"] = 92
        dl_media = summarize_downloads_media()

        results = {
            "disk": get_disk_usage(),
            "caches": caches,
            "duplicates": dup_groups,
            "videos": videos,
            "large_files": large_files,
            "downloads_media": dl_media,
        }
        with SCAN_LOCK:
            SCAN_STATE["results"] = results
            SCAN_STATE["phase"] = "Tamamlandı"
            SCAN_STATE["percent"] = 100
            SCAN_STATE["running"] = False
            SCAN_STATE["last_scan"] = int(time.time())
            SCAN_STATE["error"] = None
    except Exception as exc:
        with SCAN_LOCK:
            SCAN_STATE["running"] = False
            SCAN_STATE["phase"] = "Hata oluştu"
            SCAN_STATE["error"] = str(exc)


def is_safe_target(raw_path):
    if not raw_path or not isinstance(raw_path, str):
        return False, None, "Geçersiz yol"
    real = os.path.realpath(raw_path)
    if not real.startswith(HOME + os.sep):
        return False, real, "Ana dizin dışındaki yollara izin verilmiyor"
    if real in PROTECTED_EXACT_PATHS:
        return False, real, "Korumalı sistem/ana klasör silinemez"
    return True, real, None


def move_to_trash(real_path):
    os.makedirs(TRASH_DIR, exist_ok=True)
    base = os.path.basename(real_path)
    target = os.path.join(TRASH_DIR, base)
    if os.path.exists(target):
        stem, ext = os.path.splitext(base)
        ts = int(time.time())
        idx = 1
        while os.path.exists(target):
            target = os.path.join(TRASH_DIR, f"{stem}_{ts}_{idx}{ext}")
            idx += 1
    shutil.move(real_path, target)


def prune_deleted_from_results(deleted_set):
    with SCAN_LOCK:
        res = SCAN_STATE.get("results")
        if not res:
            return
        res["caches"] = [c for c in res["caches"] if os.path.realpath(c["path"]) not in deleted_set]
        res["videos"] = [v for v in res["videos"] if os.path.realpath(v["path"]) not in deleted_set]
        res["large_files"] = [lf for lf in res["large_files"] if os.path.realpath(lf["path"]) not in deleted_set]
        new_dups = []
        for g in res["duplicates"]:
            kept_files = [f for f in g["files"] if os.path.realpath(f["path"]) not in deleted_set]
            if len(kept_files) >= 2:
                g["files"] = kept_files
                g["wasted_bytes"] = g["size_bytes"] * (len(kept_files) - 1)
                new_dups.append(g)
        res["duplicates"] = new_dups
        res["disk"] = get_disk_usage()
        res["downloads_media"] = summarize_downloads_media()


class RequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):
        return  # Keep stdout clean for READY handshake

    def _send_json(self, code, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _check_header_token(self):
        tok = self.headers.get("X-Auth-Token", "")
        return hmac.compare_digest(tok, APP_TOKEN)

    def _read_json_body(self):
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/":
            qs = parse_qs(parsed.query)
            qtok = qs.get("token", [""])[0]
            if not hmac.compare_digest(qtok, APP_TOKEN):
                self._send_json(403, {"error": "Yetkisiz erişim"})
                return
            html_path = os.path.join(RESOURCES_DIR, "index.html")
            with open(html_path, "r", encoding="utf-8") as f:
                html = f.read().replace("__INJECTED_APP_TOKEN__", json.dumps(APP_TOKEN))
            body = html.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return

        if not self._check_header_token():
            self._send_json(403, {"error": "Yetkisiz istek"})
            return

        if parsed.path == "/api/disk":
            self._send_json(200, get_disk_usage())
            return

        if parsed.path == "/api/ram":
            try:
                self._send_json(200, get_ram_usage())
            except Exception as exc:
                self._send_json(500, {"error": f"Bellek okunamadı: {exc}"})
            return

        if parsed.path == "/api/scan/status":
            with SCAN_LOCK:
                snapshot = dict(SCAN_STATE)
            self._send_json(200, snapshot)
            return

        self._send_json(404, {"error": "Bulunamadı"})

    def do_POST(self):
        if not self._check_header_token():
            self._send_json(403, {"error": "Yetkisiz istek"})
            return

        parsed = urlparse(self.path)

        if parsed.path == "/api/scan":
            with SCAN_LOCK:
                if SCAN_STATE["running"]:
                    self._send_json(200, {"started": False, "message": "Tarama zaten devam ediyor"})
                    return
                SCAN_STATE["running"] = True
                SCAN_STATE["phase"] = "Tarama başlatılıyor..."
                SCAN_STATE["percent"] = 2
                SCAN_STATE["error"] = None
            t = threading.Thread(target=run_full_scan, daemon=True)
            t.start()
            self._send_json(200, {"started": True})
            return

        if parsed.path == "/api/delete":
            try:
                payload = self._read_json_body()
            except Exception:
                self._send_json(400, {"error": "Geçersiz JSON"})
                return
            paths = payload.get("paths", [])
            mode = payload.get("mode", "trash")
            if mode not in {"trash", "permanent"}:
                self._send_json(400, {"error": "Geçersiz silme modu"})
                return

            deleted_count = 0
            freed_bytes = 0
            errors = []
            deleted_real_set = set()

            for raw in paths:
                ok, real, err = is_safe_target(raw)
                if not ok:
                    errors.append({"path": str(raw), "error": err})
                    continue
                if not os.path.exists(real):
                    deleted_real_set.add(real)
                    continue
                sz = get_path_size(real)
                try:
                    if mode == "trash":
                        move_to_trash(real)
                    else:
                        if os.path.isdir(real) and not os.path.islink(real):
                            shutil.rmtree(real)
                        else:
                            os.remove(real)
                    deleted_count += 1
                    freed_bytes += sz
                    deleted_real_set.add(real)
                except Exception as exc:
                    errors.append({"path": raw, "error": str(exc)})

            prune_deleted_from_results(deleted_real_set)
            self._send_json(200, {
                "deleted_count": deleted_count,
                "freed_bytes": freed_bytes,
                "errors": errors,
                "disk": get_disk_usage(),
            })
            return

        if parsed.path == "/api/reveal":
            try:
                payload = self._read_json_body()
            except Exception:
                self._send_json(400, {"error": "Geçersiz JSON"})
                return
            raw = payload.get("path", "")
            real = os.path.realpath(raw)
            if not real.startswith(HOME) or not os.path.exists(real):
                self._send_json(400, {"error": "Dosya bulunamadı veya izin dışı"})
                return
            subprocess.Popen(["open", "-R", real])
            self._send_json(200, {"ok": True})
            return

        if parsed.path == "/api/gather-downloads":
            moves, cleanup_dirs, dest_root, dest_images, dest_videos = collect_downloads_media()
            if not moves:
                self._send_json(200, {
                    "moved_count": 0,
                    "image_count": 0,
                    "image_bytes": 0,
                    "video_count": 0,
                    "video_bytes": 0,
                    "dest_root": dest_root,
                    "disk": get_disk_usage(),
                    "downloads_media": summarize_downloads_media(),
                })
                return

            os.makedirs(dest_images, exist_ok=True)
            os.makedirs(dest_videos, exist_ok=True)
            img_count = img_bytes = vid_count = vid_bytes = 0
            for src, dst, cat, sz in moves:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.move(src, dst)
                if cat == "image":
                    img_count += 1
                    img_bytes += sz
                elif cat == "video":
                    vid_count += 1
                    vid_bytes += sz
            for d in cleanup_dirs:
                if os.path.isdir(d):
                    rem = os.listdir(d)
                    if rem == [".DS_Store"]:
                        os.remove(os.path.join(d, ".DS_Store"))
                        rem = []
                    if not rem:
                        os.rmdir(d)
            with SCAN_LOCK:
                if SCAN_STATE.get("results"):
                    SCAN_STATE["results"]["downloads_media"] = summarize_downloads_media()
            self._send_json(200, {
                "moved_count": len(moves),
                "image_count": img_count,
                "image_bytes": img_bytes,
                "video_count": vid_count,
                "video_bytes": vid_bytes,
                "dest_root": dest_root,
                "disk": get_disk_usage(),
                "downloads_media": summarize_downloads_media(),
            })
            return

        self._send_json(404, {"error": "Bulunamadı"})


def main():
    global APP_TOKEN
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--token", type=str, default=os.environ.get("APP_TOKEN", ""))
    args = parser.parse_args()
    if not args.token:
        print("ERROR: --token or APP_TOKEN required", file=sys.stderr)
        sys.exit(1)
    APP_TOKEN = args.token

    server = ThreadingHTTPServer(("127.0.0.1", args.port), RequestHandler)
    bound_port = server.server_address[1]
    print(f"READY {bound_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
