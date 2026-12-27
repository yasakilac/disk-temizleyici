#!/usr/bin/env python3
"""
1_disk_ve_video_tarama.py
-------------------------
Kullanıcı dizinindeki:
1. En büyük ana klasörleri ve Library alt klasörlerini,
2. Geliştirici ve önbellek (Xcode, Docker, npm, cache, gradle) klasörlerini,
3. Tüm node_modules klasörlerini ve boyutlarını,
4. 5 MB üzeri tüm video dosyalarını (.mp4, .mov, .webm, .mkv vb.),
5. 50 MB üzeri tüm büyük dosyaları (.zip, .dmg, .pkg, .gz vb.),
6. 2 MB üzeri birebir aynı (MD5 özeti eşleşen) tekrar eden (duplicate) dosyaları bulur.

Kullanım:
    python3 1_disk_ve_video_tarama.py
    python3 1_disk_ve_video_tarama.py > tarama_sonucu.txt
"""

import os
import hashlib
from collections import defaultdict
import subprocess

HOME = os.path.expanduser("~")


def fmt_size(num):
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if abs(num) < 1024.0:
            return f"{num:3.1f} {unit}"
        num /= 1024.0
    return f"{num:.1f} PB"


def du_children(parent, min_mb=50):
    if not os.path.exists(parent):
        return []
    try:
        children = [os.path.join(parent, d) for d in os.listdir(parent)]
    except Exception:
        return []
    if not children:
        return []
    res = subprocess.run(
        ["du", "-sk"] + children,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    items = []
    for line in res.stdout.strip().splitlines():
        parts = line.split('\t', 1)
        if len(parts) == 2:
            try:
                sz = int(parts[0]) * 1024
                if sz >= min_mb * 1024 * 1024:
                    items.append((sz, parts[1]))
            except ValueError:
                pass
    items.sort(reverse=True)
    return items


def fast_hash(fp, sz):
    """Dosyanın başından, ortasından ve sonundan 64KB okuyarak hızlı ön-özet çıkarır."""
    h = hashlib.md5()
    with open(fp, 'rb') as f:
        h.update(f.read(65536))
        if sz > 131072:
            f.seek(sz // 2)
            h.update(f.read(65536))
            f.seek(max(0, sz - 65536))
            h.update(f.read(65536))
    return h.hexdigest()


def full_hash(fp):
    """Dosyanın tam MD5 özetini çıkarır."""
    h = hashlib.md5()
    with open(fp, 'rb') as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def main():
    print("=== 1. ANA KLASÖRLER (>= 50MB) ===")
    for sz, path in du_children(HOME, 50)[:30]:
        print(f"{fmt_size(sz):>10}  {path}")

    print("\n=== 2. LIBRARY ALT KLASÖRLERİ (>= 100MB) ===")
    for sz, path in du_children(os.path.join(HOME, "Library"), 100)[:30]:
        print(f"{fmt_size(sz):>10}  {path}")

    print("\n=== 3. ÖZEL ÖNBELLEK VE GELİŞTİRİCİ KLASÖRLERİ ===")
    check_paths = [
        os.path.join(HOME, ".Trash"),
        os.path.join(HOME, "Library/Caches"),
        os.path.join(HOME, "Library/Developer/Xcode/DerivedData"),
        os.path.join(HOME, "Library/Developer/Xcode/Archives"),
        os.path.join(HOME, "Library/Developer/Xcode/iOS DeviceSupport"),
        os.path.join(HOME, "Library/Developer/CoreSimulator/Caches"),
        os.path.join(HOME, "Library/Developer/CoreSimulator/Devices"),
        os.path.join(HOME, "Library/Application Support/Google/Chrome"),
        os.path.join(HOME, "Library/Containers/com.docker.docker"),
        os.path.join(HOME, ".npm"),
        os.path.join(HOME, ".cache"),
        os.path.join(HOME, ".gradle"),
        os.path.join(HOME, ".cocoapods"),
        "/Library/Developer/CoreSimulator",
    ]
    for p in check_paths:
        if os.path.exists(p):
            res = subprocess.run(
                ["du", "-sk", p],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
            )
            if res.stdout:
                try:
                    sz = int(res.stdout.split('\t')[0]) * 1024
                    if sz > 10 * 1024 * 1024:
                        print(f"{fmt_size(sz):>10}  {p}")
                except Exception:
                    pass

    VIDEO_EXTS = {
        '.mp4', '.mov', '.mkv', '.avi', '.webm', '.m4v',
        '.flv', '.wmv', '.mpg', '.mpeg', '.3gp', '.ts'
    }

    videos = []
    large_files = []
    size_map = defaultdict(list)
    node_modules_dirs = []

    for root, dirs, files in os.walk(HOME, topdown=True):
        if root in {os.path.join(HOME, "Library"), os.path.join(HOME, ".Trash")}:
            dirs[:] = []
            continue
        if "node_modules" in dirs:
            nm_path = os.path.join(root, "node_modules")
            node_modules_dirs.append(nm_path)
            dirs.remove("node_modules")
        dirs[:] = [
            d for d in dirs
            if d not in {".git", "__pycache__", ".venv", "venv", ".next", "dist", "build"}
        ]

        for f in files:
            fp = os.path.join(root, f)
            if os.path.islink(fp):
                continue
            try:
                sz = os.stat(fp).st_size
            except Exception:
                continue
            ext = os.path.splitext(f)[1].lower()
            if ext in VIDEO_EXTS and sz >= 5 * 1024 * 1024:
                videos.append((sz, fp))
            if sz >= 50 * 1024 * 1024:
                large_files.append((sz, fp))
            if sz >= 2 * 1024 * 1024:
                size_map[sz].append(fp)

    print(f"\n=== 4. NODE_MODULES KLASÖRLERİ ({len(node_modules_dirs)} adet) ===")
    nm_sizes = []
    for nm in node_modules_dirs:
        res = subprocess.run(
            ["du", "-sk", nm],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        if res.stdout:
            try:
                sz = int(res.stdout.split('\t')[0]) * 1024
                nm_sizes.append((sz, nm))
            except Exception:
                pass
    nm_sizes.sort(reverse=True)
    for sz, nm in nm_sizes[:30]:
        print(f"{fmt_size(sz):>10}  {nm}")

    print(f"\n=== 5. VİDEOLAR >= 5MB ({len(videos)} adet) ===")
    videos.sort(reverse=True)
    for sz, fp in videos[:80]:
        print(f"{fmt_size(sz):>10}  {fp}")

    print(f"\n=== 6. BÜYÜK DOSYALAR >= 50MB ({len(large_files)} adet) ===")
    large_files.sort(reverse=True)
    for sz, fp in large_files[:80]:
        print(f"{fmt_size(sz):>10}  {fp}")

    print("\n=== 7. TEKRAR EDEN (DUPLICATE) DOSYALAR >= 2MB ===")
    dups = []
    for sz, paths in size_map.items():
        if len(paths) < 2:
            continue
        fh_map = defaultdict(list)
        for p in paths:
            try:
                fh_map[fast_hash(p, sz)].append(p)
            except Exception:
                pass
        for fh, p_list in fh_map.items():
            if len(p_list) < 2:
                continue
            real_map = defaultdict(list)
            for p in p_list:
                try:
                    real_map[full_hash(p)].append(p)
                except Exception:
                    pass
            for rh, final_list in real_map.items():
                if len(final_list) >= 2:
                    wasted = sz * (len(final_list) - 1)
                    dups.append((wasted, sz, final_list))

    dups.sort(reverse=True)
    total_dup_wasted = sum(w for w, _, _ in dups)
    print(f"Toplam tekrar eden grup: {len(dups)}, Boşa harcanan alan: {fmt_size(total_dup_wasted)}")
    for wasted, sz, plist in dups[:60]:
        print(f"\n[İsraf: {fmt_size(wasted)} | Adet: {fmt_size(sz)}]")
        for p in plist:
            print(f"  - {p}")


if __name__ == "__main__":
    main()
