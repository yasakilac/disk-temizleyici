#!/usr/bin/env python3
"""
3_guvenli_onbellek_temizleyici.py
---------------------------------
Kişisel verilere ve proje kaynak kodlarına dokunmadan:
- ~/Library/Caches altındaki tarayıcı/uygulama önbelleklerini,
- Xcode DerivedData, iOS DeviceSupport ve CoreSimulator önbelleklerini,
- ~/.npm/_cacache, ~/.gradle/caches, ~/Library/pnpm/store paket önbelleklerini,
- ~/Movies/CapCut/User Data/Cache geçici render önbelleklerini,
- Projelerdeki .claude/worktrees/*/node_modules geçici bağımlılık klasörlerini temizler.

Kullanım:
    python3 3_guvenli_onbellek_temizleyici.py --dry-run   # Sadece ne kadar yer açılacağını gösterir (silmez)
    python3 3_guvenli_onbellek_temizleyici.py             # Güvenli önbellekleri temizler
"""

import os
import sys
import shutil
import subprocess

HOME = os.path.expanduser("~")
DRY_RUN = "--dry-run" in sys.argv


def fmt_size(num):
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if abs(num) < 1024.0:
            return f"{num:3.1f} {unit}"
        num /= 1024.0
    return f"{num:.1f} PB"


def get_dir_size(path):
    if not os.path.exists(path):
        return 0
    res = subprocess.run(
        ["du", "-sk", path],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    if res.stdout:
        try:
            return int(res.stdout.split('\t')[0]) * 1024
        except Exception:
            pass
    return 0


def safe_delete(path, label):
    if not os.path.exists(path):
        return 0
    sz = (
        get_dir_size(path)
        if os.path.isdir(path) and not os.path.islink(path)
        else os.path.getsize(path)
    )
    if sz == 0:
        return 0
    if DRY_RUN:
        print(f"[ÖNİZLEME - SİLİNECEK] {fmt_size(sz):>10}  {label} ({path})")
        return sz
    try:
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path, ignore_errors=True)
        else:
            os.remove(path)
        rem = get_dir_size(path) if os.path.exists(path) else 0
        freed = max(0, sz - rem)
        print(f"[TEMİZLENDİ] {fmt_size(freed):>10}  {label} ({path})")
        return freed
    except Exception as e:
        print(f"[HATA] {path}: {e}")
        return 0


