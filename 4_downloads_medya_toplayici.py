#!/usr/bin/env python3
"""
4_downloads_medya_toplayici.py
------------------------------
Yalnızca ~/Downloads klasöründeki dağınık görselleri, videoları ve saf medya
klasörlerini Google Drive'a yüklenebilmesi için tek bir klasör altında toplar:
    ~/Downloads/Drive_Yuklenecek_Medya/
        ├── Gorseller/
        └── Videolar/

Güvenlik kuralları:
- Yalnızca ~/Downloads içinde çalışır (Documents, Pictures, Movies vb. dokunmaz).
- .app paketlerine, vpn-configler / wireguard klasörlerine ve çok dosyalı proje
  klasörlerine (HTML/JS sunumları, Premiere proje dosyaları vb.) dokunmaz.
- Aynı disk bölümü içinde shutil.move kullandığı için ek disk alanı tüketmez.
- İsim çakışmasında üzerine yazmaz (_1, _2 ekler) ve taşıma manifesti kaydeder.

Kullanım:
    python3 4_downloads_medya_toplayici.py --dry-run   # Taşınacak dosyaları önizler
    python3 4_downloads_medya_toplayici.py             # Dosyaları taşır
"""

import json
import os
import shutil
import sys
import unicodedata

HOME = os.path.expanduser("~")
DOWNLOADS = os.path.join(HOME, "Downloads")
DEST_ROOT = os.path.join(DOWNLOADS, "Drive_Yuklenecek_Medya")
DEST_IMAGES = os.path.join(DEST_ROOT, "Gorseller")
DEST_VIDEOS = os.path.join(DEST_ROOT, "Videolar")
MANIFEST_PATH = os.path.join(DEST_ROOT, "tasima_listesi.json")

# Kişiye özel klasör adları koda yazılmaz; isteğe bağlı ~/.disk_temizleyici.json dosyasından okunur (README).
try:
    with open(os.path.join(HOME, ".disk_temizleyici.json"), encoding="utf-8") as _f:
        AYAR = json.load(_f)
except FileNotFoundError:
    AYAR = {}

DRY_RUN = "--dry-run" in sys.argv

IMG_EXTS = {
    ".jpg", ".jpeg", ".png", ".heic", ".webp", ".gif", ".tiff",
    ".tif", ".bmp", ".svg", ".psd", ".raw", ".cr2", ".nef", ".dng",
}
VID_EXTS = {
    ".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".flv",
    ".wmv", ".mpg", ".mpeg", ".3gp", ".mts",
}

# Saf medya / video alt klasörleri (NFC normalize edilerek eşleştirilir)
ALBUM_FOLDERS_BOTH = set(AYAR.get("album_hepsi", []))
ALBUM_FOLDERS_IMAGES = set(AYAR.get("album_gorsel", []))
ALBUM_FOLDERS_VIDEOS = set(AYAR.get("album_video", []))
CURATED_VIDEO_FILES = {tuple(x) for x in AYAR.get("tek_videolar", [])}


def fmt_size(num):
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if abs(num) < 1024.0:
            return f"{num:3.1f} {unit}"
        num /= 1024.0
    return f"{num:.1f} PB"


def nfc(text):
    return unicodedata.normalize("NFC", text)


def unique_dest_path(target_path, planned_targets):
    if not os.path.exists(target_path) and target_path not in planned_targets:
        return target_path
    base, ext = os.path.splitext(target_path)
    idx = 1
    while True:
        candidate = f"{base}_{idx}{ext}"
        if not os.path.exists(candidate) and candidate not in planned_targets:
            return candidate
        idx += 1


