#!/usr/bin/env python3
"""
2_detayli_kopya_ve_cache_analizi.py
-----------------------------------
1. Library/Caches, Library/Application Support, Movies/CapCut önbellek boyutlarını,
2. Projelerdeki .claude/worktrees geçici çalışma kopyalarını,
3. Geçici klasörler (worktrees, node_modules, cache) hariç tutularak doğrudan
   kullanıcı klasörlerindeki (Documents, Downloads, Desktop, Movies vb.)
   birebir kopya videoları ve kopya dosyaları listeler.

Kullanım:
    python3 2_detayli_kopya_ve_cache_analizi.py
"""

import os
import subprocess
import hashlib
from collections import defaultdict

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


def full_hash(fp):
    h = hashlib.md5()
    with open(fp, 'rb') as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def main():
    print("=== LIBRARY/CACHES ALT KLASÖRLERİ (>= 50MB) ===")
    for sz, p in du_children(os.path.join(HOME, "Library/Caches"), 50):
        print(f"{fmt_size(sz):>10}  {p}")

    print("\n=== LIBRARY/APPLICATION SUPPORT ALT KLASÖRLERİ (>= 200MB) ===")
    for sz, p in du_children(os.path.join(HOME, "Library/Application Support"), 200):
        print(f"{fmt_size(sz):>10}  {p}")

    print("\n=== CAPCUT & MOVIES KLASÖRLERİ (>= 10MB) ===")
    for sz, p in du_children(os.path.join(HOME, "Movies"), 10):
        print(f"{fmt_size(sz):>10}  {p}")
    for sz, p in du_children(os.path.join(HOME, "Movies/CapCut/User Data/Cache"), 10):
        print(f"{fmt_size(sz):>10}  {p}")

    print("\n=== CLAUDE WORKTREES KLASÖRLERİ ===")
    worktrees = []
    for root, dirs, _ in os.walk(HOME, topdown=True):
        if root.startswith(os.path.join(HOME, "Library")) or root.startswith(os.path.join(HOME, ".Trash")):
            dirs[:] = []
            continue
        if "node_modules" in dirs:
            dirs.remove("node_modules")
        if ".git" in dirs:
            dirs.remove(".git")
        if root.endswith("/.claude/worktrees"):
            for d in dirs:
                worktrees.append(os.path.join(root, d))
            dirs[:] = []

    if worktrees:
        res = subprocess.run(
            ["du", "-sk"] + worktrees,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        wt_items = []
        for line in res.stdout.strip().splitlines():
            parts = line.split('\t', 1)
            if len(parts) == 2:
                wt_items.append((int(parts[0]) * 1024, parts[1]))
        wt_items.sort(reverse=True)
        total_wt = sum(x[0] for x in wt_items)
        print(f"Toplam .claude/worktrees boyutu: {fmt_size(total_wt)} ({len(wt_items)} adet)")
        for sz, p in wt_items[:35]:
            print(f"{fmt_size(sz):>10}  {p}")

    print("\n=== KULLANICI KLASÖRLERİNDEKİ TEKRAR EDEN DOSYALAR (WORKTREE & CACHE HARİÇ) ===")
    VIDEO_EXTS = {'.mp4', '.mov', '.mkv', '.avi', '.webm', '.m4v', '.flv', '.wmv', '.mpg', '.mpeg', '.3gp'}
    size_map = defaultdict(list)

    scan_folders = ["Documents", "Downloads", "Desktop", "Movies", "Pictures", "Music", "Public", "wordle", "dev", "orca"]
    for folder in scan_folders:
        base = os.path.join(HOME, folder)
        if not os.path.exists(base):
            continue
        for root, dirs, files in os.walk(base, topdown=True):
            dirs[:] = [
                d for d in dirs
                if d not in {
                    "node_modules", ".git", "__pycache__", ".venv", "venv",
                    ".next", "dist", "build", "Pods", ".dart_tool", "worktrees"
                }
            ]
            if "/CapCut/User Data/Cache" in root:
                continue
            for f in files:
                fp = os.path.join(root, f)
                if os.path.islink(fp):
                    continue
                try:
                    sz = os.stat(fp).st_size
                except Exception:
                    continue
                if sz >= 1 * 1024 * 1024:
                    size_map[sz].append(fp)

    user_dups = []
    video_dups = []
    for sz, paths in size_map.items():
        if len(paths) < 2:
            continue
        by_hash = defaultdict(list)
        for p in paths:
            try:
                by_hash[full_hash(p)].append(p)
            except Exception:
                pass
        for _, plist in by_hash.items():
            if len(plist) >= 2:
                wasted = sz * (len(plist) - 1)
                ext = os.path.splitext(plist[0])[1].lower()
                if ext in VIDEO_EXTS:
                    video_dups.append((wasted, sz, plist))
                else:
                    user_dups.append((wasted, sz, plist))

    video_dups.sort(reverse=True)
    user_dups.sort(reverse=True)

    print(f"\n--- TEKRAR EDEN VİDEOLAR ({len(video_dups)} grup, israf: {fmt_size(sum(x[0] for x in video_dups))}) ---")
    for wasted, sz, plist in video_dups:
        print(f"[İsraf: {fmt_size(wasted)} | Adet: {fmt_size(sz)}]")
        for p in plist:
            print(f"  - {p}")

    print(f"\n--- DİĞER TEKRAR EDEN KULLANICI DOSYALARI >= 5MB ({len(user_dups)} grup, toplam israf: {fmt_size(sum(x[0] for x in user_dups))}) ---")
    for wasted, sz, plist in user_dups[:60]:
        if wasted < 5 * 1024 * 1024:
            break
        print(f"[İsraf: {fmt_size(wasted)} | Adet: {fmt_size(sz)}]")
        for p in plist:
            print(f"  - {p}")


if __name__ == "__main__":
    main()
