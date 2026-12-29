"""
TrayTune version 1.1 - build-time helper (build.bat runs it; you never need to).

Writes two files into ./assets:
  TrayTune.ico     the same green play-button icon the tray shows, at every size Windows asks for
  version_info.txt   the "Details" tab of the exe: name, description, version, publisher.
                     This is what Task Manager, Settings > Startup apps and Explorer display,
                     so the app shows up as "Tray Tune" instead of an anonymous program.
"""
import argparse
import os
import re
import struct

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt, QBuffer, QByteArray, QIODevice, QPointF
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPolygonF

ACCENT, DARK = "#1ed760", "#000000"            # same colours as the tray icon in traytune.py
SIZES = (16, 24, 32, 48, 64, 128, 256)


def render(size):
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    k = size / 64.0
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(ACCENT))
    p.drawEllipse(QPointF(32 * k, 32 * k), 30 * k, 30 * k)
    p.setBrush(QColor(DARK))
    p.drawPolygon(QPolygonF([QPointF(25 * k, 17 * k), QPointF(25 * k, 47 * k), QPointF(49 * k, 32 * k)]))
    p.end()
    return img


def png_bytes(img):
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return bytes(ba)


def write_ico(path):
    pngs = [(s, png_bytes(render(s))) for s in SIZES]
    head = struct.pack("<HHH", 0, 1, len(pngs))
    offset = 6 + 16 * len(pngs)
    entries, blobs = b"", b""
    for s, data in pngs:
        dim = 0 if s >= 256 else s                       # 0 means 256 in the ICO format
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset + len(blobs))
        blobs += data
    with open(path, "wb") as f:
        f.write(head + entries + blobs)


VERSION_TEMPLATE = """# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=({a}, {b}, {c}, {d}),
    prodvers=({a}, {b}, {c}, {d}),
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
    ),
  kids=[
    StringFileInfo(
      [
      StringTable(
        u'040904B0',
        [StringStruct(u'CompanyName', u'{publisher}'),
        StringStruct(u'FileDescription', u'{name} - system tray music player'),
        StringStruct(u'FileVersion', u'{a}.{b}.{c}.{d}'),
        StringStruct(u'InternalName', u'TrayTune'),
        StringStruct(u'LegalCopyright', u'Copyright (c) {publisher}'),
        StringStruct(u'OriginalFilename', u'TrayTune.exe'),
        StringStruct(u'ProductName', u'{name}'),
        StringStruct(u'ProductVersion', u'{a}.{b}.{c}.{d}')])
      ]),
    VarFileInfo([VarStruct(u'Translation', [1033, 1200])])
  ]
)
"""


def write_version(path, publisher, version, name="Tray Tune"):
    nums = [int(x) for x in re.findall(r"\d+", version)] + [0, 0, 0, 0]
    a, b, c, d = nums[:4]
    clean = lambda s: re.sub(r"[^\w .,&()+-]", "", s).strip() or "Tray Tune"   # no quotes/backslashes in a Python literal
    with open(path, "w", encoding="utf-8") as f:
        f.write(VERSION_TEMPLATE.format(a=a, b=b, c=c, d=d, publisher=clean(publisher), name=clean(name)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--publisher", default="Tray Tune")
    ap.add_argument("--version", default="1.1.0")
    ap.add_argument("--out", default="assets")
    args = ap.parse_args()
    QGuiApplication([])                                   # Qt needs one object alive to paint
    os.makedirs(args.out, exist_ok=True)
    write_ico(os.path.join(args.out, "TrayTune.ico"))
    write_version(os.path.join(args.out, "version_info.txt"), args.publisher, args.version)
    print("wrote", os.path.join(args.out, "TrayTune.ico"), "and", os.path.join(args.out, "version_info.txt"))


if __name__ == "__main__":
    main()
