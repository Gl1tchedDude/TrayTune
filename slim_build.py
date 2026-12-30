"""TrayTune 1.1 build helper.  slim_build.py prune <folder>  |  slim_build.py pack <folder> <out.cab>"""
import fnmatch
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

# parts of Qt and Python that a widgets + audio app never loads
UNUSED = ["opengl32sw.dll", "Qt6Quick*.dll", "Qt6Qml*.dll", "Qt6Pdf*.dll", "Qt6VirtualKeyboard*.dll",
          "Qt6Designer*.dll", "Qt6Charts*.dll", "Qt63D*.dll", "qpdf.dll", "qtga.dll", "qtiff.dll", "qwbmp.dll",
          "qicns.dll", "qdirect2d.dll", "qminimal.dll", "*.qm", "*.pyi", "*.lib"]
UNUSED_DIRS = {"translations", "qml", "qmltooling", "platforminputcontexts", "virtualkeyboard", "numpy", "numpy.libs"}


def size(folder):
    return sum(p.stat().st_size for p in folder.rglob("*") if p.is_file()) / 1e6


def prune(folder):
    before = size(folder)
    for root, dirs, files in os.walk(folder):
        for d in [d for d in dirs if d.lower() in UNUSED_DIRS]:
            shutil.rmtree(os.path.join(root, d))
            dirs.remove(d)
        for f in files:
            if any(fnmatch.fnmatch(f.lower(), pattern.lower()) for pattern in UNUSED):
                os.remove(os.path.join(root, f))
    print(f"Trimmed the app from {before:.1f} MB to {size(folder):.1f} MB")


def pack(folder, out):
    """One uncompressed zip, then Windows' own LZX cabinet compression over the whole thing."""
    out = Path(out)
    zip_path = out.with_suffix(".zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_STORED) as z:
        for p in folder.rglob("*"):
            if p.is_file():
                z.write(p, p.relative_to(folder).as_posix())
    subprocess.run(["makecab", "/D", "CompressionType=LZX", "/D", "CompressionMemory=21",
                    str(zip_path), str(out)], check=True, stdout=subprocess.DEVNULL)
    zip_path.unlink()
    print(f"Compressed {size(folder):.1f} MB to {out.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    if sys.argv[1] == "prune":
        prune(Path(sys.argv[2]))
    else:
        pack(Path(sys.argv[2]), sys.argv[3])