def collect_moves():
    moves = []  # (src, dst, category, size)
    planned_targets = set()
    cleanup_dirs = []

    if not os.path.isdir(DOWNLOADS):
        raise RuntimeError(f"Downloads klasörü bulunamadı: {DOWNLOADS}")

    for entry in sorted(os.listdir(DOWNLOADS)):
        src_path = os.path.join(DOWNLOADS, entry)
        if os.path.islink(src_path):
            continue

        entry_nfc = nfc(entry)

        # 1. Üst seviye tekil görsel ve video dosyaları
        if os.path.isfile(src_path):
            ext = os.path.splitext(entry)[1].lower()
            sz = os.path.getsize(src_path)
            if ext in IMG_EXTS:
                dst = unique_dest_path(os.path.join(DEST_IMAGES, entry), planned_targets)
                planned_targets.add(dst)
                moves.append((src_path, dst, "image", sz))
            elif ext in VID_EXTS:
                dst = unique_dest_path(os.path.join(DEST_VIDEOS, entry), planned_targets)
                planned_targets.add(dst)
                moves.append((src_path, dst, "video", sz))
            continue

        # 2. Seçili saf medya klasörleri
        if not os.path.isdir(src_path):
            continue
        if entry == "Drive_Yuklenecek_Medya" or entry.endswith(".app"):
            continue

        if entry_nfc in ALBUM_FOLDERS_BOTH:
            cleanup_dirs.append(src_path)
            for root, _, files in os.walk(src_path):
                for f in sorted(files):
                    fp = os.path.join(root, f)
                    if os.path.islink(fp):
                        continue
                    ext = os.path.splitext(f)[1].lower()
                    sz = os.path.getsize(fp)
                    if ext in IMG_EXTS:
                        dst = unique_dest_path(
                            os.path.join(DEST_IMAGES, entry_nfc, f), planned_targets
                        )
                        planned_targets.add(dst)
                        moves.append((fp, dst, "image", sz))
                    elif ext in VID_EXTS:
                        dst = unique_dest_path(
                            os.path.join(DEST_VIDEOS, entry_nfc, f), planned_targets
                        )
                        planned_targets.add(dst)
                        moves.append((fp, dst, "video", sz))

        elif entry_nfc in ALBUM_FOLDERS_IMAGES:
            cleanup_dirs.append(src_path)
            for root, _, files in os.walk(src_path):
                for f in sorted(files):
                    fp = os.path.join(root, f)
                    if os.path.islink(fp):
                        continue
                    ext = os.path.splitext(f)[1].lower()
                    if ext in IMG_EXTS:
                        sz = os.path.getsize(fp)
                        dst = unique_dest_path(
                            os.path.join(DEST_IMAGES, entry_nfc, f), planned_targets
                        )
                        planned_targets.add(dst)
                        moves.append((fp, dst, "image", sz))

        elif entry_nfc in ALBUM_FOLDERS_VIDEOS:
            cleanup_dirs.append(src_path)
            for root, _, files in os.walk(src_path):
                for f in sorted(files):
                    fp = os.path.join(root, f)
                    if os.path.islink(fp):
                        continue
                    ext = os.path.splitext(f)[1].lower()
                    if ext in VID_EXTS or ext == ".srt":
                        sz = os.path.getsize(fp)
                        dst = unique_dest_path(
                            os.path.join(DEST_VIDEOS, entry_nfc, f), planned_targets
                        )
                        planned_targets.add(dst)
                        cat = "video" if ext in VID_EXTS else "subtitle"
                        moves.append((fp, dst, cat, sz))

        else:
            for folder_key, fname in CURATED_VIDEO_FILES:
                if entry_nfc == folder_key:
                    fp = os.path.join(src_path, fname)
                    if os.path.isfile(fp) and not os.path.islink(fp):
                        sz = os.path.getsize(fp)
                        dst = unique_dest_path(
                            os.path.join(DEST_VIDEOS, entry_nfc, fname), planned_targets
                        )
                        planned_targets.add(dst)
                        moves.append((fp, dst, "video", sz))

    return moves, cleanup_dirs


def remove_empty_media_dir(dir_path):
    if not os.path.isdir(dir_path):
        return
    remaining = os.listdir(dir_path)
    if remaining == [".DS_Store"]:
        os.remove(os.path.join(dir_path, ".DS_Store"))
        remaining = []
    if not remaining:
        os.rmdir(dir_path)
        print(f"[BOŞ KLASÖR SİLİNDİ] {dir_path}")


def main():
    mode = "ÖNİZLEME (--dry-run)" if DRY_RUN else "TAŞIMA MODU"
    print(f"=== DOWNLOADS MEDYA TOPLAYICI ({mode}) ===")

    moves, cleanup_dirs = collect_moves()
    img_moves = [m for m in moves if m[2] == "image"]
    vid_moves = [m for m in moves if m[2] == "video"]
    sub_moves = [m for m in moves if m[2] == "subtitle"]

    img_bytes = sum(m[3] for m in img_moves)
    vid_bytes = sum(m[3] for m in vid_moves)
    sub_bytes = sum(m[3] for m in sub_moves)

    print(f"Görseller : {len(img_moves)} dosya ({fmt_size(img_bytes)})")
    print(f"Videolar  : {len(vid_moves)} dosya ({fmt_size(vid_bytes)})")
    if sub_moves:
        print(f"Altyazılar: {len(sub_moves)} dosya ({fmt_size(sub_bytes)})")
    print(f"Toplam    : {len(moves)} dosya ({fmt_size(img_bytes + vid_bytes + sub_bytes)})")

    if DRY_RUN:
        for src, dst, cat, sz in moves[:25]:
            print(f"[ÖNİZLEME - {cat}] {fmt_size(sz):>9}  {src} -> {dst}")
        if len(moves) > 25:
            print(f"... ve {len(moves) - 25} dosya daha.")
        return

    os.makedirs(DEST_IMAGES, exist_ok=True)
    os.makedirs(DEST_VIDEOS, exist_ok=True)

    manifest = {}
    for src, dst, cat, sz in moves:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.move(src, dst)
        manifest[dst] = src

    for d in cleanup_dirs:
        remove_empty_media_dir(d)

    os.makedirs(os.path.dirname(MANIFEST_PATH), exist_ok=True)
    with open(MANIFEST_PATH, "w", encoding="utf-8") as mf:
        json.dump(manifest, mf, ensure_ascii=False, indent=2)

    print(f"\n[TAMAMLANDI] Hedef klasör: {DEST_ROOT}")
    print(f"Manifest kaydedildi: {MANIFEST_PATH}")


if __name__ == "__main__":
    main()