def main():
    mode_str = "ÖNİZLEME MODU (--dry-run)" if DRY_RUN else "TEMİZLİK MODU"
    print(f"=== GÜVENLİ ÖNBELLEK TEMİZLEYİCİ ({mode_str}) ===")
    total_freed = 0

    # 1. Library/Caches güvenli hedefler
    cache_targets = [
        "ms-playwright",
        "ms-playwright-go",
        "BraveSoftware",
        "com.brave.Browser",
        "Google",
        "CocoaPods",
        "com.spotify.client",
        "pnpm",
        "orca-updater",
        "pip",
        "com.operasoftware.Opera",
        "antigravity-updater",
        "Firefox",
        "com.adobe.PremiereProBeta.26",
        "typescript",
        "Homebrew",
        "ReactNative",
        "electron",
        "Adobe",
        "node-gyp",
        "Jedi",
        "Codex",
    ]
    for ct in cache_targets:
        total_freed += safe_delete(
            os.path.join(HOME, "Library/Caches", ct),
            f"Library Cache: {ct}"
        )

    # 2. Xcode & Geliştirici önbellekleri
    total_freed += safe_delete(
        os.path.join(HOME, "Library/Developer/Xcode/DerivedData"),
        "Xcode DerivedData"
    )
    total_freed += safe_delete(
        os.path.join(HOME, "Library/Developer/Xcode/iOS DeviceSupport"),
        "Xcode iOS DeviceSupport"
    )
    total_freed += safe_delete(
        os.path.join(HOME, "Library/Developer/CoreSimulator/Caches"),
        "CoreSimulator Caches"
    )

    # 3. Paket yöneticisi önbellekleri (npm, gradle, pnpm)
    total_freed += safe_delete(os.path.join(HOME, ".npm/_cacache"), "NPM Cache (_cacache)")
    total_freed += safe_delete(os.path.join(HOME, ".gradle/caches"), "Gradle Caches")
    total_freed += safe_delete(os.path.join(HOME, "Library/pnpm/store"), "PNPM Store Cache")

    # 4. CapCut geçici render önbellekleri
    capcut_cache = os.path.join(HOME, "Movies/CapCut/User Data/Cache")
    if os.path.exists(capcut_cache):
        for d in os.listdir(capcut_cache):
            total_freed += safe_delete(
                os.path.join(capcut_cache, d),
                f"CapCut Cache: {d}"
            )

    # 5. .claude/worktrees altındaki geçici node_modules klasörleri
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
                nm = os.path.join(root, d, "node_modules")
                if os.path.exists(nm):
                    total_freed += safe_delete(nm, f"Worktree node_modules ({d})")
            dirs[:] = []

    # 6. Sistem logları ve Application Support Caches
    total_freed += safe_delete(os.path.join(HOME, "Library/Logs"), "User Library Logs")
    total_freed += safe_delete(
        os.path.join(HOME, "Library/Application Support/Caches"),
        "Application Support Caches"
    )

    # 7. Eski Claude CLI sürümleri (aktif ve en yüksek sürüm korunur)
    claude_versions_dir = os.path.join(HOME, ".local/share/claude/versions")
    if os.path.isdir(claude_versions_dir):
        keep_names = set()
        claude_bin = os.path.join(HOME, ".local/bin/claude")
        if os.path.exists(claude_bin):
            active_target = os.path.realpath(claude_bin)
            if os.path.dirname(active_target) == os.path.realpath(claude_versions_dir):
                keep_names.add(os.path.basename(active_target))
        entries = sorted(os.listdir(claude_versions_dir))
        if entries:
            def _ver_key(name):
                parts = []
                for p in name.split("."):
                    parts.append((0, int(p)) if p.isdigit() else (1, p))
                return parts
            keep_names.add(max(entries, key=_ver_key))
        for entry in entries:
            if entry not in keep_names:
                total_freed += safe_delete(
                    os.path.join(claude_versions_dir, entry),
                    f"Eski Claude CLI ({entry})"
                )

    # 8. Ek geliştirici & uygulama önbellekleri
    extra_caches = [
        (os.path.join(HOME, ".npm/_npx"), "NPM _npx Cache"),
        (os.path.join(HOME, ".cache/uv"), "uv Python Cache"),
        (os.path.join(HOME, "Library/Application Support/Claude/Cache"), "Claude Desktop Cache"),
        (os.path.join(HOME, "Library/Application Support/Claude/Code Cache"), "Claude Desktop Code Cache"),
        (os.path.join(HOME, ".pub-cache"), "Dart/Flutter Pub Cache"),
        (os.path.join(HOME, ".expo/ios-simulator-app-cache"), "Expo Simulator App Cache"),
        (os.path.join(HOME, ".codex/cache"), "Codex Cache"),
    ]
    for path, label in extra_caches:
        total_freed += safe_delete(path, label)

    # 9. Animasyon projelerindeki geçici _onbellek katman klasörleri
    kalem_dir = os.path.join(HOME, "Documents/Antigravity/animasyon/kalem")
    if os.path.isdir(kalem_dir):
        for root, dirs, _ in os.walk(kalem_dir, topdown=True):
            if "node_modules" in dirs:
                dirs.remove("node_modules")
            if ".git" in dirs:
                dirs.remove(".git")
            if "_onbellek" in dirs:
                onbellek_path = os.path.join(root, "_onbellek")
                rel = os.path.relpath(onbellek_path, kalem_dir)
                total_freed += safe_delete(onbellek_path, f"Animasyon _onbellek ({rel})")
                dirs.remove("_onbellek")

    print(f"\nTOPLAM {'AÇILABİLECEK' if DRY_RUN else 'AÇILAN'} ALAN: {fmt_size(total_freed)}")


if __name__ == "__main__":
    main()
