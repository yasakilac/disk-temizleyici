#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
APP_NAME="Disk Temizleyici"
BUNDLE_PATH="${1:-$HOME/Desktop}/${APP_NAME}.app"
CONTENTS="${BUNDLE_PATH}/Contents"
MACOS_DIR="${CONTENTS}/MacOS"
RES_DIR="${CONTENTS}/Resources"

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "${TMP_DIR}"' EXIT

echo "==> 1. İkon oluşturuluyor..."
ICONSET="${TMP_DIR}/AppIcon.iconset"
mkdir -p "${ICONSET}"

python3 - "${ICONSET}" <<'EOF'
import math
import os
import struct
import sys
import zlib

iconset_dir = sys.argv[1]
sizes = [
    (16, "icon_16x16.png"),
    (32, "icon_16x16@2x.png"),
    (32, "icon_32x32.png"),
    (64, "icon_32x32@2x.png"),
    (128, "icon_128x128.png"),
    (256, "icon_128x128@2x.png"),
    (256, "icon_256x256.png"),
    (512, "icon_256x256@2x.png"),
    (512, "icon_512x512.png"),
    (1024, "icon_512x512@2x.png"),
]

def write_png(path, width, height, rgba_rows):
    def chunk(tag, data):
        return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + row for row in rgba_rows)
    ihdr = struct.pack("!IIBBBBB", width, height, 8, 6, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)

def render_icon(px):
    # Render on 256 max grid then scale or render directly for <=256, for 512/1024 render 256 & nearest/bilinear?
    # Actually fast direct math at 256 and upscaling or direct rendering: let's render 128x128 once? No, smooth edges at native px up to 256, or quick direct loop:
    c = (px - 1) / 2.0
    half_box = px * 0.42
    rad = px * 0.18
    inner_box = half_box - rad
    r_outer = px * 0.26
    r_inner = px * 0.18
    r_dot = px * 0.085
    rows = []
    for y in range(px):
        row = bytearray(px * 4)
        dy = abs(y - c)
        t_y = y / max(1, px - 1)
        for x in range(px):
            dx = abs(x - c)
            qx = max(dx - inner_box, 0.0)
            qy = max(dy - inner_box, 0.0)
            dist_rect = math.hypot(qx, qy) - rad
            if dist_rect > 1.0:
                continue
            alpha = max(0.0, min(1.0, 0.5 - dist_rect))
            t = (x / max(1, px - 1) + t_y) * 0.5
            r = 10 + (46 - 10) * t
            g = 132 + (209 - 132) * t
            b = 255 + (112 - 255) * t
            dc = math.hypot(x - c, y - c)
            # Ring + center dot in white
            ring_alpha = 0.0
            if r_inner - 1.0 <= dc <= r_outer + 1.0:
                d_ring = max(dc - r_outer, r_inner - dc)
                ring_alpha = max(0.0, min(1.0, 0.5 - d_ring)) * 0.94
            if dc <= r_dot + 1.0:
                dot_alpha = max(0.0, min(1.0, 0.5 - (dc - r_dot)))
                ring_alpha = max(ring_alpha, dot_alpha)
            r = r * (1.0 - ring_alpha) + 255.0 * ring_alpha
            g = g * (1.0 - ring_alpha) + 255.0 * ring_alpha
            b = b * (1.0 - ring_alpha) + 255.0 * ring_alpha
            idx = x * 4
            row[idx] = int(r)
            row[idx + 1] = int(g)
            row[idx + 2] = int(b)
            row[idx + 3] = int(alpha * 255)
        rows.append(bytes(row))
    return rows

cache = {}
for px, name in sizes:
    if px not in cache:
        if px <= 256:
            cache[px] = render_icon(px)
        else:
            # Upscale 256 cleanly by 2x or 4x for speed
            base = cache.get(256) or render_icon(256)
            cache[256] = base
            factor = px // 256
            up_rows = []
            for row in base:
                expanded = bytearray()
                for i in range(0, len(row), 4):
                    expanded.extend(row[i:i+4] * factor)
                b_exp = bytes(expanded)
                for _ in range(factor):
                    up_rows.append(b_exp)
            cache[px] = up_rows
    write_png(os.path.join(iconset_dir, name), px, px, cache[px])
EOF

iconutil -c icns "${ICONSET}" -o "${TMP_DIR}/AppIcon.icns"

echo "==> 2. Universal Swift uygulaması (arm64 + x86_64) derleniyor..."
rm -rf "${BUNDLE_PATH}"
mkdir -p "${MACOS_DIR}" "${RES_DIR}"

swiftc -O -target arm64-apple-macosx12.0 "${SCRIPT_DIR}/main.swift" \
    -framework Cocoa \
    -framework WebKit \
    -o "${TMP_DIR}/DiskTemizleyici_arm64"

swiftc -O -target x86_64-apple-macosx12.0 "${SCRIPT_DIR}/main.swift" \
    -framework Cocoa \
    -framework WebKit \
    -o "${TMP_DIR}/DiskTemizleyici_x86_64"

lipo -create \
    "${TMP_DIR}/DiskTemizleyici_arm64" \
    "${TMP_DIR}/DiskTemizleyici_x86_64" \
    -output "${MACOS_DIR}/DiskTemizleyici"

echo "==> 3. Paket kaynakları kopyalanıyor..."
cp "${SCRIPT_DIR}/server.py" "${RES_DIR}/server.py"
cp "${SCRIPT_DIR}/index.html" "${RES_DIR}/index.html"
cp "${TMP_DIR}/AppIcon.icns" "${RES_DIR}/AppIcon.icns"
chmod +x "${RES_DIR}/server.py" "${MACOS_DIR}/DiskTemizleyici"

cat > "${CONTENTS}/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleDevelopmentRegion</key>
    <string>tr</string>
    <key>CFBundleExecutable</key>
    <string>DiskTemizleyici</string>
    <key>CFBundleIconFile</key>
    <string>AppIcon</string>
    <key>CFBundleIdentifier</key>
    <string>com.disktemizleyici.app</string>
    <key>CFBundleInfoDictionaryVersion</key>
    <string>6.0</string>
    <key>CFBundleName</key>
    <string>Disk Temizleyici</string>
    <key>CFBundleDisplayName</key>
    <string>Disk Temizleyici</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleShortVersionString</key>
    <string>1.0.0</string>
    <key>CFBundleVersion</key>
    <string>1</string>
    <key>LSMinimumSystemVersion</key>
    <string>12.0</string>
    <key>NSHighResolutionCapable</key>
    <true/>
</dict>
</plist>
PLIST

echo "==> 4. Ad-hoc imzalanıyor..."
codesign --force --deep --sign - "${BUNDLE_PATH}"
codesign -v "${BUNDLE_PATH}"

echo "==> TAMAMLANDI: ${BUNDLE_PATH}"
