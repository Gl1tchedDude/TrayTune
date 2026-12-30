"""
TrayTune version 1.1

TrayTune  -  PySide6 + yt-dlp

pip install -r requirements.txt
Optional: ffmpeg.exe + ffprobe.exe on PATH or next to this file / the built exe
          (needed for MP3 conversion and embedded covers).

Left-click tray icon  -> player (bottom-right)
Right-click tray icon -> menu   (bottom-right), includes "Start with Windows"

Switches (used by build.bat; you normally never type these):
  --autostart          how Windows launches it at sign-in (quiet: no pop-ups if something is not ready yet)
  --enable-autostart   turn "Start with Windows" on and exit      --disable-autostart   turn it off and exit
  --selftest           start, load everything, exit 0 (build.bat uses it to prove a freshly signed exe still runs)
"""
import sys
import os
import zipfile
import faulthandler
import json
import time
import random
import shutil
import urllib.request
import re
import math
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed, TimeoutError as FutureTimeout
import bisect
import hashlib
import urllib.parse
import ctypes
import asyncio
from collections import deque
from pathlib import Path

from PySide6.QtCore import (QRect, Qt, QThread, Signal, QUrl, QPoint, QPointF, QRectF, QSize, QObject,
                            QTimer, QEvent, QLockFile, QDir, QPropertyAnimation, QBuffer, QByteArray, QIODevice,
                            QVariantAnimation, QEasingCurve,
                            QAbstractNativeEventFilter)
from PySide6.QtGui import (QRadialGradient, QConicalGradient, QIcon, QPixmap, QPainter, QColor, QPolygonF, QPen, QPainterPath,
                           QDesktopServices, QLinearGradient, QFontMetrics, QRegion, QFont)
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput, QAudioFormat, QMediaDevices
try:
    from PySide6.QtMultimedia import QAudioBufferOutput   # Qt 6.8+, gives the visualizer real audio data
    HAS_ABO = True
except Exception:
    HAS_ABO = False
from PySide6.QtWidgets import (QStyledItemDelegate, QFrame, QScrollArea, QAbstractItemView, 
    QApplication, QSystemTrayIcon, QMenu, QWidget, QVBoxLayout, QHBoxLayout, QStackedWidget,
    QLabel, QPushButton, QSlider, QListWidget, QListWidgetItem, QLineEdit, QStyle,
    QFileDialog, QProgressBar, QMessageBox, QDialog, QColorDialog, QComboBox, QGridLayout,
    QGraphicsOpacityEffect, QLayout, QButtonGroup, QWidgetAction,
)

# ---- yt-dlp: uses a newer auto-downloaded copy (see UpdateWorker) when one exists, else the bundled/pip one ----
_UPD_DIR = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / ".local" / "share")) / "TrayTune" / "ytdlp"
try:
    _UPD_DIR.mkdir(parents=True, exist_ok=True)
except OSError:
    pass


def _vkey(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v)))


def _purge_ytdlp():
    for k in [k for k in sys.modules if k == "yt_dlp" or k.startswith("yt_dlp.")]:
        del sys.modules[k]


def _load_ytdlp():
    import yt_dlp as base                         # bundled (exe) or pip copy
    try:
        from yt_dlp.version import __version__ as bver
        zips = [f for f in _UPD_DIR.glob("yt-dlp-*.zip") if zipfile.is_zipfile(f)]
        zips.sort(key=lambda f: _vkey(f.stem[len("yt-dlp-"):]))
        best = zips[-1] if zips else None
        for f in _UPD_DIR.glob("yt-dlp-*"):       # drop older / partial downloads
            if f != best:
                try:
                    f.unlink()
                except OSError:
                    pass
        if best and _vkey(best.stem[len("yt-dlp-"):]) > _vkey(bver):
            saved = {k: v for k, v in sys.modules.items() if k == "yt_dlp" or k.startswith("yt_dlp.")}
            _purge_ytdlp()
            sys.path.insert(0, str(best))
            try:
                import yt_dlp as upd
                if str(best) in str(getattr(upd, "__file__", "")):
                    return upd
                raise ImportError("downloaded yt-dlp not active")
            except Exception:                     # anything wrong -> back to the bundled copy
                _purge_ytdlp()
                sys.modules.update(saved)
                try:
                    sys.path.remove(str(best))
                except ValueError:
                    pass
        elif best:
            try:
                best.unlink()                     # not newer than the copy we ship
            except OSError:
                pass
    except Exception:
        pass
    return base


yt_dlp = _load_ytdlp()
from yt_dlp.version import __version__ as YTDLP_VERSION  # noqa: E402
YTDLP_SOURCE = "updated" if str(_UPD_DIR) in str(getattr(yt_dlp, "__file__", "")) else "bundled"

try:
    from ytmusicapi import YTMusic       # optional: pip install ytmusicapi
    HAS_YTMAPI = True
except Exception:
    HAS_YTMAPI = False

try:  # Windows media overlay (SMTC) - optional, app works without it
    from datetime import timedelta
    from winrt.windows.foundation import Uri
    from winrt.windows.media import (MediaPlaybackStatus, MediaPlaybackType,
                                     SystemMediaTransportControlsButton as SmtcButton,
                                     SystemMediaTransportControlsTimelineProperties)
    from winrt.windows.media.playback import MediaPlayer as WinMediaPlayer
    from winrt.windows.storage.streams import (RandomAccessStreamReference, InMemoryRandomAccessStream,
                                               DataWriter)
    HAS_SMTC, SMTC_ERR = sys.platform == "win32", ""
except Exception as _ex:
    HAS_SMTC, SMTC_ERR = False, f"import failed: {_ex!r}"

# ------------------------------------------------------------- settings -----
PANEL_W, PANEL_H = 340, 285
MARGIN = 8
USE_YT_MUSIC = True            # search YouTube Music songs first (falls back to YouTube)
YTM_SEARCH = "https://music.youtube.com/search?q={q}&sp=EgWKAQIIAWoKEAkQBRAKEAMQBA%3D%3D"
MENU_AT_CORNER = False          # False -> Qt places the right-click menu natively

BG, PANEL, BUTTON, BORDER = "#1f1f1e", "#2b2a29", "#262625", "#3a3a38"
TEXT, MUTED = "#ececec", "#9a9a95"
ACCENT, ACCENT_HI, DARK = "#d97757", "#e58a6c", "#1a1a1a"
HOVER = "#333231"

# DARK = icon colour drawn on top of ACCENT, HOVER = menu highlight
# Every theme but Spotify and White shares Spotify's exact neutral surfaces (pure obsidian/graphite,
# same TEXT/MUTED) and only swaps in a soft pastel accent - Spotify itself keeps its punchier, fully
# saturated green so there's still one vivid option, and White is the only non-black surface.
THEMES = {
    "Orange": dict(BG="#000000", PANEL="#111111", BUTTON="#0a0a0a", BORDER="#262626", TEXT="#f2f2f2",
                   MUTED="#a8a8a8", ACCENT="#f4b183", ACCENT_HI="#f8c9a3", DARK="#1a1a1a", HOVER="#1a1a1a"),
    "Blue": dict(BG="#000000", PANEL="#111111", BUTTON="#0a0a0a", BORDER="#262626", TEXT="#f2f2f2",
                 MUTED="#a8a8a8", ACCENT="#8ecae6", ACCENT_HI="#b8e2f2", DARK="#1a1a1a", HOVER="#1a1a1a"),
    "Green": dict(BG="#000000", PANEL="#111111", BUTTON="#0a0a0a", BORDER="#262626", TEXT="#f2f2f2",
                  MUTED="#a8a8a8", ACCENT="#a8e6b8", ACCENT_HI="#c3f0ce", DARK="#1a1a1a", HOVER="#1a1a1a"),
    "Purple": dict(BG="#000000", PANEL="#111111", BUTTON="#0a0a0a", BORDER="#262626", TEXT="#f2f2f2",
                   MUTED="#a8a8a8", ACCENT="#cbb2e8", ACCENT_HI="#dcc6f5", DARK="#1a1a1a", HOVER="#1a1a1a"),
    "Pink": dict(BG="#000000", PANEL="#111111", BUTTON="#0a0a0a", BORDER="#262626", TEXT="#f2f2f2",
                 MUTED="#a8a8a8", ACCENT="#f4b6cf", ACCENT_HI="#f8c6dc", DARK="#1a1a1a", HOVER="#1a1a1a"),
    "Spotify": dict(BG="#000000", PANEL="#111111", BUTTON="#0a0a0a", BORDER="#262626", TEXT="#f2f2f2",
                  MUTED="#a8a8a8", ACCENT="#1ed760", ACCENT_HI="#4be382", DARK="#000000", HOVER="#1a1a1a"),
    "White": dict(BG="#f6f5f3", PANEL="#ffffff", BUTTON="#ecebe8", BORDER="#d4d2cd", TEXT="#1f1f1e",
                  MUTED="#6f6e69", ACCENT="#d97757", ACCENT_HI="#e58a6c", DARK="#ffffff", HOVER="#eceae6"),
}
# Spotify's near-black bg + vivid green accent is the TrayTune look, so it's the default theme -
# Terminal (and every design) now follows whichever theme is picked, same as any other design.
DEFAULT_THEME = "Spotify"


def theme_colors(name, custom=None):
    t = dict(THEMES.get(name) or THEMES[DEFAULT_THEME])
    t.update((custom or {}).get(name, {}))     # user-edited colours override the preset
    return t


def apply_theme(name, custom=None):
    """Swap the colour globals; call build_qss() / rebuild icons afterwards."""
    global _placeholder
    globals().update(theme_colors(name, custom))
    _placeholder = None


def mix(a, b, t):
    a, b = QColor(a), QColor(b)
    return QColor(int(a.red() + (b.red() - a.red()) * t), int(a.green() + (b.green() - a.green()) * t),
                  int(a.blue() + (b.blue() - a.blue()) * t)).name()


EDIT_KEYS = [("Background", "BG"), ("Panel", "PANEL"), ("Buttons", "BUTTON"), ("Border", "BORDER"),
             ("Text", "TEXT"), ("Muted text", "MUTED"), ("Accent", "ACCENT")]

# Designs = panel layouts. stage: big top area ("disc" spinning vinyl / "poster" cover)
DESIGNS = {
    "Classic":    dict(size=(340, 222), stage=None, list=False, viz=False),
    "Visualizer": dict(size=(340, 215), stage=None, list=False, viz=True),
    "Vinyl":      dict(size=(340, 238), stage=None, list=False, viz=False, vinyl=True),
    "Poster":     dict(size=(340, 328), stage="poster", stage_h=170, list=False, viz=False),
    "Terminal":   dict(size=(360, 235), stage=None, list=False, viz=False, tabs=True, term=True),
    # a hover tab at the top of the screen (DockBar); the size is for the panel it opens
    "Dock":       dict(size=(340, 222), stage=None, list=False, viz=False, dock=True),
}
DEFAULT_DESIGN = "Terminal"
VIZ_STYLES = ("Bars", "Mirror", "Wave")
BANDS = 32

# Global shortcuts (always Alt + key)
VK = {c: ord(c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"}
VK.update({f"F{i}": 0x6F + i for i in range(1, 13)})
VK.update({"Space": 0x20, "Left": 0x25, "Up": 0x26, "Right": 0x27, "Down": 0x28, "Home": 0x24, "End": 0x23,
           "PageUp": 0x21, "PageDown": 0x22, "Insert": 0x2D, "Delete": 0x2E, "=": 0xBB, "-": 0xBD,
           "[": 0xDB, "]": 0xDD, ";": 0xBA, ",": 0xBC, ".": 0xBE, "/": 0xBF})
ACTIONS = [("play", "Play / Pause"), ("next", "Next track"), ("prev", "Previous track"),
           ("vol_up", "Volume up"), ("vol_down", "Volume down"), ("mute", "Mute"),
           ("shuffle", "Toggle shuffle"), ("repeat", "Cycle repeat mode"),
           ("show", "Show / hide player"), ("search", "Search & Download"),
           ("tab1", "Open Playing tab"), ("tab2", "Open Queue tab"), ("tab3", "Open Search tab")]
DEFAULT_KEYS = {"play": "P", "next": "N", "prev": "B", "vol_up": "=", "vol_down": "-", "mute": "M",
                "shuffle": "S", "repeat": "R", "show": "O", "search": "/",
                "tab1": "1", "tab2": "2", "tab3": "3"}





def build_qss():
    return f"""
* {{ font-family: 'Segoe UI', sans-serif; font-size: 11px; color: {TEXT}; }}
QWidget#window {{ background: {BG}; border: 1px solid {BORDER}; border-radius: 7px; }}
QStackedWidget, QWidget#page {{ background: transparent; }}
QLabel {{ background: transparent; }}
QLabel#title {{ font-size: 14px; font-weight: 700; }}
QLabel#muted {{ color: {MUTED}; font-size: 10px; }}
QLabel#lyric {{ color: {ACCENT}; font-size: 11px; font-weight: 600; }}
QLabel#track {{ font-size: 12px; font-weight: 600; }}
QPushButton {{ background: {BUTTON}; border: 1px solid {BORDER}; padding: 0; border-radius: 10px; }}
QPushButton:hover {{ border: 1px solid {ACCENT}; }}
QPushButton:checked {{ border: 1px solid {ACCENT}; }}
QPushButton#play {{ background: {ACCENT}; border: none; border-radius: 20px; }}
QPushButton#play:hover {{ background: {ACCENT_HI}; }}
QPushButton#accent {{ background: {ACCENT}; border: none; }}
QPushButton#accent:hover {{ background: {ACCENT_HI}; }}
QPushButton#flat {{ background: transparent; border: none; }}
QPushButton#flat:hover {{ background: {BUTTON}; }}
QWidget#navbar {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 12px; }}
QPushButton#navtab {{ background: transparent; border: none; border-radius: 8px; padding: 4px 0; }}
QPushButton#navtab:checked {{ background: {BUTTON}; color: {ACCENT_HI}; }}
QLabel#brand {{ color: {ACCENT_HI}; font-weight: 700; font-size: 10px; letter-spacing: 1px; }}
QLabel#eyebrow {{ color: {ACCENT}; font-weight: 700; font-size: 10px; letter-spacing: 1px; }}

/* "Terminal" is a pixel-reference build of the TrayTune TUI design system: square corners and a
   monospace face are its fixed identity, but - like every other design - its COLOURS come from
   whichever colour theme is selected (the same {{ACCENT}}-style variables used above). Spotify
   is the default theme, which is where TrayTune's green-on-black look comes from. */
QWidget#window[term="true"], QWidget#window[term="true"] * {{
    font-family: Consolas, 'Red Hat Mono', monospace;
}}
QWidget#window[term="true"] {{ background: {BG}; border: 1px solid {BORDER}; border-radius: 0; }}
QWidget#window[term="true"] QWidget#navbar {{
    background: {BG}; border: none; border-bottom: 1px solid {BORDER}; border-radius: 0;
}}
QWidget#window[term="true"] QLabel#brand {{ color: {ACCENT_HI}; }}
QWidget#window[term="true"] QLabel#badge {{ background: {ACCENT}; color: {DARK}; font-weight: 700; }}
QWidget#window[term="true"] QPushButton#navtab {{ border-radius: 0; border: 1px solid transparent; color: {MUTED}; }}
QWidget#window[term="true"] QPushButton#navtab:hover {{ color: {TEXT}; }}
QWidget#window[term="true"] QPushButton#navtab:checked {{
    background: {BUTTON}; border: 1px solid {ACCENT}; color: {ACCENT};
}}
QWidget#window[term="true"] QPushButton {{
    background: {BUTTON}; border: 1px solid {BORDER}; color: {TEXT}; border-radius: 0;
}}
QWidget#window[term="true"] QPushButton:hover {{ border: 1px solid {ACCENT}; }}
QWidget#window[term="true"] QPushButton:checked {{ border: 1px solid {ACCENT}; }}
QWidget#window[term="true"] QPushButton#play {{ background: {ACCENT}; border: none; border-radius: 0; }}
QWidget#window[term="true"] QPushButton#play:hover {{ background: {ACCENT_HI}; }}
QWidget#window[term="true"] QWidget#window[term="true"] QWidget#window[term="true"] QPushButton#accent {{ background: {ACCENT}; border: none; }}
QWidget#window[term="true"] QLabel#eyebrow {{ color: {ACCENT}; font-size: 13px; }}
QWidget#window[term="true"] QLabel#muted {{ color: {MUTED}; }}
QWidget#window[term="true"] QLabel#title {{ color: {TEXT}; }}
QWidget#window[term="true"] QLabel#track {{ color: {TEXT}; font-size: 18px; font-weight: 700; }}
QWidget#window[term="true"] QLabel#slash {{ color: {ACCENT}; font-weight: 700; }}
QWidget#window[term="true"] QLabel#lyric {{
    background: {BUTTON}; border-left: 2px solid {ACCENT}; padding: 2px 0;
    font-weight: 500; color: {ACCENT_HI};
}}
QWidget#window[term="true"] QLineEdit {{
    background: {BG}; border: 1px solid {ACCENT_HI}; border-radius: 0; color: {TEXT};
}}
QWidget#window[term="true"] QLineEdit:focus {{ border: 1px solid {ACCENT}; }}
QWidget#window[term="true"] QListWidget {{ background: {BG}; color: {TEXT}; }}
QWidget#window[term="true"] QListWidget::item {{
    background: transparent; border: 1px solid transparent; border-radius: 0; color: {TEXT};
}}
QWidget#window[term="true"] QListWidget::item:hover {{ background: {BUTTON}; border: 1px solid transparent; }}
QWidget#window[term="true"] QListWidget::item:selected {{
    background: {BUTTON}; border: 1px solid transparent; border-left: 2px solid {ACCENT}; color: {TEXT};
}}
QWidget#window[term="true"] QProgressBar {{ background: {PANEL}; border-radius: 0; }}
QWidget#window[term="true"] QProgressBar::chunk {{ background: {ACCENT}; border-radius: 0; }}
QWidget#window[term="true"] QSlider::groove:horizontal {{ background: {BORDER}; border-radius: 0; }}
QWidget#window[term="true"] QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 0; }}
QWidget#window[term="true"] QSlider::handle:horizontal {{
    background: {ACCENT}; border-radius: 0; width: 8px; height: 8px; margin: -3.5px 0;
}}
QWidget#window[term="true"] QWidget#keyhint {{
    background: {BG}; border: none; border-top: 1px solid {BORDER}; border-radius: 0;
}}
QWidget#window[term="true"] QLabel#keyleft {{ color: {MUTED}; }}
QWidget#window[term="true"] QLabel#keyright {{ color: {ACCENT_HI}; }}
QLineEdit {{ background: {PANEL}; border: 1px solid {BORDER}; padding: 6px; border-radius: 10px; }}
QLineEdit:focus {{ border: 1px solid {ACCENT}; }}
QListWidget {{ background: {BG}; border: none; outline: none; }}
QListWidget::item {{
    background: {PANEL}; padding: 3px; margin: 1px 0; border: 1px solid transparent; border-radius: 8px;
}}
QListWidget::item:hover {{ border: 1px solid {BORDER}; }}
QListWidget::item:selected {{ background: {PANEL}; border: 1px solid {ACCENT}; color: {TEXT}; }}
QScrollBar:vertical {{ background: transparent; width: 6px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 3px; min-height: 20px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QSlider::groove:horizontal {{ height: 4px; background: {BORDER}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {ACCENT}; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; }}
QProgressBar {{ background: {PANEL}; border: none; max-height: 4px; border-radius: 2px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 2px; }}
QMenu {{ background: #000000; border: 1px solid #333333; padding: 2px; color: #f2f2f2; }}
QMenu::item {{ padding: 3px 12px 3px 6px; border: 1px solid transparent; border-radius: 6px; color: #f2f2f2; }}
QMenu::item:selected {{ background: #262626; border: 1px solid #53e076; }}
QMenu::item:disabled {{ color: #7a7a7a; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 4px 6px; }}
QDialog {{ background: {BG}; }}
QComboBox {{ background: {PANEL}; border: 1px solid {BORDER}; padding: 3px 6px; border-radius: 8px; }}
QComboBox QAbstractItemView {{
    background: {PANEL}; border: 1px solid {BORDER}; selection-background-color: {HOVER};
}}
QToolTip {{ background: {PANEL}; color: {TEXT}; border: 1px solid {BORDER}; padding: 3px; }}
"""

# ----------------------------------------------------------------- paths ----
APP_VERSION = "1.1.0"
LIB_DIR = Path.home() / "Music" / "TrayTune"
STATE_FILE = Path.home() / ".traytune.json"
AUDIO_EXT = {".mp3", ".m4a", ".webm", ".opus", ".ogg", ".wav", ".flac", ".aac"}
LIB_DIR.mkdir(parents=True, exist_ok=True)





def find_ffmpeg():
    base = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
    for name in ("ffmpeg.exe", "ffmpeg"):
        if (base / name).exists():
            return str(base)
    w = shutil.which("ffmpeg")
    return str(Path(w).parent) if w else None


FFMPEG_DIR = find_ffmpeg()
HAS_FFMPEG = FFMPEG_DIR is not None

_tray_ref = None


def screen_geo():
    geo = _tray_ref.geometry() if _tray_ref else None
    scr = QApplication.screenAt(geo.center()) if geo is not None and not geo.isEmpty() else None
    return (scr or QApplication.primaryScreen()).availableGeometry()


WINDOW_POSITIONS = ["Bottom right", "Bottom left", "Top right", "Top left"]
DEFAULT_WINDOW_POSITION = "Bottom right"
_window_position = DEFAULT_WINDOW_POSITION   # set from Engine on load; read here to stay a plain function


def corner_pos(w, h):
    g = screen_geo()
    x = g.left() if "left" in _window_position else g.right() - w + 1
    y = g.top() if "Top" in _window_position else g.bottom() - h + 1
    dx = MARGIN if "left" in _window_position else -MARGIN
    dy = MARGIN if "Top" in _window_position else -MARGIN
    return QPoint(x + dx, y + dy)


def elide(s, n=32):
    return s if len(s) <= n else s[: n - 1] + "…"


def fmt_time(ms):
    s = max(0, int(ms // 1000))
    return f"{s // 60}:{s % 60:02d}"


# ----------------------------------------------------------------- icons ----
def P(*pts):
    return QPolygonF([QPointF(x, y) for x, y in pts])


def icon(name, color=None):
    color = color or TEXT
    size = 64
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    c = QColor(color)
    stroke = QPen(c, 6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    if name in ("play", "pause", "next", "prev"):
        p.setPen(Qt.NoPen); p.setBrush(c)
        if name == "play":
            p.drawPolygon(P((20, 12), (20, 52), (54, 32)))
        elif name == "pause":
            p.drawRoundedRect(QRectF(15, 12, 12, 40), 3, 3)
            p.drawRoundedRect(QRectF(37, 12, 12, 40), 3, 3)
        elif name == "next":
            p.drawPolygon(P((12, 14), (12, 50), (42, 32)))
            p.drawRoundedRect(QRectF(44, 14, 7, 36), 2, 2)
        else:
            p.drawPolygon(P((52, 14), (52, 50), (22, 32)))
            p.drawRoundedRect(QRectF(13, 14, 7, 36), 2, 2)
    else:
        p.setPen(stroke); p.setBrush(Qt.NoBrush)
        if name == "shuffle":
            p.drawPolyline(P((8, 18), (24, 18), (40, 46), (48, 46)))
            p.drawPolyline(P((8, 46), (24, 46), (40, 18), (48, 18)))
            p.setPen(Qt.NoPen); p.setBrush(c)
            p.drawPolygon(P((46, 36), (46, 56), (60, 46)))
            p.drawPolygon(P((46, 8), (46, 28), (60, 18)))
        elif name == "repeat":
            p.drawPolyline(P((10, 30), (10, 22), (42, 22)))
            p.drawPolyline(P((54, 34), (54, 42), (22, 42)))
            p.setPen(Qt.NoPen); p.setBrush(c)
            p.drawPolygon(P((40, 12), (40, 32), (54, 22)))
            p.drawPolygon(P((24, 32), (24, 52), (10, 42)))
        elif name == "repeat1":             # same arrows, spread apart to leave room for the "1"
            p.drawPolyline(P((10, 28), (10, 17), (42, 17)))
            p.drawPolyline(P((54, 36), (54, 47), (22, 47)))
            p.setPen(Qt.NoPen); p.setBrush(c)
            p.drawPolygon(P((40, 7), (40, 27), (54, 17)))
            p.drawPolygon(P((24, 37), (24, 57), (10, 47)))
            p.setPen(QPen(c, 4.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)); p.setBrush(Qt.NoBrush)
            p.drawPolyline(P((27, 30), (33, 25), (33, 39)))
        elif name == "search":
            p.drawEllipse(QRectF(10, 10, 30, 30))
            p.drawLine(QPointF(36, 36), QPointF(54, 54))
        elif name == "plus":
            p.drawLine(QPointF(32, 12), QPointF(32, 52))
            p.drawLine(QPointF(12, 32), QPointF(52, 32))
        elif name == "close":
            p.drawLine(QPointF(14, 14), QPointF(50, 50))
            p.drawLine(QPointF(50, 14), QPointF(14, 50))
        elif name == "back":
            p.drawPolyline(P((38, 12), (18, 32), (38, 52)))
            p.drawLine(QPointF(20, 32), QPointF(54, 32))
        elif name == "trash":
            p.drawLine(QPointF(10, 18), QPointF(54, 18))
            p.drawLine(QPointF(24, 10), QPointF(40, 10))
            p.drawPolyline(P((16, 18), (19, 54), (45, 54), (48, 18)))
            p.drawLine(QPointF(28, 26), QPointF(28, 46))
            p.drawLine(QPointF(36, 26), QPointF(36, 46))
        elif name == "download":
            p.drawLine(QPointF(32, 10), QPointF(32, 40))
            p.drawPolyline(P((18, 28), (32, 42), (46, 28)))
            p.drawPolyline(P((10, 46), (10, 54), (54, 54), (54, 46)))
        elif name == "folder":
            p.drawPolygon(P((8, 14), (26, 14), (32, 22), (56, 22), (56, 52), (8, 52)))
        elif name == "list":
            for y in (16, 32, 48):
                p.drawLine(QPointF(10, y), QPointF(54, y))
        elif name == "palette":
            p.drawEllipse(QRectF(8, 8, 48, 48))
            p.setPen(Qt.NoPen); p.setBrush(c)
            for x, y in ((22, 24), (38, 22), (44, 36), (26, 40)):
                p.drawEllipse(QRectF(x - 5, y - 5, 10, 10))
        elif name == "volume":
            p.setPen(Qt.NoPen); p.setBrush(c)
            p.drawPolygon(P((8, 24), (18, 24), (32, 12), (32, 52), (18, 40), (8, 40)))
            p.setPen(stroke); p.setBrush(Qt.NoBrush)
            p.drawArc(QRectF(26, 20, 22, 24), -50 * 16, 100 * 16)
            p.drawArc(QRectF(24, 10, 34, 44), -50 * 16, 100 * 16)
        elif name == "chart":                # Listening metrics
            p.setPen(Qt.NoPen); p.setBrush(c)
            p.drawRoundedRect(QRectF(12, 34, 10, 20), 2, 2)
            p.drawRoundedRect(QRectF(27, 20, 10, 34), 2, 2)
            p.drawRoundedRect(QRectF(42, 10, 10, 44), 2, 2)
        elif name == "pin":                  # Window position
            p.setPen(Qt.NoPen); p.setBrush(c)
            p.drawEllipse(QRectF(16, 8, 32, 32))
            p.drawPolygon(P((24, 34), (40, 34), (32, 58)))
            p.setBrush(QColor(DARK))
            p.drawEllipse(QRectF(25, 17, 14, 14))
    p.end()
    return QIcon(pm)


def make_tray_icon():
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(ACCENT)); p.setPen(Qt.NoPen)
    p.drawEllipse(2, 2, 60, 60)
    p.setBrush(QColor(DARK))
    p.drawPolygon(P((25, 17), (25, 47), (49, 32)))
    p.end()
    return QIcon(pm)


def swatch(t, size=16):
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(t["BORDER"]), 1)); p.setBrush(QColor(t["BG"]))
    p.drawEllipse(QRectF(0.5, 0.5, size - 1, size - 1))
    p.setPen(Qt.NoPen); p.setBrush(QColor(t["ACCENT"]))
    p.drawEllipse(QRectF(4, 4, size - 8, size - 8))
    p.end()
    return QIcon(pm)


def ibtn(name, tip, size=30, isz=16, obj=None, color=None):
    color = color or TEXT
    key = next((k for k in ("TEXT", "MUTED", "ACCENT", "DARK") if globals()[k] == color), "TEXT")
    b = QPushButton()
    b._ico = (name, key)   # remembered so themes can recolour it
    b.setIcon(icon(name, color)); b.setIconSize(QSize(isz, isz))
    b.setFixedSize(size, size); b.setToolTip(tip); b.setCursor(Qt.PointingHandCursor)
    if obj:
        b.setObjectName(obj)
    return b


class MarqueeLabel(QLabel):
    """A QLabel that scrolls its text left when it's too wide to fit, instead of eliding it -
    used for the lyric line so a long line is fully readable rather than cut off with '…'."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._full, self._off = "", 0
        self._timer = QTimer(self)
        self._timer.setInterval(35)
        self._timer.timeout.connect(self._tick)

    def setFullText(self, text):
        self._full, self._off = text or "", 0
        self._timer.stop()
        fm = self.fontMetrics()
        pad = max(0, self.indent())
        if text and fm.horizontalAdvance(text) > self.width() - pad:
            super().setText("")
            self._timer.start()
        else:
            super().setText(text)
        self.update()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.setFullText(self._full)

    def _tick(self):
        fm = self.fontMetrics()
        self._off += 1
        if self._off > fm.horizontalAdvance(self._full + "     "):
            self._off = 0
        self.update()

    def paintEvent(self, ev):
        if not self._timer.isActive():
            super().paintEvent(ev)
            return
        p = QPainter(self)
        p.setPen(self.palette().color(self.foregroundRole()))
        p.setFont(self.font())
        fm = self.fontMetrics()
        gap = "     "
        text = self._full + gap
        step = fm.horizontalAdvance(text)
        pad = max(0, self.indent())
        y = (self.height() + fm.ascent() - fm.descent()) // 2
        x = pad - self._off
        p.drawText(x, y, text)
        p.drawText(x + step, y, text)
        p.end()


class ClickableLabel(QLabel):
    clicked = Signal()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(e)


class ClickSlider(QSlider):
    """Slider that jumps to the click position and drags smoothly."""

    def _val(self, e):
        return QStyle.sliderValueFromPosition(self.minimum(), self.maximum(),
                                              int(e.position().x()), max(1, self.width()))

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.setSliderDown(True)
            v = self._val(e)
            self.setValue(v); self.sliderMoved.emit(v)
            e.accept()
        else:
            super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self.isSliderDown():
            v = self._val(e)
            self.setValue(v); self.sliderMoved.emit(v)
            e.accept()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.isSliderDown():
            self.setSliderDown(False)
            e.accept()
        else:
            super().mouseReleaseEvent(e)


# ---------------------------------------------------------------- covers ----
_cover_cache = {}
_placeholder = None


def square(pm, size):
    pm = pm.scaled(size, size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    return pm.copy((pm.width() - size) // 2, (pm.height() - size) // 2, size, size)


def rounded(pm, r=8):
    out = QPixmap(pm.size())
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(out.rect()), r, r)
    p.setClipPath(path)
    p.drawPixmap(0, 0, pm)
    p.end()
    return out


def placeholder():
    global _placeholder
    if _placeholder is None:
        s = 96 / 64
        pm = QPixmap(96, 96)
        pm.fill(QColor(PANEL))
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(ACCENT)); p.setPen(Qt.NoPen)
        p.drawEllipse(QRectF(16 * s, 38 * s, 17 * s, 13 * s))
        p.drawRect(QRectF(30 * s, 14 * s, 4 * s, 32 * s))
        p.drawPolygon(P(*[(x * s, y * s) for x, y in ((34, 14), (48, 20), (48, 28), (34, 22))]))
        p.end()
        _placeholder = rounded(pm, 8)
    return _placeholder


def _embedded(path):
    try:
        from mutagen import File as MFile
        mf = MFile(str(path))
        if mf is None:
            return None
        tags = mf.tags
        if tags is not None:
            for k in list(tags.keys()):
                if str(k).startswith("APIC"):
                    return tags[k].data
            if "covr" in tags:
                return bytes(tags["covr"][0])
        pics = getattr(mf, "pictures", None)
        if pics:
            return pics[0].data
    except Exception:
        pass
    return None


def raw_cover(path):
    """Full-size cover pixmap (sidecar image or embedded art) or None."""
    path = Path(path)
    for ext in (".jpg", ".jpeg", ".png", ".webp"):
        f = path.with_suffix(ext)
        if f.exists():
            t = QPixmap(str(f))
            if not t.isNull():
                return t
    data = _embedded(path)
    if data:
        t = QPixmap()
        if t.loadFromData(data):
            return t
    return None


def pixelate(pm, size, blocks=10):
    """Same pixmap, downsampled to a chunky blocks x blocks mosaic then scaled back up with no
    smoothing - the Terminal design's low-res 'pixelated' cover art, per the TrayTune design system."""
    small = pm.scaled(blocks, blocks, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    return small.scaled(size, size, Qt.IgnoreAspectRatio, Qt.FastTransformation)


def vinyl_pixmap(pm, size, angle=0.0, levels=None):
    """A small spinning-record treatment for the regular cover slot (Vinyl design): grooves, the
    art shrunk into a round centre label, a spindle hole - all clipped to a circle, rotated by
    angle degrees so it can actually spin in place like a real record. If levels are given, a
    ring of tiny audio-reactive bars sits just inside the rim - still entirely inside this same
    size x size pixmap, so however "tiny" doesn't push into anything next to it."""
    out = QPixmap(size, size); out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    cx = cy = size / 2
    r_outer = size / 2 - 1
    r = r_outer * 0.8 if levels else r_outer   # shrink the record itself to leave a bar ring
    p.save()
    p.translate(cx, cy)
    if levels:
        p.setPen(Qt.NoPen); p.setBrush(QColor(ACCENT))
        n = len(levels)
        for i, lv in enumerate(levels):
            a = 360.0 * i / n
            bar_len = (r_outer - r) * max(0.15, min(1.0, lv))
            p.save()
            p.rotate(a)
            p.drawRect(QRectF(-0.9, r, 1.8, bar_len))
            p.restore()
    p.rotate(angle)
    path = QPainterPath(); path.addEllipse(QPointF(0, 0), r, r)
    p.setClipPath(path)
    p.fillRect(QRectF(-r, -r, 2 * r, 2 * r), QColor(BUTTON))
    p.setBrush(Qt.NoBrush); p.setPen(QPen(QColor(0, 0, 0, 60), 1))
    for f in (0.55, 0.72, 0.88):
        p.drawEllipse(QPointF(0, 0), r * f, r * f)
    lr = r * 0.44
    label = QPainterPath(); label.addEllipse(QPointF(0, 0), lr, lr)
    p.setClipPath(label)
    p.drawPixmap(QRectF(-lr, -lr, 2 * lr, 2 * lr), pm, QRectF(pm.rect()))
    p.setClipPath(path)
    p.setBrush(QColor(BG)); p.setPen(QPen(QColor(BORDER), 1))
    p.drawEllipse(QPointF(0, 0), r * 0.09, r * 0.09)
    p.setClipping(False)
    p.restore()
    p.setPen(QPen(QColor(BORDER), 1)); p.setBrush(Qt.NoBrush)
    p.drawEllipse(QRectF(0.5, 0.5, size - 1, size - 1))
    p.end()
    return out


def get_cover(path):
    path = Path(path)
    if path in _cover_cache:
        return _cover_cache[path]
    pm = raw_cover(path)
    out = rounded(square(pm, 96), 8) if pm else placeholder()
    _cover_cache[path] = out
    return out


# ---------------------------------------------------------------- workers ---
def _walk(o, key):
    """Yield every value stored under `key` anywhere in a nested JSON structure."""
    if isinstance(o, dict):
        for k, v in o.items():
            if k == key:
                yield v
            else:
                yield from _walk(v, key)
    elif isinstance(o, list):
        for v in o:
            yield from _walk(v, key)


def ytm_search(query):
    """Fast YouTube Music 'Songs' search straight from the InnerTube API (~1 s, no yt-dlp needed)."""
    body = {"context": {"client": {"clientName": "WEB_REMIX", "clientVersion": "1.20250101.01.00",
                                   "hl": "en", "gl": "US"}},
            "query": query, "params": "EgWKAQIIAWoKEAkQBRAKEAMQBA=="}
    req = urllib.request.Request(
        "https://music.youtube.com/youtubei/v1/search?prettyPrint=false",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0",
                 "Origin": "https://music.youtube.com", "Referer": "https://music.youtube.com/"})
    data = json.loads(urllib.request.urlopen(req, timeout=8).read().decode("utf-8"))
    out = []
    for it in _walk(data, "musicResponsiveListItemRenderer"):
        try:
            vid = next(_walk(it, "videoId"), None)
            if not vid or len(vid) != 11:
                continue
            cols = it["flexColumns"]
            title = "".join(r["text"] for r in
                            cols[0]["musicResponsiveListItemFlexColumnRenderer"]["text"]["runs"])
            runs = [r["text"] for r in cols[1]["musicResponsiveListItemFlexColumnRenderer"]["text"]["runs"]]
            parts = [r for r in runs if r.strip() not in ("•", "")]
            dur = 0
            if parts and re.fullmatch(r"(\d+:)?\d{1,2}:\d{2}", parts[-1].strip()):
                for p_ in parts.pop().strip().split(":"):
                    dur = dur * 60 + int(p_)
            thumbs = next(_walk(it.get("thumbnail", {}), "thumbnails"), [])
            out.append({
                "title": title or "Untitled",
                "channel": " · ".join(parts[:2]),
                "duration": dur,
                "url": f"https://music.youtube.com/watch?v={vid}",
                "thumb": (re.sub(r"=w\d+-h\d+.*$", "=w120-h120", thumbs[-1]["url"]) if thumbs
                          else f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg"),
            })
        except Exception:
            continue
        if len(out) >= 12:
            break
    return out


_ytm, _ytm_lock = None, threading.Lock()


def get_ytm():
    global _ytm
    with _ytm_lock:
        if _ytm is None:
            _ytm = YTMusic()
        return _ytm


def ytm_any(query):
    """ytmusicapi when installed (more robust to YouTube changes), else the direct API call."""
    if HAS_YTMAPI:
        try:
            out = []
            for r in get_ytm().search(query, filter="songs", limit=12):
                vid = r.get("videoId")
                if not vid:
                    continue
                parts = [a["name"] for a in (r.get("artists") or []) if a.get("name")]
                alb = (r.get("album") or {}).get("name")
                th = r.get("thumbnails") or []
                out.append({
                    "title": r.get("title") or "Untitled",
                    "channel": " · ".join(parts + ([alb] if alb else [])),
                    "duration": r.get("duration_seconds") or 0,
                    "url": f"https://music.youtube.com/watch?v={vid}",
                    "thumb": (re.sub(r"=w\d+-h\d+.*$", "=w120-h120", th[-1]["url"]) if th
                              else f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg"),
                })
            if out:
                return out
        except Exception as ex:
            print("[search] ytmusicapi failed:", repr(ex), file=sys.stderr)
    return ytm_search(query)


class SearchWorker(QThread):
    done = Signal(list)
    thumb = Signal(int, bytes)
    failed = Signal(str)

    def __init__(self, query):
        super().__init__()
        self.query = query

    @staticmethod
    def _parse(info, music):
        out = []
        for e in (info or {}).get("entries", []) or []:
            if not e:
                continue
            vid = e.get("id")
            if music and not (vid and len(vid) == 11):
                continue                             # skip albums / playlists / artists
            ch = e.get("channel") or e.get("uploader") or ""
            if not ch and e.get("artists"):
                ch = ", ".join(e["artists"])
            out.append({
                "title": e.get("title") or "Untitled",
                "channel": ch[:-8] if ch.endswith(" - Topic") else ch,
                "duration": e.get("duration") or 0,
                "url": (f"https://music.youtube.com/watch?v={vid}" if music else
                        e.get("url") or f"https://www.youtube.com/watch?v={vid}"),
                "thumb": f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg" if vid else None,
            })
            if len(out) >= 12:
                break
        return out

    def _generic(self):
        opts = {"quiet": True, "extract_flat": True, "skip_download": True, "socket_timeout": 8}
        with yt_dlp.YoutubeDL(opts) as ydl:
            return self._parse(ydl.extract_info(f"ytsearch12:{self.query}", download=False), False)

    def _search(self):
        """YT Music first; if it is slow (>2.5 s) or fails, race it against plain YouTube search."""
        ex = ThreadPoolExecutor(max_workers=2)
        try:
            fm = ex.submit(ytm_any, self.query) if USE_YT_MUSIC else None
            if fm is not None:
                try:
                    r = fm.result(timeout=2.5)
                    if r:
                        return r, "ytm"
                except Exception:
                    pass
            ff = ex.submit(self._generic)
            for f in as_completed([x for x in (fm, ff) if x is not None]):
                try:
                    r = f.result()
                except Exception:
                    continue
                if r:
                    return r, "ytm" if f is fm else "yt"
            return [], "none"
        finally:
            ex.shutdown(wait=False)

    def _one(self, i, r):
        if self.isInterruptionRequested() or not r["thumb"]:
            return
        try:
            req = urllib.request.Request(r["thumb"], headers={"User-Agent": "Mozilla/5.0"})
            self.thumb.emit(i, urllib.request.urlopen(req, timeout=6).read())
        except Exception:
            pass

    def run(self):
        try:
            t0 = time.monotonic()
            out, src = self._search()
            print(f"[search] {len(out)} results via {src} in {time.monotonic() - t0:.1f}s", file=sys.stderr)
            self.done.emit(out)
        except Exception as ex:
            self.failed.emit(str(ex))
            return
        with ThreadPoolExecutor(max_workers=6) as tp:      # thumbnails in parallel
            list(tp.map(lambda ir: self._one(*ir), enumerate(out)))


class DownloadWorker(QThread):
    progress = Signal(int)
    done = Signal(list)
    failed = Signal(str)

    def __init__(self, url):
        super().__init__()
        self.url = url

    def _hook(self, d):
        if self.isInterruptionRequested():
            raise RuntimeError("cancelled")
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            if total:
                self.progress.emit(int(d["downloaded_bytes"] * 100 / total))

    def run(self):
        try:
            opts = {
                "format": "bestaudio/best",
                "outtmpl": str(LIB_DIR / ("%(artist,creator,uploader)s - %(title)s.%(ext)s"
                                          if "music.youtube.com" in self.url else "%(title)s.%(ext)s")),
                "noplaylist": True,
                "updatetime": False,                     # date the file today, not the video's upload day
                "quiet": True,
                "writethumbnail": True,
                "progress_hooks": [self._hook],
            }
            if HAS_FFMPEG:
                opts["ffmpeg_location"] = FFMPEG_DIR
                opts["postprocessors"] = [
                    {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"},
                    {"key": "FFmpegThumbnailsConvertor", "format": "jpg", "when": "before_dl"},
                    {"key": "EmbedThumbnail", "already_have_thumbnail": True},
                ]
            paths = []
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(self.url, download=True)
                entries = [e for e in (info.get("entries") or []) if e] if info.get("_type") == "playlist" else [info]
                for i in entries:
                    rd = i.get("requested_downloads")
                    path = rd[0].get("filepath") if rd else None
                    if not path:
                        path = ydl.prepare_filename(i)
                        if HAS_FFMPEG:
                            path = str(Path(path).with_suffix(".mp3"))
                    if path and Path(path).exists():
                        paths.append(path)
            if not paths:
                raise RuntimeError("No file was produced")
            self.done.emit(paths)
        except Exception as ex:
            self.failed.emit(str(ex))


def hot_swap_ytdlp(zp):
    """Switch the running app to a newer downloaded yt-dlp without a restart. True on success."""
    global yt_dlp, YTDLP_VERSION, YTDLP_SOURCE
    saved = {k: v for k, v in sys.modules.items() if k == "yt_dlp" or k.startswith("yt_dlp.")}
    old_path = list(sys.path)
    _purge_ytdlp()
    sys.path.insert(0, str(zp))
    try:
        import yt_dlp as mod
        if str(zp) not in str(getattr(mod, "__file__", "")):
            raise ImportError("downloaded yt-dlp not active")
        from yt_dlp.version import __version__ as ver
        mod.YoutubeDL                                     # sanity check
    except Exception:
        _purge_ytdlp()
        sys.modules.update(saved)
        sys.path[:] = old_path
        return False
    yt_dlp, YTDLP_VERSION, YTDLP_SOURCE = mod, ver, "updated"
    return True


class UpdateWorker(QThread):
    """Checks GitHub for a newer yt-dlp and downloads it (SHA-256 verified) into _UPD_DIR."""
    result = Signal(str, str)      # status: updated | pending | current | failed , tag-or-message

    def __init__(self, manual=False):
        super().__init__()
        self.manual = manual

    def run(self):
        try:
            # the web redirect avoids the API's 60 requests/hour/IP anonymous limit
            req = urllib.request.Request("https://github.com/yt-dlp/yt-dlp/releases/latest",
                                         headers={"User-Agent": "TrayTune"})
            m = re.search(r"/releases/tag/([^/?#]+)", urllib.request.urlopen(req, timeout=15).geturl())
            if not m:
                raise RuntimeError("could not determine the latest yt-dlp release")
            tag = m.group(1)
            if _vkey(tag) <= _vkey(YTDLP_VERSION):
                self.result.emit("current", tag)
                return
            dest = _UPD_DIR / f"yt-dlp-{tag}.zip"
            if dest.exists():
                self.result.emit("pending", tag)
                return
            base = f"https://github.com/yt-dlp/yt-dlp/releases/download/{tag}/"
            hdr = {"User-Agent": "TrayTune"}
            sums = urllib.request.urlopen(urllib.request.Request(base + "SHA2-256SUMS", headers=hdr),
                                          timeout=20).read().decode("utf-8", "replace")
            expected = None
            for line in sums.splitlines():
                parts = line.split()
                if len(parts) == 2 and parts[1].lstrip("*") == "yt-dlp":
                    expected = parts[0].lower()
            if not expected:
                raise RuntimeError("checksum for yt-dlp not found")
            data = urllib.request.urlopen(urllib.request.Request(base + "yt-dlp", headers=hdr), timeout=90).read()
            if hashlib.sha256(data).hexdigest() != expected:
                raise RuntimeError("checksum mismatch - update discarded")
            _UPD_DIR.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_name(dest.name + ".part")
            tmp.write_bytes(data)
            if not zipfile.is_zipfile(tmp):
                tmp.unlink()
                raise RuntimeError("downloaded file is not a valid archive")
            tmp.replace(dest)
            self.result.emit("updated", tag)
        except Exception as ex:
            self.result.emit("failed", str(ex))


# ----------------------------------------------------------------- lyrics ----
LYR_DIR = Path.home() / ".traytune_lyrics"
LYR_DIR.mkdir(parents=True, exist_ok=True)
_TS = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")


def clean_title(s):
    s = re.sub(r"[\(\[\{].*?[\)\]\}]", " ", s)
    s = re.sub(r"(?i)\b(official|lyrics?|lyric video|music video|video|audio|hd|hq|4k|visuali[sz]er|mv)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip(" -_")


def parse_lrc(text):
    out = []
    for ln in text.splitlines():
        stamps = _TS.findall(ln)
        if stamps:
            txt = _TS.sub("", ln).strip()
            out += [(int((int(m) * 60 + float(sec)) * 1000), txt) for m, sec in stamps]
    out.sort(key=lambda x: x[0])
    return out


def fetch_lyrics(stem, dur):
    """Synced lyrics from lrclib.net (free, no key). Returns [(ms, text), ...] or []."""
    tries = []
    if " - " in stem:
        a, t = stem.split(" - ", 1)
        tries.append({"artist_name": clean_title(a), "track_name": clean_title(t)})
    tries.append({"q": clean_title(stem)})
    for params in tries:
        if not any(params.values()):
            continue
        req = urllib.request.Request("https://lrclib.net/api/search?" + urllib.parse.urlencode(params),
                                     headers={"User-Agent": "TrayTune/3"})
        res = json.loads(urllib.request.urlopen(req, timeout=8).read().decode("utf-8"))
        cands = [r for r in res if r.get("syncedLyrics")]
        if dur:
            cands.sort(key=lambda r: abs((r.get("duration") or 0) - dur))
            cands = [r for r in cands if abs((r.get("duration") or 0) - dur) <= 20]
        if cands:
            return parse_lrc(cands[0]["syncedLyrics"])
    return []


class LyricsWorker(QThread):
    done = Signal(str, list)

    def __init__(self, key, stem, dur):
        super().__init__()
        self.key, self.stem, self.dur = key, stem, dur

    def run(self):
        try:
            lines = fetch_lyrics(self.stem, self.dur)
        except Exception:
            lines = []
        self.done.emit(self.key, lines)


# ------------------------------------------------------------- visualizer ----
_FFT_N = 512
_WINDOW = [0.5 - 0.5 * math.cos(2 * math.pi * i / (_FFT_N - 1)) for i in range(_FFT_N)]
_ORDER = [int(format(i, "09b")[::-1], 2) for i in range(_FFT_N)]
_TWIDDLE = [complex(math.cos(-2 * math.pi * k / _FFT_N), math.sin(-2 * math.pi * k / _FFT_N)) for k in range(_FFT_N // 2)]


def _fft(samples):
    """512-point radix-2 FFT of real samples; under a millisecond, which is plenty for equalizer bars."""
    x = [samples[i] * _WINDOW[i] for i in _ORDER]
    size = 2
    while size <= _FFT_N:
        half, step = size // 2, _FFT_N // size
        for k in range(half):
            w = _TWIDDLE[k * step]
            for a in range(k, _FFT_N, size):
                t = x[a + half] * w
                x[a + half] = x[a] - t
                x[a] += t
        size *= 2
    return x


class Viz(QObject):
    """Spectrum levels for the visualizer. Real FFT when Qt can hand over decoded audio
    (PySide6 6.8+), otherwise a smooth animated fallback."""
    tick = Signal()

    def __init__(self, eng):
        super().__init__()
        self.eng = eng
        self.levels = [0.0] * BANDS
        self.target = [0.0] * BANDS
        self.frames = deque(maxlen=600)
        self.real, self.active, self._bad, self._t = False, False, 0, 0.0
        self._idx = {}
        self.timer = QTimer(self)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self._step)
        if HAS_ABO:
            try:
                self.out = QAudioBufferOutput(self)
                eng.player.setAudioBufferOutput(self.out)
                self.out.audioBufferReceived.connect(self._buf)
                self.real = True
            except Exception as ex:
                print("[viz] real audio data unavailable:", repr(ex), file=sys.stderr)

    def set_active(self, on):
        self.active = on
        if on:
            self.timer.start()
        else:
            self.timer.stop()
            self.frames.clear()

    @staticmethod
    def _bytes(buf):
        raw, n = buf.constData(), buf.byteCount()
        for fn in (lambda: bytes(memoryview(raw))[:n],
                   lambda: (raw.setsize(n), bytes(memoryview(raw)))[1],
                   lambda: ctypes.string_at(int(raw), n)):
            try:
                return fn()
            except Exception:
                pass
        raise ValueError("no buffer access")

    def _band_idx(self, rate):
        """First and last FFT bin of each bar, spaced logarithmically from 40 Hz to 16 kHz."""
        if rate not in self._idx:
            top = min(16000.0, rate * 0.45)
            edges = [40.0 * (top / 40.0) ** (i / BANDS) for i in range(BANDS + 1)]
            bins = [min(_FFT_N // 2, max(1, int(f * _FFT_N / rate))) for f in edges]
            self._idx[rate] = [(lo, max(hi, lo + 1)) for lo, hi in zip(bins, bins[1:])]
        return self._idx[rate]

    def _buf(self, buf):
        if not (self.active and self.real):
            return
        try:
            fmt = buf.format()
            rate, ch = fmt.sampleRate(), max(1, fmt.channelCount())
            SF = QAudioFormat.SampleFormat
            spec = {SF.Int16: ("h", 32768.0, 0.0), SF.Int32: ("i", 2147483648.0, 0.0),
                    SF.Float: ("f", 1.0, 0.0), SF.UInt8: ("B", 128.0, 128.0)}.get(fmt.sampleFormat())
            if not spec or rate <= 0:
                raise ValueError("unsupported format")
            code, scale, off = spec
            t0 = buf.startTime()
            if t0 >= 0 and 0 <= t0 - getattr(self, "_t0", -10**9) < 33000:
                return                                  # about 30 updates a second is enough
            self._t0 = t0
            b = self._bytes(buf)
            size = 4 if code in "if" else 2 if code == "h" else 1
            data = memoryview(b[: len(b) // size * size]).cast(code)
            total = len(data) // ch
            skip = 2 if total >= 2 * _FFT_N else 1
            if total < _FFT_N:
                return
            x = [(data[n * skip * ch] + data[n * skip * ch + ch - 1]) * 0.5 for n in range(_FFT_N)]
            mag = _fft([(v - off) / scale for v in x])
            levels = []
            for i, (lo, hi) in enumerate(self._band_idx(rate // skip)):
                peak = max(abs(c) for c in mag[lo:hi]) / _FFT_N
                level = (20 * math.log10(peak + 1e-7) + 82) / 62 + 0.18 * i / (BANDS - 1)
                levels.append(max(0.0, min(1.0, level)))
            self.frames.append((t0 if t0 >= 0 else -1, levels))
            self._bad = 0
        except Exception as ex:
            self._bad += 1
            if self._bad > 8:
                print("[viz] falling back to animated bars:", repr(ex), file=sys.stderr)
                self.real = False

    def _step(self):
        e = self.eng
        playing = e.playing
        if playing and self.real:
            pos, got = e.player.position() * 1000, None
            while self.frames:
                t = self.frames[0][0]
                if t > pos + 10_000_000:        # stale frames from before a seek
                    self.frames.clear()
                    break
                if t == -1 or t <= pos:
                    got = self.frames.popleft()[1]
                else:
                    break
            if got is not None:
                self.target, self._last_real = got, time.monotonic()
        stale = playing and (not self.real or time.monotonic() - getattr(self, "_last_real", 0.0) > 0.4)
        if stale:                      # no usable audio data (or its timestamps drifted): keep moving
            self._t += 0.033
            self.target = [min(1.0, max(0.0, (0.75 - 0.5 * i / BANDS)
                                        * (0.45 + 0.55 * abs(math.sin(self._t * (1.7 + 0.23 * i) + i * 1.3)))
                                        * (0.7 + 0.3 * random.random()))) for i in range(BANDS)]
        elif not playing:
            self.target = [0.0] * BANDS
        for i in range(BANDS):
            c, t = self.levels[i], self.target[i]
            self.levels[i] = c + (t - c) * 0.6 if t > c else c * 0.86 + t * 0.14
        if not playing and max(self.levels) < 0.01:
            return
        self.tick.emit()


class VizWidget(QWidget):
    def __init__(self, eng):
        super().__init__()
        self.eng = eng
        self.setMinimumHeight(40)
        eng.viz.tick.connect(lambda: self.isVisible() and self.update())

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.setBrush(QColor(PANEL)); p.setPen(QPen(QColor(BORDER), 1))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 6, 6)
        lv, style = self.eng.viz.levels, self.eng.viz_style
        n, x0, y0, ww, hh = len(lv), 10.0, 10.0, w - 20.0, h - 20.0
        g = QLinearGradient(0, y0, 0, y0 + hh)
        g.setColorAt(0, QColor(ACCENT_HI)); g.setColorAt(1, QColor(ACCENT))
        if style == "Wave":
            mid = y0 + hh / 2
            pts = [(x0 + ww * i / (n - 1), lv[i] * hh / 2) for i in range(n)]
            path = QPainterPath()
            path.moveTo(pts[0][0], mid - pts[0][1])
            for (px, ph), (x, hgt) in zip(pts, pts[1:]):
                cx = (px + x) / 2
                path.cubicTo(QPointF(cx, mid - ph), QPointF(cx, mid - hgt), QPointF(x, mid - hgt))
            for (px, ph), (x, hgt) in zip(pts[::-1], pts[::-1][1:]):
                cx = (px + x) / 2
                path.cubicTo(QPointF(cx, mid + ph), QPointF(cx, mid + hgt), QPointF(x, mid + hgt))
            path.closeSubpath()
            fill = QColor(ACCENT); fill.setAlpha(110)
            p.setBrush(fill); p.setPen(QPen(QColor(ACCENT_HI), 1.5))
            p.drawPath(path)
            return
        p.setBrush(g); p.setPen(Qt.NoPen)
        bw = ww / n
        for i in range(n):
            bh = max(2.0, lv[i] * hh)
            y = y0 + hh - bh if style == "Bars" else y0 + (hh - bh) / 2
            p.drawRoundedRect(QRectF(x0 + i * bw + 1, y, bw - 2, bh), 1.5, 1.5)


class Stage(QWidget):
    """Big top area for the Vinyl (spinning disc + radial bars) and Poster (cover + bars) designs."""

    def __init__(self, eng):
        super().__init__()
        self.eng, self.mode, self.angle, self.big, self._cur = eng, "disc", 0.0, None, "unset"
        self.info_title, self.info_sub = "", ""
        eng.viz.tick.connect(self._tick)
        eng.state_changed.connect(self.load)

    def set_info(self, title, sub):
        """Poster mode draws the title/artist itself, centred at the bottom where the fade starts -
        no separate text row underneath needed, so the window can be shorter."""
        if (title, sub) != (self.info_title, self.info_sub):
            self.info_title, self.info_sub = title, sub
            if self.mode == "poster":
                self.update()

    def load(self):
        cur = self.eng.current
        if cur != self._cur:
            self._cur = cur
            pm = raw_cover(cur) if cur else None
            self.big = square(pm, 320) if pm else None
            self.update()

    def _tick(self):
        if self.isVisible():
            if self.mode == "disc" and self.eng.playing:
                self.angle = (self.angle + 1.2) % 360
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        w, h = self.width(), self.height()
        lv = self.eng.viz.levels
        pm = self.big or placeholder()
        if self.mode == "disc":
            cx, cy, r = w / 2, h / 2, (h - 56) / 2
            n = 56
            p.setPen(QPen(QColor(ACCENT), 3, Qt.SolidLine, Qt.RoundCap))
            for i in range(n):
                k = i if i < n / 2 else n - 1 - i
                l = lv[min(BANDS - 1, int(k * BANDS / (n / 2)))]
                a = 2 * math.pi * i / n - math.pi / 2
                r0, r1 = r + 6, r + 8 + l * 20
                p.drawLine(QPointF(cx + r0 * math.cos(a), cy + r0 * math.sin(a)),
                           QPointF(cx + r1 * math.cos(a), cy + r1 * math.sin(a)))
            p.save()
            p.translate(cx, cy); p.rotate(self.angle)
            path = QPainterPath(); path.addEllipse(QPointF(0, 0), r, r)
            p.setClipPath(path)
            p.drawPixmap(QRectF(-r, -r, 2 * r, 2 * r), pm, QRectF(pm.rect()))
            p.setClipping(False)
            p.setBrush(Qt.NoBrush); p.setPen(QPen(QColor(0, 0, 0, 45), 1))
            for f in (0.35, 0.5, 0.65, 0.8, 0.95):
                p.drawEllipse(QPointF(0, 0), r * f, r * f)
            p.setBrush(QColor(BG)); p.setPen(QPen(QColor(BORDER), 2))
            p.drawEllipse(QPointF(0, 0), r * 0.13, r * 0.13)
            p.restore()
            # Tonearm, resting on the edge of the record - drawn after restore() so it stays put
            # and doesn't spin with the disc.
            pivot = QPointF(w - 20, 16)
            tip = QPointF(cx + r * 0.6, cy - r * 0.55)
            p.setPen(QPen(QColor(MUTED), 4, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(pivot, tip)
            p.setBrush(QColor(BUTTON)); p.setPen(QPen(QColor(BORDER), 2))
            p.drawEllipse(pivot, 9, 9)
            p.setBrush(QColor(ACCENT)); p.setPen(Qt.NoPen)
            p.drawEllipse(tip, 4, 4)
        else:
            path = QPainterPath(); path.addRoundedRect(QRectF(0, 0, w, h), 8, 8)
            p.setClipPath(path)
            sc = pm.scaled(w, w, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            p.drawPixmap(0, 0, sc, 0, max(0, (sc.height() - h) // 2), w, h)
            fade = QColor(BG); fade.setAlpha(0)
            end = QColor(BG); end.setAlpha(235)
            g = QLinearGradient(0, h * 0.35, 0, h)
            g.setColorAt(0, fade); g.setColorAt(1, end)
            p.fillRect(QRectF(0, 0, w, h), g)
            if self.info_title:
                f = p.font(); f.setPointSize(11); f.setBold(True); p.setFont(f)
                p.setPen(QColor(TEXT))
                p.drawText(QRectF(8, h - 46, w - 16, 20), Qt.AlignHCenter | Qt.AlignVCenter,
                           p.fontMetrics().elidedText(self.info_title, Qt.ElideRight, int(w - 16)))
                f.setPointSize(9); f.setBold(False); p.setFont(f)
                p.setPen(QColor(MUTED))
                p.drawText(QRectF(8, h - 24, w - 16, 18), Qt.AlignHCenter | Qt.AlignVCenter, self.info_sub)


# ----------------------------------------------------------------- engine ---
class AudioRouter(QObject):
    """Keeps the sound on the right output device and recovers when devices come and go.

    Safety first: Windows needs a moment after a device appears (Bluetooth especially) and touching the audio
    system while it is half-ready can block the whole app.  So a change is never acted on immediately:
      1. the moment a change is noticed while music plays, it is just paused (cheap and safe);
      2. only once the device list has stayed the same for SETTLE_S is the output switched and the track
         re-opened ONCE at the same position (re-pointing a live output can leave a silent sink);
      3. then it resumes - or, if the old output was removed, pauses / keeps playing per the menu setting.
    A freeze guard writes every thread's stack to audio.log and exits if the app ever stops responding for
    FREEZE_S seconds; the next start then turns automatic switching off.
    Modes (menu): smart = the above, basic = only switch the device, off = never touch the output."""

    LOG = _UPD_DIR.parent / "audio.log"
    DEBOUNCE_MS, SETTLE_S, MAX_HOLD_S, QUIET_S = 700, 2.0, 8.0, 1.0
    LOAD_TIMEOUT_MS, POLL_MS = 4000, 4000
    FREEZE_S, FREEZE_EXIT = 45, True

    def __init__(self, eng):
        super().__init__()
        self.eng, self.audio, self.player = eng, eng.audio, eng.player
        self._bound = self._sink_id() or self._default_id()
        self._want_play, self._ended = False, False     # intent: the user wants sound right now
        self._pos, self._src = 0, None                  # last position/source seen while playing
        self._pending, self._quiet_until = None, 0.0
        self._diff, self._diff_since, self._first_noticed = None, 0.0, 0.0
        self._held, self.tripped, self._fh = False, False, None
        self.player.positionChanged.connect(self._on_pos)
        self.player.playbackStateChanged.connect(self._on_state)
        self.player.mediaStatusChanged.connect(self._on_status)
        self.player.sourceChanged.connect(self._on_source)
        try:
            self.player.errorOccurred.connect(lambda *a: self._log("player error: " + " ".join(map(str, a))))
        except Exception:
            pass
        self.devs = QMediaDevices(self)
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(self.DEBOUNCE_MS)
        self._debounce.timeout.connect(self.sync)
        self.devs.audioOutputsChanged.connect(lambda *_: self._debounce.start())
        self._poll = QTimer(self)
        self._poll.setInterval(self.POLL_MS)            # safety net: not every change raises the signal
        self._poll.timeout.connect(self.sync)
        self._poll.start()
        self._beat_timer = QTimer(self)
        self._beat_timer.setInterval(1000)
        self._beat_timer.timeout.connect(self._beat)

    # ---- start-up / shutdown / freeze guard ----------------------------------------------------
    def start(self):
        """Called once the saved settings are loaded."""
        try:
            self.LOG.parent.mkdir(parents=True, exist_ok=True)
            txt = self.LOG.read_text(encoding="utf-8", errors="replace")[-120_000:] if self.LOG.exists() else ""
        except OSError:
            txt = ""
        seg = txt[txt.rfind("=== start"):] if "=== start" in txt else txt
        froze = "Timeout (" in seg                      # faulthandler's freeze report from the previous run
        try:
            self._fh = open(self.LOG, "a", buffering=1, encoding="utf-8")
            self._fh.write(f"=== start {time.strftime('%Y-%m-%d %H:%M:%S')} ===\n")
            self._beat_timer.start()
            self._beat()
        except OSError:
            self._fh = None
        if froze and self.eng.out_mode != "off":
            self.tripped = True
            self.eng.out_mode = "off"
            self.eng.save()
            self._log("the previous run froze -> automatic output switching turned OFF")
        self._bound = self._sink_id() or self._bound
        self.sync()                                     # apply a pinned output device at start-up

    def _beat(self):
        """Heartbeat from the GUI thread: if it stops for FREEZE_S seconds, dump all stacks and exit."""
        if self._fh is not None:
            try:
                faulthandler.dump_traceback_later(self.FREEZE_S, repeat=False, file=self._fh, exit=self.FREEZE_EXIT)
            except Exception:
                pass

    def shutdown(self):
        self._beat_timer.stop()
        try:
            faulthandler.cancel_dump_traceback_later()
        except Exception:
            pass
        if self._fh is not None:
            try:
                self._fh.close()
            except OSError:
                pass
            self._fh = None

    # ---- helpers -------------------------------------------------------------------------------
    def _log(self, msg):
        try:
            if self.LOG.exists() and self.LOG.stat().st_size > 200_000:
                self.LOG.write_text("", encoding="utf-8")
            with open(self.LOG, "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%H:%M:%S')} {msg}\n")
        except Exception:
            pass

    def _snapshot(self, tag, outs=None, dflt=None):
        try:
            outs = self._outputs() if outs is None else outs
            dflt = self._default() if dflt is None else dflt
            devs = ", ".join(("*" if bytes(d.id()) == self._bound else "") + d.description() for d in outs)
            self._log(f"{tag}: devices=[{devs}] default={dflt.description() if dflt else None} "
                      f"state={self.player.playbackState()} pos={self.player.position()} "
                      f"muted={self.audio.isMuted()} vol={self.audio.volume():.2f} "
                      f"want={self._want_play} ended={self._ended} mode={self.eng.out_mode}")
        except Exception as ex:
            self._log(f"{tag}: snapshot failed: {ex}")

    def open_log(self):
        try:
            self.LOG.parent.mkdir(parents=True, exist_ok=True)
            self.LOG.touch()
        except OSError:
            pass
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.LOG)))

    @staticmethod
    def _outputs():
        try:
            return [d for d in QMediaDevices.audioOutputs() if not d.isNull()]
        except Exception:
            return []

    @staticmethod
    def _default():
        try:
            d = QMediaDevices.defaultAudioOutput()
            return None if d.isNull() else d
        except Exception:
            return None

    def _default_id(self):
        d = self._default()
        return bytes(d.id()) if d is not None else b""

    def _sink_id(self):
        try:
            return bytes(self.audio.device().id())
        except Exception:
            return b""

    @staticmethod
    def idstr(d):
        return bytes(d.id()).hex()

    def _pick(self, outs, dflt):
        pref = self.eng.out_pref
        if pref:
            for d in outs:
                if self.idstr(d) == pref:
                    return d
        return dflt

    def _desc(self, did, outs=None):
        for d in (self._outputs() if outs is None else outs):
            if bytes(d.id()) == did:
                return d.description()
        return "(gone)" if did else "(none)"

    def active_description(self):
        return self._desc(self._bound) if self._bound else ""

    def menu_items(self):
        dflt = self._default_id()
        return [(self.idstr(d), d.description(), bytes(d.id()) == dflt) for d in self._outputs()]

    def _capture(self):
        """What is loaded right now and where: (source, position_ms, state)."""
        st, s = self.player.playbackState(), self.player.source()
        if st in (QMediaPlayer.PlayingState, QMediaPlayer.PausedState) and not s.isEmpty():
            return s, int(self.player.position()), st
        return self._src, self._pos, st

    # ---- intent tracking -----------------------------------------------------------------------
    def intent(self, on):
        """Called when the *user* pauses or stops, so that recovery never restarts what they stopped."""
        self._want_play = bool(on)

    def _on_pos(self, p):
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self._pos = int(p)
            s = self.player.source()
            if not s.isEmpty():
                self._src = s

    def _on_state(self, st):
        self._log(f"state -> {st}")
        if st == QMediaPlayer.PlayingState:
            self._want_play, self._ended, self._held = True, False, False
        elif self._want_play and self._pending is None:
            self._debounce.start()                      # stopped/paused behind our back: look at devices soon

    def _on_status(self, st):
        self._log(f"status -> {st}")
        if st == QMediaPlayer.EndOfMedia:
            self._ended = True
        elif st == QMediaPlayer.InvalidMedia:
            mid_track = (self._want_play and self._src is not None and self._pos > 500
                         and self.player.source() == self._src)
            if mid_track or self._diff is not None or self._held:
                self.eng._errs = len(self.eng.queue)    # device trouble, not a bad file: don't skip the track
            else:
                self._want_play = False                 # a genuinely bad file
        if self._pending and st in (QMediaPlayer.LoadedMedia, QMediaPlayer.BufferedMedia):
            self._finish_reattach()

    def _on_source(self, url):
        if self._pending is not None:
            if not url.isEmpty() and url != self._pending[2]:
                self._pending = None                    # user moved on while we were re-opening
            return                                      # (our own empty -> track hop lands here too)
        if url.isEmpty():
            self._want_play, self._src = False, None    # queue cleared / track removed

    # ---- user-facing settings ------------------------------------------------------------------
    def set_preferred(self, idstr):
        self.eng.out_pref = idstr
        self.eng.save()
        self._quiet_until = 0.0
        self.sync()

    def set_on_disconnect(self, mode):
        self.eng.on_disconnect = "play" if mode == "play" else "pause"
        self.eng.save()

    def set_mode(self, mode):
        self.eng.out_mode = mode if mode in ("smart", "basic", "off") else "smart"
        self.eng.save()
        self._diff = None
        self._release_hold()
        self._bound = self._sink_id() or self._bound
        self._log(f"mode -> {self.eng.out_mode}")

    def reconnect(self):
        """Manual repair ("no sound"): rebuild the audio path on the current output right now."""
        tgt = self._pick(self._outputs(), self._default())
        if tgt is None:
            self.eng.notice.emit("No audio output device found")
            return
        self._snapshot("manual reconnect")
        try:
            self.audio.setDevice(tgt)
        except Exception as ex:
            self._log(f"setDevice failed: {ex}")
        self._bound = bytes(tgt.id())
        self._quiet_until, self._diff = 0.0, None
        src, pos, st = self._capture()
        if src is not None and not src.isEmpty() and st in (QMediaPlayer.PlayingState, QMediaPlayer.PausedState):
            self._reattach(src, pos, play=(st == QMediaPlayer.PlayingState))
        self.eng.notice.emit(f"Audio reconnected to {tgt.description()}")

    # ---- the actual work -----------------------------------------------------------------------
    def sync(self):
        if self.eng.out_mode == "off":
            return                                      # hands off: no audio-system calls at all
        now = time.monotonic()
        if now < self._quiet_until:
            return
        outs, dflt = self._outputs(), self._default()   # one enumeration per check
        tgt = self._pick(outs, dflt)
        if tgt is None:
            return
        present = {bytes(d.id()) for d in outs}
        lost = bool(self._bound) and bool(present) and self._bound not in present
        tid = bytes(tgt.id())
        if tid == self._bound and not lost:
            self._diff = None
            self._release_hold()                        # it changed back before we acted
            return
        key = (tid, lost)
        if self._diff != key:                           # first sighting (or it changed again): start the clock
            if self._diff is None:
                self._first_noticed = now
            self._diff, self._diff_since = key, now
            self._snapshot(f"change noticed {self._desc(self._bound, outs)} -> {tgt.description()} lost={lost}", outs, dflt)
            self._hold_if_playing()
            QTimer.singleShot(int(self.SETTLE_S * 1000) + 150, self.sync)
            return
        if now - self._diff_since < self.SETTLE_S and now - self._first_noticed < self.MAX_HOLD_S:
            return                                      # still settling
        self._diff = None
        self._act(tgt, tid, lost, present, outs, dflt)

    def _hold_if_playing(self):
        if self._want_play and not self._pending and self.player.playbackState() == QMediaPlayer.PlayingState:
            self._held = True
            self._log("holding (paused) until the device list settles")
            self.player.pause()

    def _release_hold(self):
        if self._held:
            self._held = False
            if self._want_play and not self._pending and self.player.playbackState() == QMediaPlayer.PausedState:
                self.player.play()

    def _act(self, tgt, tid, lost, present, outs, dflt):
        old = self._bound
        self._snapshot(f"switching to {tgt.description()}", outs, dflt)
        try:
            self.audio.setDevice(tgt)
        except Exception as ex:
            self._log(f"setDevice failed: {ex}")
            self._release_hold()
            return
        self._bound = tid
        if self.eng.out_mode == "basic":
            self._release_hold()                        # device only, no reload
            return
        src, pos, st = self._capture()
        active = st in (QMediaPlayer.PlayingState, QMediaPlayer.PausedState)
        want = self._want_play and not self._ended
        self._held = False
        if src is None or src.isEmpty() or not (want or active):
            return                                      # nothing loaded / the user stopped it
        if not want:                                    # user had it paused: make sure play works on the new sink
            self._reattach(src, pos, play=False)
            return
        gone = lost or (bool(old) and old not in present)
        play = (not gone) or self.eng.on_disconnect == "play"
        self._reattach(src, pos, play=play)
        if gone:
            self.eng.notice.emit(f"Output removed - now playing on {tgt.description()}" if play
                                 else "Output removed - paused. Press play to continue.")

    def _reattach(self, src, pos, play):
        self._log(f"re-open {src.toString()[-40:]} at {pos} ms -> {'play' if play else 'pause'}")
        self._pending = (pos, play, src)
        self._quiet_until = time.monotonic() + self.QUIET_S
        path = Path(src.toLocalFile())
        if path in self.eng.queue:
            self.eng.idx = self.eng.queue.index(path)            # keep the UI on the right track
        self.player.setSource(QUrl())                            # same-source setSource is a no-op in Qt,
        self.player.setSource(src)                               # so go via empty to force a real reload
        QTimer.singleShot(self.LOAD_TIMEOUT_MS, self._finish_reattach)

    def _finish_reattach(self):
        if not self._pending:
            return
        pos, play, src = self._pending
        self._pending = None
        if self.player.source() != src:
            return
        try:
            if pos:
                self.player.setPosition(pos)
            if play:
                self.player.play()
            else:
                self._want_play = False
                self.player.pause()
        except Exception as ex:
            self._log(f"resume failed: {ex}")


class Engine(QObject):
    state_changed = Signal()
    queue_changed = Signal()
    error = Signal(str)
    notice = Signal(str)

    def __init__(self):
        super().__init__()
        self.audio = QAudioOutput()
        self.player = QMediaPlayer()
        self.player.setAudioOutput(self.audio)
        self.out_pref, self.on_disconnect, self.out_mode = "", "pause", "smart"
        self.router = AudioRouter(self)
        self.player.mediaStatusChanged.connect(self._status)
        self.player.playbackStateChanged.connect(lambda *_: self.state_changed.emit())
        self.viz = Viz(self)
        self.queue, self.idx, self._errs = [], -1, 0
        self.shuffle, self.repeat = False, "off"          # repeat: off | all (playlist) | one (track)
        self.theme, self.design, self.viz_style = DEFAULT_THEME, DEFAULT_DESIGN, VIZ_STYLES[0]
        self.custom, self.keys = {}, dict(DEFAULT_KEYS)
        # Beta: play counts/last-played per track
        # (path string -> int / epoch seconds) for the metrics window and the stale-cache cleanup,
        # and total listening time in seconds.
        self.play_counts, self.last_played, self.listen_seconds = {}, {}, 0.0
        self.window_position = DEFAULT_WINDOW_POSITION
        self._vol_timer = QTimer(self)
        self._vol_timer.setSingleShot(True)
        self._vol_timer.setInterval(400)
        self._vol_timer.timeout.connect(self.save)
        self._listen_timer = QTimer(self)
        self._listen_timer.setInterval(1000)
        self._listen_timer.timeout.connect(self._tick_listen_time)
        self._listen_timer.start()
        self._load()
        self.router.start()                     # freeze guard + apply a pinned output device
        QTimer.singleShot(300, self._restore_playback)   # resume last track/position on launch
        QTimer.singleShot(5000, self.cleanup_stale_cache)   # shortly after launch, then every hour
        self.cleanup_timer = QTimer(self); self.cleanup_timer.timeout.connect(self.cleanup_stale_cache)
        self.cleanup_timer.start(3600 * 1000)

    def _load(self):
        self.playlists, self.saved, self.source, self.unused_since = {}, None, None, {}
        try:
            d = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            self.theme = d.get("theme", DEFAULT_THEME)
            self.design = d.get("design", DEFAULT_DESIGN)
            self.viz_style = d.get("viz_style", VIZ_STYLES[0])
            self.custom = d.get("custom", {})
            self.keys = {**DEFAULT_KEYS, **{k: v for k, v in d.get("keys", {}).items() if v in VK or v == ""}}
            self.queue = [Path(p) for p in d.get("queue", []) if Path(p).exists()]
            self.playlists = {n: list(v) for n, v in d.get("playlists", {}).items()}
            self.unused_since = d.get("unused_since", {})
            self._restore_idx = d.get("idx", -1)
            name = d.get("source")
            if name is not None:                       # a playlist was playing when the app closed
                songs = self.pl_songs(name) if name in self.playlists else []
                if songs:
                    self.saved, self.queue, self.source = self.queue, songs, name
                else:
                    self._restore_idx = -1
            self._restore_pos = d.get("position", 0)
            self._restore_playing = d.get("was_playing", False)
            self.play_counts = d.get("play_counts", {})
            self.last_played = d.get("last_played", {})
            self.listen_seconds = d.get("listen_seconds", 0.0)
            wp = d.get("window_position", DEFAULT_WINDOW_POSITION)
            self.window_position = wp if wp in WINDOW_POSITIONS else DEFAULT_WINDOW_POSITION
            global _window_position
            _window_position = self.window_position
            self.audio.setVolume(d.get("volume", 0.6))
            self.shuffle = d.get("shuffle", False)
            rp = d.get("repeat", "off")
            self.repeat = rp if rp in ("off", "all", "one") else ("one" if rp is True else "off")
            self.out_pref = d.get("out_pref", "")
            self.on_disconnect = d.get("on_disconnect", "pause")
            self.out_mode = d.get("out_mode", "smart") if d.get("out_mode") in ("smart", "basic", "off") else "smart"
        except Exception:
            self.audio.setVolume(0.6)

    def save(self):
        for key in self._listed():                       # back in a list: its week starts over
            self.unused_since.pop(key, None)
        try:
            STATE_FILE.write_text(json.dumps({
                "queue": [str(p) for p in self.mine],
                "source": self.source,
                "unused_since": self.unused_since,
                "playlists": self.playlists,
                "volume": self.audio.volume(),
                "shuffle": self.shuffle, "repeat": self.repeat,
                "theme": self.theme, "design": self.design, "viz_style": self.viz_style,
                "custom": self.custom, "keys": self.keys,
                "out_pref": self.out_pref, "on_disconnect": self.on_disconnect, "out_mode": self.out_mode,
                "idx": self.idx, "position": self.player.position() if self.current else 0,
                "was_playing": self.playing,
                "play_counts": self.play_counts,
                "last_played": self.last_played, "listen_seconds": self.listen_seconds,
                "window_position": self.window_position,
            }), encoding="utf-8")
        except Exception:
            pass

    @property
    def mine(self):
        """Your queue, whether or not a playlist is playing over it."""
        return self.queue if self.saved is None else self.saved

    def play_queue(self, i):
        """Go back to your queue (if a playlist is playing) and play song i of it."""
        if self.saved is not None:
            self.queue, self.saved, self.source, self.idx = self.saved, None, None, -1
            self.queue_changed.emit()
        self.play_index(i)

    def remove_mine(self, i):
        if self.saved is None:
            self.remove(i)
        elif 0 <= i < len(self.saved):
            del self.saved[i]
            self.save()
            self.queue_changed.emit()

    # playlists: none of these touch the queue or what is playing
    def pl_add(self, name, paths):
        songs = self.playlists.setdefault(name, [])
        new = [str(p) for p in paths if str(p) not in songs]
        songs += new
        if name == self.source:
            self.queue += [Path(p) for p in new]
        self.save()
        self.queue_changed.emit()                       # only tells the pages to redraw

    def pl_songs(self, name):
        return [Path(p) for p in self.playlists.get(name, []) if Path(p).exists()]

    def pl_play(self, name, start=0):
        """Plays the playlist from its own copy. Your queue is not changed."""
        songs = self.pl_songs(name)
        if not songs:
            return
        if self.saved is None:
            self.saved = self.queue
        self.queue, self.source, self.idx = songs, name, -1
        self.queue_changed.emit()
        self.play_index(start)

    # queue
    def add(self, paths):
        for p in map(Path, paths):
            if p.suffix.lower() in AUDIO_EXT and p not in self.mine:
                self.mine.append(p)
        self.save()
        self.queue_changed.emit()

    def remove(self, i):
        if not 0 <= i < len(self.queue):
            return
        was_playing = self.playing
        del self.queue[i]
        replay = None
        if i == self.idx:
            self.player.stop()
            self.player.setSource(QUrl())
            self.idx = -1
            if was_playing and self.queue:
                replay = min(i, len(self.queue) - 1)
        elif i < self.idx:
            self.idx -= 1
        self.save()
        self.queue_changed.emit()
        self.state_changed.emit()
        if replay is not None:
            self.play_index(replay)

    def clear(self):
        if self.saved is not None:                     # a playlist is playing: empty only your queue
            self.saved.clear()
            self.save()
            self.queue_changed.emit()
            return
        self.player.stop()
        self.player.setSource(QUrl())
        self.queue.clear()
        self.idx = -1
        self.save()
        self.queue_changed.emit()
        self.state_changed.emit()

    def play_paths(self, paths):
        paths = [Path(p) for p in paths]
        for p in paths:
            _cover_cache.pop(p, None)
        self.add(paths)
        if paths and paths[0] in self.mine:
            self.play_queue(self.mine.index(paths[0]))

    def play_path(self, path):
        self.play_paths([path])

    # transport
    def play_index(self, i):
        if not (0 <= i < len(self.queue)):
            return
        self.idx = i
        self.player.setSource(QUrl.fromLocalFile(str(self.queue[i])))
        self.player.play()
        self._mark_played(self.queue[i])
        self.state_changed.emit()

    def _mark_played(self, path):
        key = str(path)
        self.play_counts[key] = self.play_counts.get(key, 0) + 1
        self.last_played[key] = time.time()
        self.save()

    def _tick_listen_time(self):
        if self.playing:
            self.listen_seconds += 1

    def set_window_position(self, pos):
        global _window_position
        if pos not in WINDOW_POSITIONS:
            return
        self.window_position = _window_position = pos
        self.save()

    def _listed(self):
        """Every song that is in your queue, in what is playing, or in any playlist."""
        songs = [str(p) for p in self.queue + self.mine]
        songs += [p for playlist in self.playlists.values() for p in playlist]
        return {os.path.normcase(p) for p in songs}

    def cleanup_stale_cache(self):
        """Deletes downloads that have been in no queue or playlist, and unplayed, for a full week."""
        now, week = time.time(), 7 * 86400
        keep = self._listed()
        played = {os.path.normcase(k): v for k, v in self.last_played.items()}
        removed, seen = [], {}
        for f in LIB_DIR.iterdir():
            if not f.is_file() or f.suffix.lower() not in AUDIO_EXT:
                continue
            key = os.path.normcase(str(f))
            if key in keep:
                continue
            since = self.unused_since.get(key, now)      # the week starts when it is first found unlisted
            if now - max(since, played.get(key, 0)) >= week:
                try:
                    f.unlink()
                    removed.append(str(f))
                    continue
                except OSError:
                    pass
            seen[key] = since
        self.unused_since = seen
        for key in removed:
            self.play_counts.pop(key, None)
            self.last_played.pop(key, None)
        if removed:
            self.notice.emit(f"Removed {len(removed)} unused download"
                             f"{'s' if len(removed) != 1 else ''} after a week")
        self.save()

    def _restore_playback(self):
        """Load back whatever track/position/playing-state was active when the app last closed,
        instead of starting on a blank "Nothing playing" screen every time."""
        i = getattr(self, "_restore_idx", -1)
        if not (0 <= i < len(self.queue)):
            return
        self.idx = i
        self.player.setSource(QUrl.fromLocalFile(str(self.queue[i])))
        self.state_changed.emit()                     # UI shows the right track immediately

        def _seek():
            pos = getattr(self, "_restore_pos", 0)
            if pos:
                self.player.setPosition(pos)
            if getattr(self, "_restore_playing", False):
                self.player.play()
            self.state_changed.emit()
        QTimer.singleShot(250, _seek)                  # let the media actually load first

    def toggle(self):
        if self.playing:
            self.router.intent(False)           # a deliberate pause
            self.player.pause()
        elif self.player.source().isEmpty():
            if self.queue:
                self.play_index(max(self.idx, 0))
        else:
            self.player.play()

    def next(self):
        if not self.queue:
            return
        if self.shuffle and len(self.queue) > 1:
            n = random.choice([i for i in range(len(self.queue)) if i != self.idx])
        else:
            n = (self.idx + 1) % len(self.queue)
        self.play_index(n)

    def prev(self):
        if not self.queue:
            return
        if self.player.position() > 3000:
            self.player.setPosition(0)
        else:
            self.play_index((self.idx - 1) % len(self.queue))

    def set_volume(self, v):
        self.audio.setVolume(max(0.0, min(1.0, v)))
        self._vol_timer.start()

    def _status(self, st):
        if st == QMediaPlayer.EndOfMedia:
            if self.repeat == "one":
                self.play_index(self.idx)
            elif self.repeat == "all" or self.idx < len(self.queue) - 1 or self.shuffle:
                self.next()
        elif st in (QMediaPlayer.LoadedMedia, QMediaPlayer.BufferedMedia):
            self._errs = 0
        elif st == QMediaPlayer.InvalidMedia:
            self.error.emit(f"Can't play: {elide(self.current_title, 60)}")
            self._errs += 1
            if self._errs < len(self.queue):
                QTimer.singleShot(150, self.next)

    @property
    def playing(self):
        return self.player.playbackState() == QMediaPlayer.PlayingState

    @property
    def current(self):
        return self.queue[self.idx] if 0 <= self.idx < len(self.queue) else None

    @property
    def current_title(self):
        return self.current.stem if self.current else "Nothing playing"


# -------------------------------------------------------------------- SMTC ---
class Smtc(QObject):
    """Windows System Media Transport Controls (media keys, volume flyout, lock screen)."""
    command = Signal(str)
    seek = Signal(int)

    def __init__(self, eng):
        super().__init__()
        self.eng, self.ok, self._shown = eng, False, "unset"
        self._keep = []
        self.err = SMTC_ERR
        if not HAS_SMTC:
            print("[SMTC]", self.err, file=sys.stderr)
            return
        try:
            self.mp = WinMediaPlayer()
            self.mp.command_manager.is_enabled = False   # we drive SMTC ourselves
            self.smtc = self.mp.system_media_transport_controls
            self.smtc.is_enabled = True
            self.smtc.is_stop_enabled = True
            self.smtc.add_button_pressed(self._on_button)
            self.smtc.add_playback_position_change_requested(self._on_seek)
            self.command.connect(self._run)
            self.seek.connect(eng.player.setPosition)
            self.ok = True
            self.update()
        except Exception as ex:
            self.ok = False
            self.err = f"init failed: {ex!r}"
            print("[SMTC]", self.err, file=sys.stderr)

    # called on a WinRT thread -> bounce to the Qt thread via signals
    def _on_button(self, sender, args):
        names = {SmtcButton.PLAY: "play", SmtcButton.PAUSE: "pause", SmtcButton.STOP: "stop",
                 SmtcButton.NEXT: "next", SmtcButton.PREVIOUS: "prev"}
        n = names.get(args.button)
        if n:
            self.command.emit(n)

    def _on_seek(self, sender, args):
        self.seek.emit(int(args.requested_playback_position.total_seconds() * 1000))

    def _run(self, n):
        e = self.eng
        if n == "play" and not e.playing:
            e.toggle()
        elif n == "pause" and e.playing:
            e.toggle()
        elif n == "stop":
            e.router.intent(False)
            e.player.stop()
        elif n == "next":
            e.next()
        elif n == "prev":
            e.prev()

    def update(self):
        if not self.ok:
            return
        try:
            e, s = self.eng, self.smtc
            has = bool(e.queue)
            s.is_play_enabled = s.is_pause_enabled = has
            s.is_next_enabled = s.is_previous_enabled = has
            st = e.player.playbackState()
            s.playback_status = (MediaPlaybackStatus.PLAYING if st == QMediaPlayer.PlayingState else
                                 MediaPlaybackStatus.PAUSED if e.current and st == QMediaPlayer.PausedState else
                                 MediaPlaybackStatus.STOPPED)
            if e.current != self._shown:
                self._shown = e.current
                self._meta()
            self.timeline()
        except Exception as ex:
            print("[SMTC] update failed:", repr(ex), file=sys.stderr)

    def _meta(self):
        du, cur = self.smtc.display_updater, self.eng.current
        if not cur:
            du.clear_all(); du.update()
            return
        du.type = MediaPlaybackType.MUSIC
        du.music_properties.title = cur.stem
        du.music_properties.artist = "TrayTune"
        try:
            du.thumbnail = self._thumb(cur)
        except Exception as ex:
            print("[SMTC] stream thumbnail failed:", repr(ex), file=sys.stderr)
            try:
                f = Path(QDir.temp().filePath(f"traytune_cover_{abs(hash(str(cur)))}.png"))
                self._png(cur, f)
                du.thumbnail = RandomAccessStreamReference.create_from_uri(Uri(f.as_uri()))
            except Exception as ex2:
                print("[SMTC] file thumbnail failed:", repr(ex2), file=sys.stderr)
        du.update()

    @staticmethod
    def _png_bytes(cur):
        pm = raw_cover(cur)
        pm = square(pm, 300) if pm else placeholder().scaled(300, 300, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.WriteOnly)
        pm.save(buf, "PNG")
        buf.close()
        return bytes(ba.data())

    def _png(self, cur, f):
        f.write_bytes(self._png_bytes(cur))

    def _thumb(self, cur):
        data = self._png_bytes(cur)

        async def make():
            stream = InMemoryRandomAccessStream()
            w = DataWriter(stream)
            try:
                w.write_bytes(data)
            except Exception:
                w.write_bytes(list(data))
            await w.store_async()
            await w.flush_async()
            w.detach_stream()
            stream.seek(0)
            return RandomAccessStreamReference.create_from_stream(stream)

        return asyncio.run(make())

    def timeline(self):
        if not self.ok:
            return
        try:
            dur = self.eng.player.duration()
            if dur <= 0:
                return
            tp = SystemMediaTransportControlsTimelineProperties()
            tp.start_time = tp.min_seek_time = timedelta(0)
            tp.end_time = tp.max_seek_time = timedelta(milliseconds=dur)
            tp.position = timedelta(milliseconds=max(0, min(dur, self.eng.player.position())))
            self.smtc.update_timeline_properties(tp)
        except Exception:
            pass

    def close(self):
        if self.ok:
            try:
                self.smtc.is_enabled = False
                self.mp.close()
            except Exception:
                pass


# ------------------------------------------------------------- player page --
class PlayerPage(QWidget):
    COVER = 60
    VINYL_COVER = 76   # Vinyl's little record is a bit bigger than the plain square cover slot

    def __init__(self, eng, win):
        super().__init__()
        self.setObjectName("page")
        self.eng, self.win = eng, win
        self._gen, self._shown = 0, "unset"
        self._vinyl, self._vinyl_angle, self._vinyl_base_pm = False, 0.0, None
        self._vinyl_timer = QTimer(self)
        self._vinyl_timer.setInterval(40)
        self._vinyl_timer.timeout.connect(self._vinyl_tick)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(6)

        self.stage = Stage(eng); self.stage.hide()
        lay.addWidget(self.stage)

        top = QHBoxLayout(); top.setSpacing(10)
        self._term = False
        self.cover = QLabel(); self.cover.setFixedSize(self.COVER, self.COVER)
        info = QVBoxLayout(); info.setSpacing(2)
        info.addStretch()
        self.eyebrow = QLabel(""); self.eyebrow.setObjectName("eyebrow"); self.eyebrow.hide()
        info.addWidget(self.eyebrow)
        self.track = QLabel("Nothing playing"); self.track.setObjectName("track"); self.track.setWordWrap(True)
        self.sub = QLabel(""); self.sub.setObjectName("muted")
        info.addWidget(self.track); info.addWidget(self.sub); info.addStretch()
        top.addWidget(self.cover); top.addLayout(info, 1)
        lay.addLayout(top)

        # Visualizer design only: a small title above a compact row of [cover | bars], sitting up
        # here above the controls (same spot Classic's cover+info row occupies), instead of the
        # bars filling the whole remaining width/height down at the bottom of the page.
        self.viz_title = QLabel(""); self.viz_title.setObjectName("muted")
        self.viz_title.setAlignment(Qt.AlignHCenter); self.viz_title.hide()
        lay.addWidget(self.viz_title)
        vizrow = QHBoxLayout(); vizrow.setSpacing(10)
        self.viz_cover = QLabel(); self.viz_cover.setFixedSize(56, 56); self.viz_cover.hide()
        self.viz = VizWidget(eng); self.viz.hide(); self.viz.setFixedHeight(56)
        vizrow.addWidget(self.viz_cover); vizrow.addWidget(self.viz, 1)
        lay.addLayout(vizrow)

        self.lyric = MarqueeLabel(""); self.lyric.setObjectName("lyric")
        self.lyric.setAlignment(Qt.AlignLeft | Qt.AlignVCenter); self.lyric.setFixedHeight(16)
        self._lyr_fx = QGraphicsOpacityEffect(self.lyric); self._lyr_fx.setOpacity(1.0)
        self.lyric.setGraphicsEffect(self._lyr_fx)
        self._lyr_anim, self._lyr_gen, self._lyr_target = None, 0, ""
        lay.addWidget(self.lyric)

        srow = QHBoxLayout(); srow.setSpacing(8)
        self.seek = ClickSlider(Qt.Horizontal)
        self.seek.sliderMoved.connect(eng.player.setPosition)
        self.time = QLabel("0:00 / 0:00"); self.time.setObjectName("muted")
        self.time.setFixedWidth(68); self.time.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        srow.addWidget(self.seek, 1); srow.addWidget(self.time)
        lay.addLayout(srow)

        row = QHBoxLayout(); row.setSpacing(8)
        self.b_shuf = ibtn("shuffle", "Shuffle"); self.b_shuf.setCheckable(True)
        self.b_shuf.setChecked(eng.shuffle); self.b_shuf.toggled.connect(self._shuf)
        self.b_prev = ibtn("prev", "Previous"); self.b_prev.clicked.connect(eng.prev)
        self.b_play = ibtn("play", "Play / Pause", 40, 18, "play", DARK); self.b_play.clicked.connect(eng.toggle)
        self.b_next = ibtn("next", "Next"); self.b_next.clicked.connect(eng.next)
        self.b_rep = ibtn("repeat", "Repeat"); self.b_rep.setCheckable(True)
        self.b_rep.clicked.connect(self.cycle_repeat)
        row.addStretch()
        for b in (self.b_shuf, self.b_prev, self.b_play, self.b_next, self.b_rep):
            row.addWidget(b)
        # Terminal only: volume shares this same row instead of its own row lower down (matches the mockup)
        self.vi2 = QLabel(); self.vi2.hide()
        self.vol2 = ClickSlider(Qt.Horizontal); self.vol2.setRange(0, 100); self.vol2.hide()
        self.vol2.valueChanged.connect(lambda v: eng.set_volume(v / 100))
        row.addSpacing(6); row.addWidget(self.vi2); row.addWidget(self.vol2, 1)
        row.addStretch()
        lay.addLayout(row)
        self._tint(self.b_shuf, "shuffle"); self._tint_rep()

        self.list = QListWidget()
        self.list.setIconSize(QSize(30, 30))
        self.list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.itemClicked.connect(lambda it: eng.play_index(self.list.row(it)))
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._ctx)
        lay.addWidget(self.list, 1)

        self.brow = QWidget(); brow = QHBoxLayout(self.brow); brow.setContentsMargins(0, 0, 0, 0); brow.setSpacing(6)
        b_search = ibtn("search", "Search & download"); b_search.clicked.connect(win.show_search)
        b_add = ibtn("plus", "Add files"); b_add.clicked.connect(self.add_files)
        self.vi = vi = QLabel(); vi.setPixmap(icon("volume", MUTED).pixmap(14, 14))
        self.vol = ClickSlider(Qt.Horizontal); self.vol.setRange(0, 100)
        self.vol.setValue(int(eng.audio.volume() * 100))
        self.vol.valueChanged.connect(lambda v: eng.set_volume(v / 100))
        self.vol2.setValue(self.vol.value())
        b_clr = ibtn("trash", "Remove selected song"); b_clr.clicked.connect(self._rm_sel)
        brow.addWidget(b_search); brow.addWidget(b_add); brow.addSpacing(6)
        brow.addWidget(vi); brow.addWidget(self.vol, 1); brow.addSpacing(6); brow.addWidget(b_clr)
        lay.addWidget(self.brow)

        eng.player.positionChanged.connect(self._pos)
        eng.player.durationChanged.connect(lambda d: self.seek.setRange(0, d))
        self._lyr, self._lyr_times, self._lyr_path, self._li = [], [], "unset", -2
        self._lyr_wait, self._lyr_cache, self._lyr_jobs = None, {}, set()
        eng.state_changed.connect(self._lyr_track)
        eng.player.durationChanged.connect(self._lyr_dur)
        eng.player.positionChanged.connect(self._lyr_pos)
        eng.state_changed.connect(self.refresh_state)
        eng.queue_changed.connect(self.refresh_queue)
        self.refresh_queue()
        self.refresh_state()

    # lyrics (one synced line)
    def _lyr_text(self, text):
        if self._term and text:
            text = f"l: {text}"
        self.lyric.setFullText(text)

    def _lyr_fade(self, a, b, ms, then):
        self._lyr_gen += 1
        gen = self._lyr_gen
        if self._lyr_anim is not None:
            try:
                self._lyr_anim.stop(); self._lyr_anim.deleteLater()
            except RuntimeError:
                pass
        an = QPropertyAnimation(self._lyr_fx, b"opacity", self)
        an.setDuration(ms); an.setStartValue(a); an.setEndValue(b)
        an.finished.connect(lambda: gen == self._lyr_gen and then())
        self._lyr_anim = an
        an.start()

    def _lyr_swap(self):
        self._lyr_text(self._lyr_target)
        self._lyr_fade(0.0, 1.0, 240, lambda: None)

    def _lyr_show(self, text):
        """Fade the old line out, swap the text, fade the new line in."""
        if text == self._lyr_target:
            return
        self._lyr_target = text
        if not text or not self.lyric.isVisible():
            self._lyr_gen += 1
            self._lyr_fx.setOpacity(1.0)
            self._lyr_text(text)
            return
        self._lyr_fade(self._lyr_fx.opacity(), 0.0, 130, self._lyr_swap)

    def _lyr_set(self, lines):
        self._lyr, self._lyr_times, self._li = lines, [t for t, _ in lines], -2
        if lines:
            self._lyr_pos(self.eng.player.position())
        else:
            self._lyr_show("No synced lyrics found")

    def _lyr_track(self):
        cur = self.eng.current
        if cur == self._lyr_path:
            return
        self._lyr_path, self._lyr_wait = cur, None
        self._lyr, self._lyr_times, self._li = [], [], -2
        self._lyr_show("")
        if not cur:
            return
        key = str(cur)
        cache = LYR_DIR / (hashlib.md5(key.encode("utf-8")).hexdigest() + ".json")
        side = cur.with_suffix(".lrc")
        try:
            if key in self._lyr_cache:
                return self._lyr_set(self._lyr_cache[key])
            if side.exists():
                return self._lyr_set(parse_lrc(side.read_text(encoding="utf-8", errors="ignore")))
            if cache.exists():
                lines = [tuple(x) for x in json.loads(cache.read_text(encoding="utf-8"))]
                self._lyr_cache[key] = lines
                return self._lyr_set(lines)
        except Exception:
            pass
        self._lyr_wait = cur          # fetch once the duration is known (better match)
        self._lyr_show("Searching lyrics…")
        QTimer.singleShot(2500, lambda c=cur: self._lyr_fetch(c, 0))

    def _lyr_dur(self, d):
        if d > 0 and self._lyr_wait:
            self._lyr_fetch(self._lyr_wait, d / 1000)

    def _lyr_fetch(self, path, dur):
        if self._lyr_wait != path:
            return
        self._lyr_wait = None
        w = LyricsWorker(str(path), path.stem, dur)
        w.done.connect(self._lyr_done)
        self._lyr_jobs.add(w)
        w.finished.connect(lambda w=w: self._lyr_jobs.discard(w))
        w.start()

    def _lyr_done(self, key, lines):
        self._lyr_cache[key] = lines
        if lines:
            try:
                (LYR_DIR / (hashlib.md5(key.encode("utf-8")).hexdigest() + ".json")).write_text(
                    json.dumps(lines), encoding="utf-8")
            except Exception:
                pass
        if str(self._lyr_path) == key:
            self._lyr_set(lines)

    def _lyr_pos(self, p):
        if not self._lyr_times:
            return
        i = bisect.bisect_right(self._lyr_times, p + 150) - 1
        if i != self._li:
            self._li = i
            self._lyr_show((self._lyr[i][1] or "♪") if i >= 0 else "♪")

    def lyrics_shutdown(self):
        for w in list(self._lyr_jobs):
            w.requestInterruption()
        for w in list(self._lyr_jobs):
            if not w.wait(300):
                w.terminate(); w.wait(300)

    def apply_term(self, term):
        self._term = bool(term)
        self._shown = object()                     # force the cover to redraw plain vs. pixelated below
        self.eyebrow.setVisible(self._term)
        self.sub.setVisible(not self._term)
        self.brow.setVisible(not self._term)       # Classic's own volume+search+add+trash row
        self.vi2.setVisible(self._term)             # Terminal's volume, sharing the transport row instead
        self.vol2.setVisible(self._term)
        # QSS padding on QLabel is unreliable here, so push the text away from the left accent
        # border directly via the label's own indent instead - this is what actually moves it.
        self.lyric.setIndent(16 if self._term else 0)
        self._retint_all()
        self.refresh_state()

    def _retint_all(self):
        """Re-colour every hand-drawn icon from the active theme (Terminal included, same as any design)."""
        self.vi.setPixmap(icon("volume", MUTED).pixmap(14, 14))
        self.vi2.setPixmap(icon("volume", MUTED).pixmap(14, 14))
        self.b_play.setIcon(icon("pause" if self.eng.playing else "play", DARK))
        self._tint(self.b_shuf, "shuffle"); self._tint_rep()

    def apply_design(self, d):
        st = d.get("stage")
        self.stage.setVisible(bool(st))
        if st:
            self.stage.mode = st
            self.stage.setFixedHeight(d["stage_h"])
            self.stage.load()
        poster = st == "poster"        # Poster draws its own title/artist overlay on the artwork
        viz_on = d["viz"]              # Visualizer shows its own small title above [cover | bars]
        self._vinyl = bool(d.get("vinyl"))  # Vinyl: the regular cover slot spins as a little record
        self.cover.setFixedSize(self.VINYL_COVER, self.VINYL_COVER) if self._vinyl \
            else self.cover.setFixedSize(self.COVER, self.COVER)
        self._compact_info = poster or viz_on
        self.cover.setVisible(not st and not viz_on)
        self.track.setVisible(not self._compact_info)
        self.sub.setVisible(not self._compact_info)
        self.viz_title.setVisible(viz_on)
        self.viz_cover.setVisible(viz_on)
        self.list.setVisible(d["list"])
        self.viz.setVisible(viz_on)
        al = Qt.AlignHCenter if st else Qt.AlignLeft
        self.track.setAlignment(al); self.sub.setAlignment(al)
        self._shown = object()  # force cover/viz_cover pixmaps and stage overlay text to redraw
        if self._vinyl:
            self._vinyl_timer.start()
        else:
            self._vinyl_timer.stop()
        self.refresh_state()  # redraw the cover right now - otherwise it only updates on the next
                               # play/pause/track-change event, so switching design while paused or
                               # with nothing playing left the OLD shape on screen until playback moved

    # toggles
    def _tint(self, btn, name):
        btn.setIcon(icon(name, ACCENT if btn.isChecked() else TEXT))

    def _shuf(self, v):
        self.eng.shuffle = v; self.eng.save(); self._tint(self.b_shuf, "shuffle")

    def _tint_rep(self):
        m = self.eng.repeat
        self.b_rep.setIcon(icon("repeat1" if m == "one" else "repeat", TEXT if m == "off" else ACCENT))
        self.b_rep.setToolTip({"off": "Repeat: off", "all": "Repeat: whole playlist", "one": "Repeat: single track"}[m])
        self.b_rep.blockSignals(True)
        self.b_rep.setChecked(m != "off")
        self.b_rep.blockSignals(False)

    def set_repeat(self, mode):
        self.eng.repeat = mode if mode in ("off", "all", "one") else "off"
        self.eng.save()
        self._tint_rep()

    def cycle_repeat(self):
        order = ("off", "all", "one")
        self.set_repeat(order[(order.index(self.eng.repeat) + 1) % 3])

    def add_files(self):
        files, _ = self.win.run_dialog(lambda: QFileDialog.getOpenFileNames(
            self.win, "Add audio", str(LIB_DIR),
            "Audio (*.mp3 *.m4a *.opus *.ogg *.wav *.flac *.aac *.webm)"))
        self.eng.add(files)

    def _rm_sel(self):
        i = self.list.currentRow()
        if i >= 0:
            self.eng.remove(i)

    def _ctx(self, pos):
        it = self.list.itemAt(pos)
        if not it:
            return
        i = self.list.row(it)
        m = QMenu(self)
        a_play = m.addAction(icon("play"), "Play")
        a_rm = m.addAction(icon("trash"), "Remove from queue")
        chosen = self.win.run_dialog(lambda: m.exec(self.list.viewport().mapToGlobal(pos)))
        if chosen is a_play:
            self.eng.play_index(i)
        elif chosen is a_rm:
            self.eng.remove(i)

    def _pos(self, p):
        if not self.seek.isSliderDown():
            self.seek.setValue(p)
        self.time.setText(f"{fmt_time(p)} / {fmt_time(self.eng.player.duration())}")

    # refresh
    def refresh_state(self):
        e = self.eng
        title = elide(e.current_title, 70)
        sub = f"{e.idx + 1} / {len(e.queue)}" if e.current else f"{len(e.queue)} tracks"
        self.track.setText(title)
        self.b_play.setIcon(icon("pause" if e.playing else "play", DARK))
        self.sub.setText(sub)
        self.viz_title.setText(elide(e.current_title, 40))
        self.stage.set_info(title, sub)
        if self._term:
            self.eyebrow.setText(f"\u25b6 NOW PLAYING    {e.idx + 1:02d}/{len(e.queue):02d}" if e.current else "QUEUE EMPTY")
        if e.current != self._shown:
            self._shown = e.current
            pm = get_cover(e.current) if e.current else placeholder()
            cover_sz = self.VINYL_COVER if self._vinyl else self.COVER
            self._vinyl_base_pm = square(pm, cover_sz)
            if self._term:
                self.cover.setPixmap(pixelate(pm, self.COVER))
            elif self._vinyl:
                self.cover.setPixmap(
                    vinyl_pixmap(self._vinyl_base_pm, cover_sz, self._vinyl_angle, e.viz.levels))
            else:
                rp = rounded(square(pm, self.COVER), 12)
                self.cover.setPixmap(rp)
                self.viz_cover.setPixmap(rounded(square(pm, 56), 10))
        self.list.blockSignals(True)
        self.list.setCurrentRow(e.idx if e.current else -1)
        if not e.current:
            self.list.clearSelection()
        self.list.blockSignals(False)

    def _vinyl_tick(self):
        """Spins the small cover-slot record in the Vinyl design - only while actually playing,
        and only while that design is active (the timer itself is started/stopped in apply_design)."""
        if not self._vinyl or not self.eng.playing or self._vinyl_base_pm is None:
            return
        self._vinyl_angle = (self._vinyl_angle + 3) % 360
        self.cover.setPixmap(
            vinyl_pixmap(self._vinyl_base_pm, self.VINYL_COVER, self._vinyl_angle, self.eng.viz.levels))

    def refresh_queue(self):
        e = self.eng
        self._gen += 1
        sb = self.list.verticalScrollBar()
        pos = sb.value()
        self.list.blockSignals(True)
        self.list.clear()
        ph = QIcon(placeholder())
        for p in e.queue:
            self.list.addItem(QListWidgetItem(ph, elide(p.stem, 36)))
        self.list.blockSignals(False)
        sb.setValue(pos)
        self._fill(self._gen, 0)
        self.refresh_state()

    def _fill(self, gen, i):
        if gen != self._gen or i >= self.list.count():
            return
        for j in range(i, min(i + 6, self.list.count())):
            self.list.item(j).setIcon(QIcon(get_cover(self.eng.queue[j])))
        QTimer.singleShot(0, lambda: self._fill(gen, i + 6))


# ------------------------------------------------------------- search page --
class SearchPage(QWidget):
    downloaded = Signal(list)
    notify = Signal(str, str)

    def __init__(self, win):
        super().__init__()
        self.setObjectName("page")
        self.win = win
        self.results, self.jobs, self.cur = [], set(), None
        self.dl = {}
        self._term = False
        self._last_dl_url, self._last_dl_at = None, 0.0

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 10)
        lay.setSpacing(6)

        head = QHBoxLayout(); head.setSpacing(6)
        back = ibtn("back", "Back to player (Esc)", 26, 14, "flat")
        back.clicked.connect(win.show_player)
        t = QLabel("Search & Download"); t.setObjectName("title")
        head.addWidget(back); head.addWidget(t); head.addStretch()
        lay.addLayout(head)

        srow = QHBoxLayout(); srow.setSpacing(6)
        self.slash = QLabel("/"); self.slash.setObjectName("slash"); self.slash.hide()
        self.input = QLineEdit(); self.input.setPlaceholderText("Search or paste a URL…")
        self.input.returnPressed.connect(self.go)
        self.b1 = ibtn("search", "Search"); self.b1.clicked.connect(self.go)
        srow.addWidget(self.slash); srow.addWidget(self.input, 1); srow.addWidget(self.b1)
        lay.addLayout(srow)

        self.status = QLabel(""); self.status.setObjectName("muted")
        lay.addWidget(self.status)

        self.list = QListWidget()
        self.list.setIconSize(QSize(40, 40))
        self.list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.ElideRight)
        # Terminal downloads on a single click; everyone else needs a double-click. Without the
        # self._term guards here, a double-click in Terminal fires BOTH itemClicked (the first
        # click of the pair) AND itemDoubleClicked (the pair itself) -> two download_selected()
        # calls -> the same song queued twice, racing each other for the same output file.
        self.list.itemDoubleClicked.connect(lambda *_: not self._term and self.download_selected())
        self.list.itemClicked.connect(lambda *_: self._term and self.download_selected())
        lay.addWidget(self.list, 1)

        self.bar = QProgressBar(); self.bar.setRange(0, 100); self.bar.hide()
        lay.addWidget(self.bar)

        self.dest = QLabel(""); self.dest.setObjectName("muted")
        lay.addWidget(self.dest)
        win.eng.queue_changed.connect(self._targets)
        self._targets()

        # Where a download/add actually lands - was silently always "Queue, and play it right now"
        # before, with no way to tell or change that. Now it's a visible, always-current choice.
        self.b2 = QPushButton(); self.b2.setObjectName("accent")
        self.b2.setIcon(icon("download", DARK)); self.b2.setIconSize(QSize(16, 16))
        self.b2.setToolTip("Download & play selected (or double-click)")
        self.b2._ico = ("download", "DARK")
        self.b2.setFixedHeight(30); self.b2.setCursor(Qt.PointingHandCursor)
        self.b2.clicked.connect(self.download_selected)
        lay.addWidget(self.b2)
        self._grey_key = None
        self.grey_timer = QTimer(self); self.grey_timer.timeout.connect(self._grey); self.grey_timer.start(150)

    def _grey(self):
        """The download button is grey until there is something to download (the Dock does its own)."""
        if not self.isVisible() or self.win.docked():
            return
        idle = bool(self.dl) or not self.list.count()
        want = f"QPushButton {{ background: {PANEL}; border: 1px solid {BORDER}; }}" if idle else ""
        key = (idle, ACCENT, PANEL, BORDER)
        if key != self._grey_key or self.b2.styleSheet() != want:
            self._grey_key = key
            self.b2.setStyleSheet(want)
            self.b2.setIcon(icon("download", MUTED if idle else DARK))

    def _targets(self):
        self.dest.setText(f"Downloads go to: {elide(self.win.eng.source or 'Queue', 28)}")

    def apply_term(self, term):
        self._term = bool(term)
        self.slash.setVisible(self._term)
        self.b1.setVisible(not self._term)      # Enter already searches; the mockup has no separate button
        self.b2.setVisible(not self._term)       # per-row click downloads instead, like the mockup's "d" button
        if self._term:
            self.input.setPlaceholderText("Search or paste a URL…")
        self._results(self.cur, self.results) if self.cur else None

    def go(self):
        q = self.input.text().strip()
        if not q:
            return
        if " " not in q and q.lower().startswith(("www.", "youtu", "m.youtube", "music.youtube")):
            q = "https://" + q
        if q.lower().startswith(("http://", "https://")):
            self.start_download(q)
            return
        if self.cur:
            self.cur.requestInterruption()
        self.status.setText("Searching…")
        self.list.clear()
        w = SearchWorker(q)
        self.cur = w
        w.done.connect(lambda items, w=w: self._results(w, items))
        w.thumb.connect(lambda i, b, w=w: self._thumb(w, i, b))
        w.failed.connect(lambda m, w=w: w is self.cur and self.status.setText("Search failed: " + elide(m, 60)))
        self._hold(w)
        w.start()

    def _results(self, w, items):
        if w is not self.cur:
            return
        self.results = items
        self.list.clear()
        ph = QIcon(placeholder())
        for r in items:
            if self._term:
                self.list.addItem(QListWidgetItem(ph, f"{elide(r['title'], 36)} \u00b7 {elide(r['channel'], 20)}"))
            else:
                d = r["duration"]
                dur = f"{int(d) // 60}:{int(d) % 60:02d}" if d else "--:--"
                self.list.addItem(QListWidgetItem(ph, f"{elide(r['title'], 40)}\n{elide(r['channel'], 24)} · {dur}"))
        if items and self.win.docked():
            self.list.setCurrentRow(0)
            self.status.setText(f"{len(items)} results from {'YouTube Music' if USE_YT_MUSIC else 'YouTube'}")
            return
        tail = "tap a result to download" if self._term else "double-click to download"
        self.status.setText(f"{len(items)} results ({'YT Music' if USE_YT_MUSIC else 'YouTube'}) - {tail}" if items else "No results")

    def _thumb(self, w, i, data):
        if w is not self.cur or i >= self.list.count():
            return
        pm = QPixmap()
        if pm.loadFromData(data):
            self.list.item(i).setIcon(QIcon(rounded(square(pm, 96), 8)))

    def download_selected(self):
        row = self.list.currentRow()
        if row < 0 or row >= len(self.results):
            self.status.setText("Select a result first")
            return
        self.start_download(self.results[row]["url"])

    def start_download(self, url):
        now = time.monotonic()
        if url == self._last_dl_url and now - self._last_dl_at < 1.5:
            return  # same song requested again within 1.5s - a duplicate click/signal, not a new request
        self._last_dl_url, self._last_dl_at = url, now
        if any(w.url == url for w in self.dl):
            return  # already downloading this exact song - don't queue a racing duplicate
        w = DownloadWorker(url)
        w.playlist = self.win.eng.source             # None means your queue
        self.dl[w] = 0
        self._update_dl_ui()
        w.progress.connect(lambda v, w=w: (self.dl.__setitem__(w, v), self._update_dl_ui()))
        w.done.connect(lambda paths, w=w: self._dl_done(w, paths))
        w.failed.connect(lambda msg, w=w: self._dl_fail(w, msg))
        self._hold(w)
        w.start()

    def _deliver(self, name, paths):
        """Put a finished download in the list that was playing, never twice in the same list."""
        e = self.win.eng
        if name not in e.playlists:
            name = None
        here = {os.path.normcase(p) for p in (e.playlists[name] if name else map(str, e.mine))}
        new = [p for p in paths if os.path.normcase(str(p)) not in here]
        if not new:
            self.status.setText(f"Already in {elide(name or 'Queue', 28)}")
        elif name:
            e.pl_add(name, new)
            if e.source == name and Path(new[0]) in e.queue:
                e.play_index(e.queue.index(Path(new[0])))
        elif e.source is None:
            self.downloaded.emit(new)                    # add to the queue and play
        else:
            e.add(new)                                   # you switched lists meanwhile: don't interrupt

    def _update_dl_ui(self):
        if not self.dl:
            if self.win.docked():
                self.bar.setValue(0)
            else:
                self.bar.hide()
            return
        self.bar.show()
        self.bar.setValue(int(sum(self.dl.values()) / len(self.dl)))
        pct = int(sum(self.dl.values()) / len(self.dl))
        many = f" ({len(self.dl)} songs)" if len(self.dl) > 1 else ""
        self.status.setText(f"Downloading… {pct}%{many}")

    def _dl_done(self, w, paths):
        self.dl.pop(w, None)
        self._update_dl_ui()
        if not self.dl:
            self.status.setText("Done: " + elide(Path(paths[0]).stem, 40))
        self.notify.emit("Download complete", Path(paths[0]).stem + (f" (+{len(paths) - 1})" if len(paths) > 1 else ""))
        self._deliver(w.playlist, paths)

    def _dl_fail(self, w, msg):
        self.dl.pop(w, None)
        self._update_dl_ui()
        if not self.dl:
            self.status.setText("Download failed")
        self.notify.emit("Download failed", elide(msg, 120))

    def _hold(self, w):
        self.jobs.add(w)
        w.finished.connect(lambda: self.jobs.discard(w))

    def shutdown(self):
        for w in list(self.jobs):
            w.requestInterruption()
        for w in list(self.jobs):
            if not w.wait(1500):
                w.terminate()
                w.wait(500)


class QueuePage(QWidget):
    """A standalone queue tab - same data as PlayerPage's inline list, shown full-size."""

    def __init__(self, eng, win):
        super().__init__()
        self.setObjectName("page")
        self.eng, self.win = eng, win
        self._gen, self._term = 0, False
        self.view, self.paths = None, []          # view: None = pills, "" = queue, else a playlist name
        self.picking, self.doomed, self._armed = False, None, False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 10)
        lay.setSpacing(6)

        head = QHBoxLayout(); head.setSpacing(6)
        self.count = QLabel(""); self.count.setObjectName("muted")
        self.shuf = QLabel(""); self.shuf.setObjectName("muted")
        self.b_add = ibtn("plus", "Add files", 24, 13); self.b_add.hide()
        self.b_add.clicked.connect(self._add_files)
        self.b_clr = ibtn("trash", "Remove selected song", 24, 13); self.b_clr.hide()
        self.b_clr.clicked.connect(self._rm_sel)
        self.b_back = ibtn("back", "Back (Esc)", 24, 13, "flat")
        self.b_back.clicked.connect(lambda: self.go(None))
        self.b_play = ibtn("play", "Play this playlist", 24, 13)
        self.b_play.clicked.connect(self._play_all)
        self.b_del = ibtn("trash", "Delete (asks for a second click)", 24, 13)
        self.b_del.clicked.connect(self._delete)
        self.b_new = ibtn("plus", "New playlist", 24, 13)
        self.b_new.clicked.connect(self._new)
        head.addWidget(self.b_back); head.addWidget(self.count); head.addStretch(); head.addWidget(self.shuf)
        head.addWidget(self.b_play); head.addWidget(self.b_del); head.addWidget(self.b_new)
        head.addWidget(self.b_add); head.addWidget(self.b_clr)
        lay.addLayout(head)

        self.list = QListWidget()
        self.list.setIconSize(QSize(32, 32))
        self.list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.itemClicked.connect(self._clicked)
        self.name = QLineEdit(); self.name.setPlaceholderText("Playlist name, then Enter"); self.name.hide()
        self.name.returnPressed.connect(self._create)
        self.name.installEventFilter(self)
        lay.addWidget(self.name)
        self.home = QListWidget()
        self.home.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.home.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.home.itemClicked.connect(self._pill)
        self.home.setContextMenuPolicy(Qt.CustomContextMenu)
        self.home.customContextMenuRequested.connect(self._pill_menu)
        lay.addWidget(self.home, 1)
        self.empty = QLabel(); self.empty.setAlignment(Qt.AlignCenter); self.empty.setWordWrap(True)
        self.empty.hide()
        lay.addWidget(self.empty, 1)
        self.plain_rows = (self.list.itemDelegate(), self.home.itemDelegate())
        self.row_look, self.pill_look = QueueRows(self, self.list), PillRows(self, self.home)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._ctx)
        lay.addWidget(self.list, 1)

        eng.queue_changed.connect(self.refresh)
        eng.state_changed.connect(self._mark_current)

    def go(self, view):
        """Switch between the pill screen and one full list, with the usual page transition."""
        win, shown = self.win, self.isVisible() and not self.win.docked()
        if shown:
            win._snapshot()
            if win._old:
                win._old = (win._old[0], 0 if view is not None else 2, None)
        self.view = view
        self.picking, self.doomed, self._armed = False, None, False
        self.name.hide()
        self.list.verticalScrollBar().setValue(0)
        self.refresh()
        if shown:
            win._place()

    def _clicked(self, it):
        row = self.list.row(it)
        if self.view:
            self.eng.pl_play(self.view, row)
        else:
            self.eng.play_queue(row)

    def _new(self):
        self.name.clear(); self.name.show()
        self.refresh()
        self.window().activateWindow(); self.name.setFocus()

    def _create(self):
        n = self.name.text().strip()[:40]
        self.name.hide()
        if n:
            self.eng.pl_add(n, [])
        self.refresh()

    def eventFilter(self, obj, e):
        if obj is self.name and e.type() == QEvent.KeyPress and e.key() == Qt.Key_Escape:
            self.name.hide()
            self.refresh()
            return True
        return False

    def _play_all(self):
        if self.view:
            self.eng.pl_play(self.view)
        elif self.eng.mine:
            self.eng.play_queue(0)

    def _delete(self):
        if self.view is None:                           # pill screen: the bin starts or cancels "pick one"
            self.picking, self.doomed = not self.picking, None
            return self.refresh()
        if not self._armed:                             # no popup: a second click confirms
            self._armed = True
            self.count.setText("Click the bin again to " + ("delete" if self.view else "clear the queue"))
            QTimer.singleShot(2500, self._disarm)
            return
        self._armed = False
        if self.view:
            self._drop(self.view)
        else:
            self.eng.clear()

    def _disarm(self):
        self._armed = False
        self.refresh()

    def _drop(self, name):
        self.eng.playlists.pop(name, None)             # the song files stay on disk
        self.eng.save()
        self.picking, self.doomed = False, None
        if self.view == name:
            self.go(None)
        else:
            self.refresh()

    def _pill(self, it):
        key = it.data(Qt.UserRole)
        if not self.picking:
            self.go(key)
        elif key:                                      # the Queue pill can't be deleted
            if self.doomed == key:
                self._drop(key)
            else:
                self.doomed = key
                self.refresh()

    def _pill_menu(self, pos):
        it = self.home.itemAt(pos)
        if not it or not it.data(Qt.UserRole):
            return
        name = it.data(Qt.UserRole)
        m = QMenu(self)
        a_play = m.addAction(icon("play"), "Play")
        a_rm = m.addAction(icon("trash"), "Delete playlist")
        chosen = self.win.run_dialog(lambda: m.exec(self.home.viewport().mapToGlobal(pos)))
        if chosen is a_play:
            self.eng.pl_play(name)
        elif chosen is a_rm:
            self._drop(name)

    def _ctx(self, pos):
        it = self.list.itemAt(pos)
        if not it:
            return
        i = self.list.row(it)
        path = self.paths[i]
        m = QMenu(self)
        a_play = m.addAction(icon("play"), "Play")
        sub = m.addMenu(icon("plus"), "Add to")
        targets = {}
        if self.view:
            targets[sub.addAction("Queue")] = None
        targets.update({sub.addAction(n): n for n in self.eng.playlists if n != self.view})
        sub.setEnabled(bool(targets))
        a_rm = m.addAction(icon("trash"), "Remove from playlist" if self.view else "Remove from queue")
        chosen = self.win.run_dialog(lambda: m.exec(self.list.viewport().mapToGlobal(pos)))
        if chosen is a_play:
            self._clicked(it)
        elif chosen in targets:
            if targets[chosen] is None:
                self.eng.add([path])
            else:
                self.eng.pl_add(targets[chosen], [path])
        elif chosen is a_rm:
            if self.view:
                self.eng.playlists[self.view].remove(str(path))
                self.eng.save(); self.refresh()
            else:
                self.eng.remove_mine(i)

    def _add_files(self):
        files, _ = self.win.run_dialog(lambda: QFileDialog.getOpenFileNames(
            self.win, "Add audio", str(LIB_DIR),
            "Audio (*.mp3 *.m4a *.opus *.ogg *.wav *.flac *.aac *.webm)"))
        self.eng.add(files)

    def _rm_sel(self):
        i = self.list.currentRow()
        if i >= 0:
            self.eng.remove_mine(i)

    def apply_term(self, term):
        self._term = bool(term)
        self.list.setItemDelegate(self.plain_rows[0] if self._term else self.row_look)
        self.home.setItemDelegate(self.plain_rows[1] if self._term else self.pill_look)
        self.b_play._ico = ("play", "TEXT" if self._term else "DARK")
        self.refresh()

    def _playing_here(self):
        """Is the list on screen the one the music is coming from?"""
        e = self.eng
        return (self.view == "" and e.saved is None) or (bool(self.view) and self.view == e.source)

    def _mark_current(self):
        self.list.blockSignals(True)
        on = self._playing_here() and self.eng.current
        self.list.setCurrentRow(self.eng.idx if on else -1)
        if not on:
            self.list.clearSelection()
        self.list.blockSignals(False)

    def refresh(self):
        e = self.eng
        self._gen += 1
        if self.view and self.view not in e.playlists:
            self.view = None
        home, queue = self.view is None, self.view == ""
        self.paths = e.pl_songs(self.view) if self.view else list(e.mine)
        n = len(self.paths)
        tracks = f"{n} track{'s' if n != 1 else ''}"
        self.count.setText(("Tap a playlist to delete" if self.picking else "Your music") if home else f"Up next \u00b7 {tracks}" if queue
                           else f"{elide(self.view, 20)} \u00b7 {tracks}")
        self.shuf.setText(f"Shuffle {'on' if e.shuffle else 'off'}")
        self.shuf.setVisible(False)                  # shuffle lives with the player controls
        self.b_back.setVisible(not home)
        self.b_new.setVisible(home)
        self.b_play.setVisible(not home)
        self.b_del.setVisible(not home or bool(e.playlists))
        self.b_add.setVisible(queue and self._term)
        self.b_clr.setVisible(False)                 # the header bin replaces it
        self.home.setVisible(home)
        self.list.setVisible(not home)
        self.home.clear()
        pills = [("", f"Queue   \u00b7 {len(e.mine)}")]
        pills += [(name, (f"Tap again to delete {elide(name, 22)}" if name == self.doomed else
                   f"\u2605  {elide(name, 26)}   \u00b7 {len(e.pl_songs(name))}" + ("   \u25b6" if name == e.source else ""))) for name in e.playlists]
        for key, label in pills:
            it = QListWidgetItem(label)
            it.setData(Qt.UserRole, key)
            it.setSizeHint(QSize(0, 38))
            self.home.addItem(it)
        if not self._term:
            self._dress(home, queue, n)
        else:
            self.empty.hide()
        sb = self.list.verticalScrollBar()
        pos = sb.value()
        self.list.blockSignals(True)
        self.list.clear()
        ph = QIcon(placeholder())
        for i, p in enumerate(self.paths):
            now = self._playing_here() and i == e.idx
            mark = "\u25b6 " if now else (f"{i + 1:02d} " if self._term else "")
            self.list.addItem(QListWidgetItem(ph, f"{mark}{elide(p.stem, 62 if self.win.docked() else 34)}"))
        self.list.blockSignals(False)
        sb.setValue(pos)
        self._mark_current()
        self._fill(self._gen, 0)

    def _dress(self, home, queue, n):
        """Header, buttons and empty states as designed."""
        e = self.eng
        panel, line, text, muted = page_colors(self)
        if home:
            title = ("Tap a playlist to delete" if self.picking else "Your music")
            self.count.setText(f"<span style='font-size:14px; font-weight:700; color:{RED if self.picking else text}'>"
                               f"{title}</span>")
        elif not self._armed:
            name = "Queue" if queue else elide(self.view, 18).replace("&", "&amp;").replace("<", "&lt;")
            self.count.setText(f"<span style='font-size:14px; font-weight:700; color:{text}'>{name}</span>"
                               f"<span style='color:{muted}'>&nbsp; \u00b7 {n}</span>")

        def button(b, name, colour, fill, edge, on=True):
            b.setEnabled(on)
            b.setStyleSheet(f"QPushButton {{ background: {fill}; border: 1px solid {edge}; border-radius: 9px; }}")
            b.setIcon(icon(name, colour if on else "#555555"))

        button(self.b_play, "play", DARK, ACCENT if n else panel, ACCENT if n else line, bool(n))
        button(self.b_del, "trash", RED if self.picking else text, panel, RED if self.picking else line,
               not home or bool(e.playlists))
        naming = not self.name.isHidden()
        button(self.b_new, "plus", ACCENT if naming else text, panel, ACCENT if naming else line)
        if home:
            self.b_del.setVisible(True)
        bare = (home and not e.playlists) or (not home and not n)
        self.home.setMaximumHeight(45 if home and not e.playlists else 16777215)
        self.list.setVisible(not home and bool(n))
        self.empty.setVisible(bare)
        if bare:
            head, hint = (("No playlists yet", "Tap + to create your first playlist") if home else
                          ("The queue is empty" if queue else "This playlist is empty",
                           "Add songs from Search &amp; Download"))
            self.empty.setStyleSheet(f"border: 1px dashed {line}; border-radius: 10px;")
            self.empty.setText(f"<div style='font-size:13px; font-weight:700; color:{text}'>{head}</div>"
                               f"<div style='color:{muted}'>{hint}</div>")

    def _fill(self, gen, i):
        if gen != self._gen or i >= self.list.count():
            return
        for j in range(i, min(i + 6, self.list.count())):
            self.list.item(j).setIcon(QIcon(get_cover(self.paths[j])))
        QTimer.singleShot(0, lambda: self._fill(gen, i + 6))


# ------------------------------------------------------------------ window --
class MetricsPage(QWidget):
    """Listening stats, as a page in the same window/stack instead of a separate popup dialog."""

    def __init__(self, eng, win):
        super().__init__()
        self.setObjectName("page")
        self.eng, self.win = eng, win
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 10)
        lay.setSpacing(6)

        head = QHBoxLayout(); head.setSpacing(6)
        b_back = ibtn("back", "Back", 24, 13)
        b_back.clicked.connect(self.win.show_player)
        title = QLabel("Listening metrics (beta)"); title.setObjectName("muted")
        head.addWidget(b_back); head.addWidget(title); head.addStretch()
        lay.addLayout(head)

        self.stats_box = QVBoxLayout(); self.stats_box.setSpacing(4)
        lay.addLayout(self.stats_box)
        lay.addSpacing(6)
        top_label = QLabel("Most played"); top_label.setObjectName("muted")
        lay.addWidget(top_label)
        self.top_box = QVBoxLayout(); self.top_box.setSpacing(3)
        lay.addLayout(self.top_box)
        lay.addStretch()

    def _clear(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            if item.widget() is not None:
                item.widget().hide(); item.widget().deleteLater()
            elif item.layout() is not None:               # each stat row is a nested layout
                self._clear(item.layout()); item.layout().deleteLater()

    def refresh(self):
        e = self.eng
        self._clear(self.stats_box)
        self._clear(self.top_box)

        secs = int(e.listen_seconds)
        h, m = secs // 3600, (secs % 3600) // 60
        total_time = f"{h}h {m}m" if h else f"{m}m" if m else f"{secs}s"
        total_plays = sum(e.play_counts.values())
        tracked = len(e.play_counts)
        for label, value in (("Total listening time", total_time),
                              ("Total plays", str(total_plays)),
                              ("Tracks played at least once", str(tracked))):
            row = QHBoxLayout()
            l1 = QLabel(label); l1.setObjectName("muted")
            l2 = QLabel(value); l2.setStyleSheet("font-weight: 700;")
            row.addWidget(l1); row.addStretch(); row.addWidget(l2)
            self.stats_box.addLayout(row)

        ranked = sorted(e.play_counts.items(), key=lambda kv: kv[1], reverse=True)[:8]
        if not ranked:
            none = QLabel("Nothing played yet"); none.setObjectName("muted")
            self.top_box.addWidget(none)
        for path_str, count in ranked:
            row = QHBoxLayout()
            name = QLabel(elide(Path(path_str).stem, 36))
            n = QLabel(f"\u00d7{count}"); n.setObjectName("muted")
            row.addWidget(name); row.addStretch(); row.addWidget(n)
            self.top_box.addLayout(row)


_durations = {}


def track_length(path):
    """'3:45' for a local file, or '' when it can't be read."""
    if path not in _durations:
        try:
            import mutagen
            secs = int(mutagen.File(path).info.length)
            _durations[path] = f"{secs // 60}:{secs % 60:02d}"
        except Exception:
            _durations[path] = ""
    return _durations[path]


def page_colors(page):
    """The Dock is black under every colour theme; the corner window follows the theme."""
    if page.win.docked():
        return "#111111", "#262626", "#f2f2f2", "#a8a8a8"
    return PANEL, BORDER, TEXT, MUTED


RED = "#ef4444"


def _font(px, bold=False):
    f = QFont("Segoe UI"); f.setPixelSize(px); f.setBold(bold)
    return f


class CardDelegate(QStyledItemDelegate):
    def __init__(self, page, view):
        super().__init__(view)
        self.page, self.eng = page, page.eng

    def card(self, p, rect, radius, border, opt):
        panel, line, _, _ = page_colors(self.page)
        if border == line and opt.state & QStyle.State_MouseOver:
            border = "#4a4a4a"
        p.setPen(QPen(QColor(border), 1)); p.setBrush(QColor(panel))
        p.drawRoundedRect(rect, radius, radius)


class QueueRows(CardDelegate):
    """Song rows: cover, title, length; the playing one in accent."""
    def paint(self, p, opt, index):
        page, i = self.page, index.row()
        if i >= len(page.paths):
            return
        _, line, text, muted = page_colors(page)
        on = page._playing_here() and i == self.eng.idx
        r = QRectF(opt.rect).adjusted(0.5, 0.5, -3.5, -3.5)
        p.save(); p.setRenderHint(QPainter.Antialiasing)
        self.card(p, r, 9, ACCENT if on else line, opt)
        art = index.data(Qt.DecorationRole)
        if art is not None:
            art.paint(p, QRect(int(r.left()) + 5, int(r.top()) + 4, 32, 32))
        p.setFont(_font(11)); p.setPen(QColor(ACCENT if on else muted))
        p.drawText(r.adjusted(0, 0, -10, 0), Qt.AlignRight | Qt.AlignVCenter, track_length(page.paths[i]))
        p.setFont(_font(12, on)); p.setPen(QColor(ACCENT if on else text))
        area = r.adjusted(46, 0, -48, 0)
        title = p.fontMetrics().elidedText(page.paths[i].stem, Qt.ElideRight, int(area.width()))
        p.drawText(area, Qt.AlignLeft | Qt.AlignVCenter, title)
        p.restore()

    def sizeHint(self, opt, index):
        return QSize(0, 44)


class PillRows(CardDelegate):
    """The pill screen: Queue and one pill per playlist."""
    def paint(self, p, opt, index):
        page, key = self.page, index.data(Qt.UserRole)
        _, line, text, muted = page_colors(page)
        queue = key == ""
        playing = not queue and key == self.eng.source
        doomed = page.picking and key == page.doomed and not queue
        r = QRectF(opt.rect).adjusted(0.5, 0.5, -3.5, -5.5)
        p.save(); p.setRenderHint(QPainter.Antialiasing)
        if page.picking and queue:
            p.setOpacity(0.4)                        # the queue can't be deleted
        self.card(p, r, r.height() / 2, RED if doomed else ACCENT if playing else line, opt)
        right = r.adjusted(0, 0, -16, 0)
        if doomed:
            p.setFont(_font(12, True)); p.setPen(QColor(RED))
            label = p.fontMetrics().elidedText(f"Tap again to delete {key}", Qt.ElideRight, int(r.width()) - 60)
            p.drawText(r.adjusted(16, 0, 0, 0), Qt.AlignVCenter, label)
            icon("trash", RED).paint(p, QRect(int(right.right()) - 14, int(r.center().y()) - 7, 14, 14))
        else:
            x = r.left() + 16
            if not queue:
                p.setFont(_font(12)); p.setPen(QColor(ACCENT if playing else text))
                p.drawText(QRectF(x, r.top(), 16, r.height()), Qt.AlignVCenter, "\u2605")
                x += 22
            count = len(self.eng.mine) if queue else len(self.eng.pl_songs(key))
            p.setFont(_font(13, True)); p.setPen(QColor(text))
            name = p.fontMetrics().elidedText("Queue" if queue else key, Qt.ElideRight, int(r.width()) - 130)
            p.drawText(QRectF(x, r.top(), r.width(), r.height()), Qt.AlignVCenter, name)
            x += p.fontMetrics().horizontalAdvance(name) + 8
            p.setFont(_font(11)); p.setPen(QColor(muted))
            p.drawText(QRectF(x, r.top(), 80, r.height()), Qt.AlignVCenter, f"\u00b7 {count}")
            p.setFont(_font(11 if playing else 16)); p.setPen(QColor(ACCENT if playing else muted))
            p.drawText(right, Qt.AlignRight | Qt.AlignVCenter, "\u25b6" if playing else "\u203a")
        p.restore()

    def sizeHint(self, opt, index):
        return QSize(0, 43)


class SearchStates(QWidget):
    """Sits over the dock's result list: empty hint, spinner, failure text; also dims the download button."""
    def __init__(self, page):
        super().__init__(page.list.viewport())
        self.page, self.angle, self.idle = page, 0, None
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.timer = QTimer(self); self.timer.timeout.connect(self.tick); self.timer.start(40)
        self.show()

    def searching(self):
        return self.page.cur is not None and self.page.cur.isRunning() and not self.page.list.count()

    def tick(self):
        pg = self.page
        if not pg.isVisible():
            return
        self.resize(pg.list.viewport().size())
        self.angle = (self.angle + 12) % 360
        idle = bool(pg.dl) or not pg.list.count()
        if idle != self.idle:
            self.idle = idle
            pg.b2.setStyleSheet("QPushButton { background: #0a0a0a; border: 1px solid #262626; }" if idle else "")
            pg.b2.setIcon(icon("download", "#a8a8a8" if idle else DARK))
        pg.status.setStyleSheet(f"color: {ACCENT};" if pg.dl else "")
        self.update()

    def paintEvent(self, e):
        pg = self.page
        if pg.list.count():
            return
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        f = QFont("Segoe UI"); f.setPixelSize(12); p.setFont(f); p.setPen(QColor("#a8a8a8"))
        if self.searching():
            ring = QRectF(self.width() / 2 - 9, self.height() / 2 - 24, 18, 18)
            p.setPen(QPen(QColor("#262626"), 2)); p.drawEllipse(ring)
            p.setPen(QPen(QColor(ACCENT), 2)); p.drawArc(ring, -self.angle * 16, 100 * 16)
            p.setPen(QColor("#a8a8a8"))
            p.drawText(self.rect().adjusted(0, 28, 0, 28), Qt.AlignCenter, "Searching…")
        else:
            status = pg.status.text()
            failed = status.startswith(("No results", "Search failed"))
            p.drawText(self.rect(), Qt.AlignCenter,
                       status if failed else "Type a song name or paste a YouTube Music link")


class ColorWheel(QWidget):
    """Hue around the circle, saturation from the centre out. Click or drag to pick."""
    picked = Signal(int, int)

    def __init__(self):
        super().__init__()
        self.setFixedSize(150, 150); self.setCursor(Qt.CrossCursor)
        self.h, self.s, self.v = 0, 0, 255

    def set_hsv(self, h, sat, v):
        self.h, self.s, self.v = h, sat, v
        self.update()

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        c, r = QPointF(75, 75), 70.0
        hues = QConicalGradient(c, 0)
        for i in range(7):
            hues.setColorAt(i / 6, QColor.fromHsv(i * 60 % 360, 255, self.v))
        p.setPen(Qt.NoPen); p.setBrush(hues); p.drawEllipse(c, r, r)
        white = QRadialGradient(c, r)
        white.setColorAt(0, QColor(self.v, self.v, self.v, 255)); white.setColorAt(1, QColor(self.v, self.v, self.v, 0))
        p.setBrush(white); p.drawEllipse(c, r, r)
        a, d = math.radians(self.h), r * self.s / 255
        p.setBrush(Qt.NoBrush); p.setPen(QPen(QColor("#ffffff" if self.v < 170 else "#000000"), 2))
        p.drawEllipse(QPointF(75 + d * math.cos(a), 75 - d * math.sin(a)), 6, 6)

    def mousePressEvent(self, e):
        dx, dy = e.position().x() - 75, 75 - e.position().y()
        self.h = int(math.degrees(math.atan2(dy, dx))) % 360
        self.s = int(min(1.0, math.hypot(dx, dy) / 70) * 255)
        self.update(); self.picked.emit(self.h, self.s)

    mouseMoveEvent = mousePressEvent


class WheelScroll(QObject):
    """One notch moves a list by a short smooth step: wheel down goes down the list."""
    def __init__(self, view):
        super().__init__(view)
        self.bar, self.target = view.verticalScrollBar(), 0
        self.anim = QPropertyAnimation(self.bar, b"value", self)
        self.anim.setDuration(160); self.anim.setEasingCurve(QEasingCurve.OutCubic)
        view.viewport().installEventFilter(self)

    def eventFilter(self, obj, e):
        if e.type() != QEvent.Wheel:
            return False
        running = self.anim.state() == QPropertyAnimation.Running
        start = self.target if running else self.bar.value()
        self.target = max(self.bar.minimum(), min(self.bar.maximum(), start - int(e.angleDelta().y() * 0.4)))
        self.anim.stop()
        self.anim.setStartValue(self.bar.value()); self.anim.setEndValue(self.target); self.anim.start()
        return True


class PageMorph(QWidget):
    """One continuous move between two pictures of the window: the old page drifts away as the new
    one glides in from the other side, while the height eases from one to the other."""

    def __init__(self, win, old, new, direction, bottom):
        super().__init__(win)
        self.old, self.new, self.dir, self.bottom = old, new, direction, bottom
        self.h0, self.h1 = old.height() / old.devicePixelRatio(), new.height() / new.devicePixelRatio()
        self.h, self.t = self.h0, 0.0
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setGeometry(0, 0, win.width(), int(max(self.h0, self.h1)))
        self.anim = QVariantAnimation(self)
        self.anim.setStartValue(0.0); self.anim.setEndValue(1.0); self.anim.setDuration(420)
        self.anim.setEasingCurve(QEasingCurve.OutQuint)          # quick to respond, long soft landing
        self.anim.valueChanged.connect(self.step)
        self.anim.finished.connect(win._morph_done)

    def top(self, h):
        return self.height() - h if self.bottom else 0.0

    def step(self, value):
        self.t = float(value)
        self.h = self.h0 + (self.h1 - self.h0) * self.t
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, self.top(self.h), self.width(), self.h), 7, 7)
        self.window().setMask(QRegion(path.toFillPolygon().toPolygon()))
        self.update()

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); p.setRenderHint(QPainter.SmoothPixmapTransform)
        frame = QRectF(0.5, self.top(self.h) + 0.5, self.width() - 1, self.h - 1)
        p.fillRect(self.rect(), QColor(BG))
        p.setClipRect(frame.adjusted(1, 1, -1, -1))
        p.setOpacity(max(0.0, 1.0 - self.t * 1.6))
        p.drawPixmap(QPointF(-self.dir * 28 * self.t, self.top(self.h0)), self.old)
        p.setOpacity(min(1.0, self.t * 1.25))
        p.drawPixmap(QPointF(self.dir * 28 * (1 - self.t), self.top(self.h1)), self.new)
        p.setClipping(False); p.setOpacity(1.0)
        p.setPen(QPen(QColor(BORDER), 1)); p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(frame, 7, 7)


class DockBar(QWidget):
    """The "Dock" design: a small black tab hanging from the top centre of the screen that opens
    into a mini player on hover.

    The widget itself never resizes. Only the painted shape animates inside it (with a mask so the
    empty area stays click-through), so there is no window-resize jitter. Everything is painted by
    hand, which keeps the edges anti-aliased and lets the contents cross-fade with the shape."""

    SMALL, BIG = (190.0, 30.0), (600.0, 200.0)
    EXTRA = {"queue": 226.0, "search": 266.0}   # how far the dock grows below the mini player

    def __init__(self, eng, win):
        # no WindowDoesNotAcceptFocus: the search box inside the dock has to accept typing
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)   # only the area outside the shape
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setMouseTracking(True)
        self.eng, self.win = eng, win
        self.setFixedSize(int(self.BIG[0]), int(self.BIG[1] + max(self.EXTRA.values())))
        self._t, self._hover, self._covers = 0.0, None, {}
        self._x, self.page, self.pinned, self.last_closed = 0.0, "player", False, 0.0
        self._ly, self._ly_key, self._fs = 0.0, None, False
        self._range = [(1.0, 0.0)] * 4
        self.fs_timer = QTimer(self); self.fs_timer.timeout.connect(self._check_fullscreen)
        self.fs_timer.start(1000)
        self.pstack = QStackedWidget(self); self.pstack.setObjectName("dockpanel"); self.pstack.hide()
        self.grow = QVariantAnimation(self)
        self.grow.valueChanged.connect(self._step_extra)
        self.anim = QVariantAnimation(self)
        self.anim.valueChanged.connect(self._step)
        self.leave_timer = QTimer(self); self.leave_timer.setSingleShot(True)
        self.leave_timer.setInterval(280)                      # forgives a brief slip off the edge
        self.leave_timer.timeout.connect(self._left)
        self.clock = QTimer(self); self.clock.setInterval(100); self.clock.timeout.connect(self.update)
        eng.state_changed.connect(self.update)
        eng.queue_changed.connect(self.update)
        eng.viz.tick.connect(lambda: self.isVisible() and self.update())
        self._step(0.0)

    # ----- shape and animation
    def shape(self):
        w = self.SMALL[0] + (self.BIG[0] - self.SMALL[0]) * self._t
        h = self.SMALL[1] + (self.BIG[1] - self.SMALL[1]) * self._t + self._x
        return QRectF((self.width() - w) / 2, 0, w, h)

    def _path(self, r):
        """Flat against the screen edge, rounded underneath."""
        rad = 14 + 8 * self._t
        path = QPainterPath()
        path.addRoundedRect(r.adjusted(0, -rad, 0, 0), rad, rad)
        clip = QPainterPath(); clip.addRect(r)
        return path.intersected(clip)

    def _step(self, value):
        self._t = float(value)
        # a little roomier than the painted shape, so the mask never clips its smooth edge
        area = self.shape().adjusted(-2, 0, 2, 2)
        self.setMask(QRegion(self._path(area).toFillPolygon().toPolygon()))
        if self._x < 2 and self.page == "player":
            self.pstack.hide()
        self.update()

    def _step_extra(self, value):
        self._x = float(value)
        self._step(self._t)

    def _grow(self, end):
        start = self._x
        self.grow.stop()
        if abs(end - start) < 0.5:
            self._step_extra(end)
            return
        self.grow.setStartValue(start); self.grow.setEndValue(float(end))
        self.grow.setDuration(int(220 + 200 * min(1.0, abs(end - start) / 260)))
        self.grow.setEasingCurve(QEasingCurve.OutCubic)
        self.grow.start()

    # ----- what is open
    def adopt(self, queue, search):
        """Borrow the real Queue and Search pages, so there is only one of each."""
        self.queue_page, self.search_page = queue, search
        for pg in (queue, search):
            self.pstack.addWidget(pg)
        search.input.installEventFilter(self)
        search.list.installEventFilter(self)
        self.states = SearchStates(search)
        search.bar.show()
        queue.refresh()
        self.restyle()

    def release(self, stack):
        if self.pstack.count() == 0:
            return
        self.close_now()
        sp = self.search_page
        self.states.hide(); self.states.timer.stop(); self.states.deleteLater()
        sp.b2.setStyleSheet(""); sp.status.setStyleSheet("")
        sp.bar.setVisible(bool(sp.dl))
        self.search_page.input.removeEventFilter(self)
        self.search_page.list.removeEventFilter(self)
        for pg in (self.queue_page, self.search_page):
            self.pstack.removeWidget(pg)
            stack.addWidget(pg)
            for b in pg.findChildren(QPushButton):
                if getattr(b, "_ico", None):
                    b.setIcon(icon(b._ico[0], globals()[b._ico[1]]))

    def restyle(self):
        """The dock is black under every colour theme, so its pages need light text even under White."""
        self.pstack.setStyleSheet(f"""
            QStackedWidget#dockpanel, QWidget#page {{ background: #000000; }}
            QWidget {{ color: #f2f2f2; }}
            QLabel#muted {{ color: #a8a8a8; }}
            QLineEdit {{ background: #111111; border: 1px solid #262626; }}
            QLineEdit:focus {{ border: 1px solid {ACCENT}; }}
            QListWidget {{ background: #000000; }}
            QListWidget::item {{ background: #111111; }}
            QListWidget::item:hover {{ border: 1px solid #333333; }}
            QListWidget::item:selected {{ background: #111111; border: 1px solid {ACCENT}; color: #f2f2f2; }}
            QPushButton {{ background: #111111; border: 1px solid #262626; }}
            QPushButton:hover {{ border: 1px solid {ACCENT}; }}
            QPushButton#flat {{ background: transparent; border: none; }}
            QPushButton#flat:hover {{ background: #1c1c1c; }}
            QPushButton#accent {{ background: {ACCENT}; border: none; color: {DARK}; }}
            QPushButton#accent:hover {{ background: {ACCENT_HI}; }}
            QScrollBar::handle:vertical {{ background: #333333; }}
            QProgressBar {{ background: #111111; color: transparent; }}""")
        for b in self.pstack.findChildren(QPushButton):
            ico = getattr(b, "_ico", None)
            if ico and ico[1] != "DARK":
                b.setIcon(icon(ico[0], "#f2f2f2"))
        self.update()

    def open_page(self, page, pin=True):
        """page: "player", "queue" or "search". Grows or shrinks smoothly from whatever is showing."""
        self.leave_timer.stop()
        self.page = page
        self.pinned = self.pinned or pin
        if not self.isVisible():
            self.show()
        extra = self.EXTRA.get(page, 0.0)
        if extra:
            pg = {"queue": self.queue_page, "search": self.search_page}[page]
            if page == "queue":
                pg.view, pg.picking = None, False
                pg.refresh()
            self.pstack.setCurrentWidget(pg)
            self.pstack.setGeometry(10, int(self.BIG[1]) - 4, int(self.BIG[0]) - 20, int(extra) - 4)
            self.pstack.show()
        self._animate(1.0)
        self._grow(extra)
        if pin:
            self.raise_(); self.activateWindow()
            if page == "search":
                pg.input.setFocus(); pg.input.selectAll()
            else:
                self.setFocus()
                if page == "queue" and self.eng.current:
                    pg.list.scrollToItem(pg.list.item(self.eng.idx), QAbstractItemView.PositionAtCenter)

    def _check_fullscreen(self):
        """Windows only: step aside for games, full-screen video and presentations."""
        if sys.platform != "win32":
            return
        state = ctypes.c_int(0)
        ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state))
        full = state.value in (2, 3, 4)
        if full and self.isVisible() and not self.pinned:
            self._fs = True; self.hide()
        elif self._fs and not full:
            self._fs = False
            if self.win.docked():
                self.show()

    def close_panel(self):
        self.pinned, self.page, self._hover = False, "player", None
        self.last_closed = time.monotonic()
        self.leave_timer.stop()
        self._animate(0.0)
        self._grow(0.0)

    def close_now(self):
        self.pinned, self.page = False, "player"
        self.anim.stop(); self.grow.stop()
        self._t = self._x = 0.0
        self.pstack.hide()
        self._step(0.0)

    def toggle_page(self, page):
        """For hotkeys: the same key again closes the dock."""
        if self.pinned and self.page == page:
            self.close_panel()
        else:
            self.open_page(page)

    def _left(self):
        if not self.pinned and not self.win.busy and not self.underMouse():
            self.close_panel()

    def changeEvent(self, e):
        if e.type() == QEvent.ActivationChange and not self.isActiveWindow():
            QTimer.singleShot(120, self._lost_focus)
        super().changeEvent(e)

    def _lost_focus(self):
        if self.pinned and not self.win.busy and not self.isActiveWindow() and not QApplication.activePopupWidget():
            self.close_panel()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            if self.page == "queue" and self.queue_page.picking:
                self.queue_page._delete()
            elif self.page == "queue" and self.queue_page.view is not None:
                self.queue_page.go(None)
            elif self.page != "player":
                self.open_page("player")
            else:
                self.close_panel()
        else:
            super().keyPressEvent(e)

    def eventFilter(self, obj, e):
        """Keyboard flow for search: type, Enter, Down arrow, Enter."""
        sp = self.search_page
        if e.type() == QEvent.KeyPress:
            if obj is sp.input and e.key() == Qt.Key_Down and sp.list.count():
                sp.list.setFocus(); sp.list.setCurrentRow(max(0, sp.list.currentRow()))
                return True
            if obj is sp.list and e.key() in (Qt.Key_Return, Qt.Key_Enter):
                sp.download_selected()
                return True
        return False

    def _animate(self, end):
        start = self._t                        # continue from wherever we are: never jumps
        self.anim.stop()
        if abs(end - start) < 0.001:
            return
        self.anim.setStartValue(start); self.anim.setEndValue(end)
        self.anim.setDuration(int(160 + 260 * abs(end - start)))
        self.anim.setEasingCurve(QEasingCurve.InOutCubic if end < start else QEasingCurve.OutCubic)
        self.anim.start()

    def enterEvent(self, e):
        self.leave_timer.stop(); self._animate(1.0)
        if self.page != "player":
            self._grow(self.EXTRA[self.page])

    def leaveEvent(self, e):
        self._hover = None; self.leave_timer.start()

    def place(self):
        g = screen_geo()
        self.move(g.left() + (g.width() - self.width()) // 2, g.top())

    def showEvent(self, e):
        self.place(); self.clock.start(); super().showEvent(e)

    def hideEvent(self, e):
        self.clock.stop(); self.leave_timer.stop(); self.close_now()
        super().hideEvent(e)

    # ----- controls
    def _hit_areas(self):
        spots = {"prev": (50, 122), "play": (90, 122), "next": (130, 122),
                 "shuffle": (30, 168), "repeat": (70, 168), "search": (110, 168), "open": (150, 168)}
        areas = {n: QRectF(x - 16, y - 16, 32, 32) for n, (x, y) in spots.items()}
        areas["seek"] = QRectF(14, 78, 152, 16)
        areas["lyrics"] = QRectF(190, 8, self.width() - 204, 184)
        return areas

    def _hit(self, pos):
        if self._t < 0.85:
            return None
        return next((n for n, r in self._hit_areas().items() if r.contains(pos)), None)

    def mouseMoveEvent(self, e):
        hit = self._hit(e.position())
        if hit != self._hover:
            self._hover = hit
            self.setCursor(Qt.PointingHandCursor if hit else Qt.ArrowCursor)
            self.update()

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        hit, eng, player = self._hit(e.position()), self.eng, self.win.player
        if hit == "play":
            eng.toggle()
        elif hit == "prev":
            eng.prev()
        elif hit == "next":
            eng.next()
        elif hit == "shuffle":
            player.b_shuf.toggle()
        elif hit == "repeat":
            player.cycle_repeat()
        elif hit in ("search", "open"):
            page = "search" if hit == "search" else "queue"
            self.open_page("player" if self.page == page else page)
        elif hit == "seek" and eng.player.duration() > 0:
            r = self._hit_areas()["seek"]
            frac = min(1.0, max(0.0, (e.position().x() - r.left()) / r.width()))
            eng.player.setPosition(int(frac * eng.player.duration()))
        elif hit == "lyrics" and player._lyr_times:       # click a line to jump to it
            i = round(self._ly + (e.position().y() - 100) / 38)
            if 0 <= i < len(player._lyr_times):
                eng.player.setPosition(player._lyr_times[i])
        elif self._t < 0.5:
            self._animate(1.0)                 # touch screens have no hover
        self.update()

    def wheelEvent(self, e):
        if self._x > 2 and e.position().y() >= self.BIG[1]:
            return                              # scrolling the list, not changing the volume
        vol = self.win.player.vol
        vol.setValue(max(0, min(100, vol.value() + (5 if e.angleDelta().y() > 0 else -5))))

    # ----- painting
    def _cover(self):
        key = self.eng.current
        if key not in self._covers:
            pm = get_cover(key) if key else placeholder()
            self._covers = {key: rounded(square(pm, 112), 26)}
        return self._covers[key]

    def _icon(self, p, name, rect, color, size):
        box = QRectF(0, 0, size, size); box.moveCenter(rect.center())
        p.drawPixmap(box.toRect(), icon(name, color).pixmap(64, 64))

    def _text(self, p, rect, text, color, px, bold=False, align=Qt.AlignLeft):
        f = QFont("Segoe UI"); f.setPixelSize(px); f.setBold(bold); p.setFont(f)
        p.setPen(QColor(color))
        p.drawText(rect, align | Qt.AlignVCenter, p.fontMetrics().elidedText(text, Qt.ElideRight, int(rect.width())))

    def _swing(self, i, level):
        """Stretch a band over its own recent quiet-to-loud range, so loud songs don't just sit at the top."""
        lo, hi = self._range[i]
        lo = level if level < lo else lo + (level - lo) * 0.04       # follows dips at once, creeps back up
        hi = level if level > hi else hi - (hi - level) * 0.04
        self._range[i] = (lo, hi)
        return max(0.0, min(1.0, (level - lo) / max(0.12, hi - lo)))

    def _lyrics(self, p, opacity, pos):
        """Story-style sheet: the sung line is large and bright in the middle, the rest glide past dimmed."""
        pl = self.win.player
        area = self._hit_areas()["lyrics"]
        if not pl._lyr_times:
            msg = "Searching lyrics…" if (pl._lyr_wait or pl._lyr_jobs) else "No synced lyrics for this song"
            self._text(p, area, msg, "#a8a8a8", 14, align=Qt.AlignHCenter)
            return
        i = max(0, bisect.bisect_right(pl._lyr_times, pos + 150) - 1)
        if self._ly_key != self.eng.current or abs(i - self._ly) > 6:
            self._ly_key, self._ly = self.eng.current, float(i)
        self._ly += (i - self._ly) * 0.18
        p.save()
        p.setClipRect(area, Qt.IntersectClip)
        for n in range(max(0, i - 4), min(len(pl._lyr), i + 5)):
            y = 100 + (n - self._ly) * 38
            near = max(0.0, 1.0 - abs(n - self._ly))            # 1 on the current line
            f = QFont("Segoe UI"); f.setBold(True); f.setPixelSize(int(14 + 4 * near))
            p.setFont(f)
            p.setPen(QColor(ACCENT if n == i else "#f2f2f2"))
            p.setOpacity(opacity * max(0.0, 1.0 - abs(y - 100) / 110) * (0.55 + 0.45 * near))
            text = p.fontMetrics().elidedText(pl._lyr[n][1] or "♪", Qt.ElideRight, int(area.width()) - 8)
            p.drawText(QRectF(area.left() + 4, y - 18, area.width() - 8, 36), Qt.AlignLeft | Qt.AlignVCenter, text)
        p.restore()

    def paintEvent(self, ev):
        want = 30 if self._t > 0.5 else 100
        if self.clock.interval() != want:
            self.clock.setInterval(want)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r, t, eng = self.shape(), self._t, self.eng
        path = self._path(r)
        p.fillPath(path, QColor("#000000"))    # always black; only the accents follow the colour theme
        p.setClipPath(path)
        smooth = lambda a, b: (lambda x: x * x * (3 - 2 * x))(min(1.0, max(0.0, (t - a) / (b - a))))
        title = eng.current_title
        cover = self._cover()

        # the cover is one element that glides and grows from the tab into its place in the player
        mix = smooth(0.0, 1.0)
        small = QRectF(r.left() + 10, 5, 20, 20)
        # the open player scales with the shape, so nothing is ever cut off part-way
        mid = self.width() / 2
        k = min(r.width() / self.BIG[0], r.height() / self.BIG[1])
        big = QRectF(mid + (14 - mid) * k, 14 * k, 46 * k, 46 * k)
        cr = QRectF(small.x() + (big.x() - small.x()) * mix, small.y() + (big.y() - small.y()) * mix,
                    small.width() + (big.width() - small.width()) * mix,
                    small.height() + (big.height() - small.height()) * mix)
        p.drawPixmap(cr, cover, QRectF(cover.rect()))

        closed = 1.0 - smooth(0.0, 0.35)
        if closed > 0:
            p.setOpacity(closed)
            self._text(p, QRectF(r.left() + 38, 0, r.width() - 70, 30), title, "#f2f2f2", 11, True)
            dur = eng.player.duration()
            if dur > 0:
                line = (r.width() - 52) * min(1.0, eng.player.position() / dur)
                p.fillRect(QRectF(r.left() + 38, 25, max(0.0, min(line, r.width() - 70)), 2), QColor(ACCENT))
            p.setPen(Qt.NoPen); p.setBrush(QColor(ACCENT))
            levels = eng.viz.levels
            for i in range(4):
                lv = self._swing(i, levels[(i * 2 + 1) * len(levels) // 8]) if eng.playing else 0.0
                h = 3 + lv * 11
                p.drawRoundedRect(QRectF(r.right() - 26 + i * 4.5, 15 - h / 2, 2.5, h), 1.2, 1.2)

        opened = smooth(0.45, 1.0)
        if opened > 0:
            p.setOpacity(opened)
            p.translate(mid, 0); p.scale(k, k); p.translate(-mid, 0)
            artist, dash, song = title.partition(" - ")          # "Artist - Song" reads better on two lines
            self._text(p, QRectF(68, 18, 108, 20), song if dash else title, "#f2f2f2", 13, True)
            sub = artist if dash else (f"{eng.idx + 1} / {len(eng.queue)}" if eng.current
                                       else f"{len(eng.queue)} tracks")
            self._text(p, QRectF(68, 39, 108, 16), sub, "#a8a8a8", 11)
            pos, dur = eng.player.position(), eng.player.duration()
            self._text(p, QRectF(14, 64, 80, 14), fmt_time(pos), "#a8a8a8", 10)
            self._text(p, QRectF(86, 64, 80, 14), fmt_time(dur), "#a8a8a8", 10, align=Qt.AlignRight)
            bar = QRectF(14, 84, 152, 4)
            p.setPen(Qt.NoPen); p.setBrush(QColor("#262626")); p.drawRoundedRect(bar, 2, 2)
            done = bar.width() * (pos / dur if dur > 0 else 0)
            p.setBrush(QColor(ACCENT))
            p.drawRoundedRect(QRectF(bar.left(), bar.top(), done, 4), 2, 2)
            p.drawEllipse(QPointF(bar.left() + done, bar.center().y()), 5, 5)
            p.fillRect(QRectF(182, 14, 1, 172), QColor("#1c1c1c"))
            self._lyrics(p, opened, pos)
            areas = self._hit_areas()
            for name in ("search", "shuffle", "prev", "play", "next", "repeat", "open"):
                a = areas[name]
                p.setPen(Qt.NoPen)
                if name == "play":
                    p.setBrush(QColor(ACCENT_HI if self._hover == name else ACCENT)); p.drawEllipse(a)
                    self._icon(p, "pause" if eng.playing else "play", a, DARK, 14)
                    continue
                if self._hover == name:
                    p.setBrush(QColor("#1c1c1c")); p.drawEllipse(a)
                on = ((name == "shuffle" and eng.shuffle) or (name == "repeat" and eng.repeat != "off")
                      or (name == "search" and self.page == "search") or (name == "open" and self.page == "queue"))
                glyph = {"open": "list", "repeat": "repeat1" if eng.repeat == "one" else "repeat"}.get(name, name)
                self._icon(p, glyph, a, ACCENT if on else "#f2f2f2", 15)
        p.end()


class Window(QWidget):
    def __init__(self, eng):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setObjectName("window")
        self.setAttribute(Qt.WA_StyledBackground, True)
        # WA_TranslucentBackground used to be set here for the window's own rounded corners to clip
        # properly, but on at least some Windows/driver combos that made the ENTIRE window render as
        # genuinely see-through instead of just clipping the corners - the exact "stuck on transparent"
        # bug it was supposed to avoid. Not worth it: the window itself stays square (its inner content -
        # buttons, inputs, album art, list items - keeps its own rounding, which doesn't need this).
        self.eng = eng
        self.setFixedSize(PANEL_W, PANEL_H)
        self.busy = False
        self.last_hidden = 0.0
        self._nav_gen = 0   # bumped by every _place(); lets a stale "hide if inactive" timer notice it is stale

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.setSizeConstraint(QLayout.SetNoConstraint)   # fixed size wins over the pages' minimum size

        self.navbar = QWidget(objectName="navbar")
        nl = QHBoxLayout(self.navbar); nl.setContentsMargins(4, 4, 4, 4); nl.setSpacing(4)
        self.badge = QLabel("\u266a"); self.badge.setObjectName("badge")
        self.badge.setFixedSize(18, 18); self.badge.setAlignment(Qt.AlignCenter); self.badge.hide()
        nl.addWidget(self.badge)
        self.brand = QLabel("TRAYTUNE"); self.brand.setObjectName("brand"); self.brand.hide()
        nl.addWidget(self.brand)
        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav_player = self._navtab("play", "Playing")
        self.nav_queue = self._navtab("list", "Queue")
        self.nav_search = self._navtab("search", "Search")
        for b in (self.nav_player, self.nav_queue, self.nav_search):
            nl.addWidget(b, 1)
        for b in (self.nav_player, self.nav_queue, self.nav_search):
            b.toggled.connect(lambda v, b=b: self._retint_nav_one(b))
        self.nav_player.clicked.connect(self.show_player)
        self.nav_queue.clicked.connect(self.show_queue)
        self.nav_search.clicked.connect(self.show_search)
        self.nav_player.setChecked(True)
        self.navbar.hide()
        lay.addWidget(self.navbar)

        self.stack = QStackedWidget()
        self.player = PlayerPage(eng, self)
        self.queue = QueuePage(eng, self)
        self.search = SearchPage(self)
        self.metrics = MetricsPage(eng, self)
        self.stack.addWidget(self.player)
        self.stack.addWidget(self.queue)
        self.stack.addWidget(self.search)
        self.stack.addWidget(self.metrics)
        lay.addWidget(self.stack)

        self.keyhint = QWidget(objectName="keyhint")
        kl = QHBoxLayout(self.keyhint); kl.setContentsMargins(10, 3, 10, 3)
        self.key_left = QLabel("Alt+N next \u00b7 Alt+B back"); self.key_left.setObjectName("keyleft")
        self.key_right = ClickableLabel("/ Search"); self.key_right.setObjectName("keyright")
        self.key_right.setCursor(Qt.PointingHandCursor)
        self.key_right.clicked.connect(self.show_search)
        kl.addWidget(self.key_left); kl.addStretch(); kl.addWidget(self.key_right)
        self.keyhint.hide()
        lay.addWidget(self.keyhint)

        self.dock = None
        self._closing, self._morph, self._old = False, None, None
        self.reveal = QVariantAnimation(self)
        self.reveal.valueChanged.connect(self._reveal_step)
        self.reveal.finished.connect(self._reveal_done)
        for view in (self.queue.list, self.queue.home, self.search.list):
            WheelScroll(view)
        self.apply_design(eng.design)

    def _retint_nav_one(self, b):
        ico, _ = b._ico
        b.setIcon(icon(ico, ACCENT_HI if b.isChecked() else TEXT))

    def _retint_nav(self):
        for b in (self.nav_player, self.nav_queue, self.nav_search):
            self._retint_nav_one(b)

    def _style_nav(self, term):
        self.badge.setVisible(term)
        self.brand.setVisible(term)
        self.keyhint.setVisible(term)
        labels = ((self.nav_player, "play", "Playing"), (self.nav_queue, "queue", "Queue"),
                 (self.nav_search, "search", "Search"))
        for i, (b, short, full) in enumerate(labels, start=1):
            b.setText(f"[{i}] {short}" if term else f"  {full}")

    def _navtab(self, ico, label):
        b = QPushButton(); b.setObjectName("navtab"); b.setCheckable(True)
        b.setIcon(icon(ico, TEXT)); b.setIconSize(QSize(14, 14))
        b._ico = (ico, "TEXT")
        b.setCursor(Qt.PointingHandCursor)
        self.nav_group.addButton(b)
        return b

    def _repolish_all(self):
        """Qt caches style-sheet matches per widget, so a dynamic-property selector like
        [term="true"] can go stale on buttons deep in the tree unless every widget - not just
        the window itself - is unpolished and repolished. Call this after any stylesheet or
        term-property change, or square/circle buttons can leak between designs and themes."""
        st = self.style()
        st.unpolish(self); st.polish(self)
        for w in self.findChildren(QWidget):
            st.unpolish(w); st.polish(w)
            w.update()

    def retheme(self):
        _cover_cache.clear()
        for b in self.findChildren(QPushButton):
            ico = getattr(b, "_ico", None)
            if ico:
                b.setIcon(icon(ico[0], globals()[ico[1]]))
        pp = self.player
        pp._retint_all()
        pp._shown = "unset"
        pp.refresh_queue()
        pp.stage.update(); pp.viz.update()
        self._retint_nav()
        self._style_nav(self.property("term") is True)
        self.queue.refresh()
        self._repolish_all()
        if self.dock is not None:
            if self.dock.pstack.count():
                self.dock.restyle()
            self.dock.update()

    def _design(self):
        return DESIGNS.get(self.eng.design) or DESIGNS[DEFAULT_DESIGN]

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._apply_corner_mask()

    def _fade(self, closing=False):
        """A plain crossfade: the window stays put and full size, only its opacity changes."""
        start = self.windowOpacity() if self.isVisible() else 0.0
        self.reveal.stop()
        self._closing = closing
        self.reveal.setStartValue(float(start)); self.reveal.setEndValue(0.0 if closing else 1.0)
        self.reveal.setDuration(160 if closing else 220)
        self.reveal.setEasingCurve(QEasingCurve.InOutSine)
        self.setWindowOpacity(start)
        self.reveal.start()

    def _reveal_step(self, value):
        self.setWindowOpacity(float(value))

    def _reveal_done(self):
        if self._closing:
            self._closing = False
            self.hide()
        self.setWindowOpacity(1.0)
        self._apply_corner_mask()

    def dismiss(self):
        self._morph_done()
        if not self.isVisible() or self.property("term") is True:
            return self.hide()
        self.last_hidden = time.monotonic()
        self._fade(closing=True)

    def _apply_corner_mask(self):
        if getattr(self, "_morph", None) is not None:
            return
        """Rounded corners via a hard clip mask, not WA_TranslucentBackground - that attribute made
        the ENTIRE window render see-through on some systems instead of just clipping the corners.
        A mask has no alpha compositing at all, so it can't cause that, but it also can't be
        anti-aliased - a smaller radius keeps the unavoidable stepping subtle instead of chunky."""
        if self.property("term") is True:
            self.clearMask()      # Terminal stays sharp - no mask needed
        else:
            path = QPainterPath()
            path.addRoundedRect(QRectF(self.rect()), 7, 7)
            self.setMask(QRegion(path.toFillPolygon().toPolygon()))

    def apply_design(self, name):
        d = DESIGNS.get(name) or DESIGNS[DEFAULT_DESIGN]
        self.eng.viz.set_active(bool(d["viz"] or d.get("stage") or d.get("vinyl") or d.get("dock")))
        self.navbar.setVisible(bool(d.get("tabs")))
        self.setProperty("term", bool(d.get("term")))
        self._repolish_all()
        self._style_nav(bool(d.get("term")))
        self.player.apply_term(bool(d.get("term")))
        self.queue.apply_term(bool(d.get("term")))
        self.search.apply_term(bool(d.get("term")))
        # apply_design() runs LAST: it's the one that knows Poster/Visualizer need track/sub hidden
        # too, and apply_term()'s own "show sub unless Terminal" would otherwise re-show them after.
        self.player.apply_design(d)
        if d.get("dock"):
            if self.stack.currentWidget() in (self.queue, self.search):
                self.stack.setCurrentWidget(self.player)
            if self.dock is None:
                self.dock = DockBar(self.eng, self)
            if self.dock.pstack.count() == 0:
                self.dock.adopt(self.queue, self.search)
            if self.stack.currentWidget() is self.player:
                self.hide()                      # the dock is the player now
            self.dock.show()
        elif self.dock is not None:
            self.dock.release(self.stack)
            self.dock.hide()
        self.setFixedSize(*self._size_for(self.stack.currentWidget(), d))
        self._apply_corner_mask()
        if self.isVisible():
            self.move(self.home_pos())

    def set_design(self, name):
        if name in DESIGNS:
            self.eng.design = name
            self.eng.save()
            self.apply_design(name)

    def run_dialog(self, fn):
        self.busy = True
        try:
            return fn()
        finally:
            self.busy = False
            if self.isVisible():
                self.activateWindow()
            elif self.docked() and self.dock.pinned:
                self.dock.activateWindow()

    def home_pos(self):
        return corner_pos(self.width(), self.height())

    def _snapshot(self):
        """Picture of what is on screen now (even halfway through a move), for the next transition."""
        self._old = None
        if not self.isVisible() or self._closing or self.property("term") is True:
            return
        h = int(self._morph.h) if self._morph else self.height()
        top = self.height() - h if "Bottom" in self.eng.window_position else 0
        page = self.stack.currentWidget()
        order = {self.player: 0, self.queue: 1, self.search: 2}.get(page, 3)
        self._old = (self.grab(QRect(0, top, self.width(), h)), order, page)
        self._end_morph()

    def _end_morph(self):
        if self._morph is not None:
            morph, self._morph = self._morph, None
            morph.anim.stop(); morph.hide(); morph.deleteLater()

    def _morph_done(self):
        if self._morph is None:
            return
        final = int(self._morph.h1)
        self.setUpdatesEnabled(False)
        self._end_morph()
        self.setFixedSize(self.width(), final)
        self.move(self.home_pos())
        self._apply_corner_mask()
        self.setUpdatesEnabled(True)

    def _place(self):
        self._nav_gen += 1
        was_open = self.isVisible() and not self._closing
        self.reveal.stop(); self._closing = False
        old, self._old = self._old, None
        page, animate = self.stack.currentWidget(), self.property("term") is not True
        if was_open or not animate:
            self.setWindowOpacity(1.0)
        if was_open and old and page is not old[2] and old[0].width() == self.grab().width():
            self.layout().activate()
            new = self.grab()
            order = {self.player: 0, self.queue: 1, self.search: 2}.get(page, 3)
            self.setUpdatesEnabled(False)
            morph = PageMorph(self, old[0], new, 1 if order >= old[1] else -1,
                              "Bottom" in self.eng.window_position)
            self.setFixedSize(self.width(), morph.height())     # room for the taller of the two
            self.move(self.home_pos())
            self._morph = morph
            morph.step(0.0); morph.show(); morph.raise_()
            self.setUpdatesEnabled(True)
            self.raise_(); self.activateWindow()
            morph.anim.start()
            return
        self.move(self.home_pos())
        if animate and not was_open:
            self._apply_corner_mask()
            self._fade()
        else:
            self._apply_corner_mask()
        self.show(); self.raise_(); self.activateWindow()

    def _size_for(self, page, d=None):
        """The window size a given page should have under a given (or the current) design.
        Search used to force its own fixed SEARCH_H, resizing the window oddly away from
        whatever height the current design normally uses - now it just stays put, like Queue."""
        d = d or self._design()
        return d["size"]

    def docked(self):
        return self.dock is not None and bool(self._design().get("dock"))

    def _to_dock(self, page):
        self.hide()
        self.dock.open_page(page)

    def toggle_player(self):
        """Show / hide the player, wherever it lives in the current design."""
        if self.docked():
            if self.isVisible():
                self.hide()
            elif self.dock.pinned:
                self.dock.close_panel()
            elif time.monotonic() - self.dock.last_closed > 0.3:
                self._to_dock("player")
        elif self.isVisible() and not self._closing:
            self.dismiss()
        else:
            self.show_player()

    def show_player(self):
        self._snapshot()
        if self.docked():
            return self._to_dock("player")
        self.stack.setCurrentWidget(self.player)
        self.setFixedSize(*self._size_for(self.player))
        self.nav_player.setChecked(True)
        self._place()

    def show_queue(self):
        self._snapshot()
        if self.docked():
            return self._to_dock("queue")
        self.queue.view, self.queue.picking = None, False
        self.queue.refresh()
        self.stack.setCurrentWidget(self.queue)
        self.setFixedSize(*self._size_for(self.queue))
        self.nav_queue.setChecked(True)
        self.queue.refresh()
        self._place()

    def show_search(self):
        self._snapshot()
        if self.docked():
            return self._to_dock("search")
        self.stack.setCurrentWidget(self.search)
        self.setFixedSize(*self._size_for(self.search))
        self.nav_search.setChecked(True)
        self._place()
        self.search.input.setFocus()
        self.search.input.selectAll()

    def show_metrics(self):
        """Not one of the 3 regular tabs (no nav button lights up for it) - just another page in
        the same stack/window instead of the separate popup dialog it used to be."""
        self._snapshot()
        if self.docked():
            self.dock.close_panel()
        self.stack.setCurrentWidget(self.metrics)
        self.setFixedSize(*self._size_for(self.metrics))
        self.metrics.refresh()
        self._place()

    def show_widget(self, w, height=330, scroll=True):
        """Theme colours and shortcuts: a scrolling page in the small window, not a separate popup."""
        if self.docked():
            self.dock.close_panel()
        self._snapshot()
        old = getattr(self, "extra", None)
        if old is not None:
            self.stack.removeWidget(old); old.deleteLater()
        if not scroll:
            self.extra = w
            w.setObjectName("page"); self.stack.addWidget(w); self.stack.setCurrentWidget(w)
            self.setFixedSize(self._design()["size"][0], height)
            return self._place()
        self.extra = QScrollArea(); self.extra.setWidgetResizable(True); self.extra.setFrameShape(QFrame.NoFrame)
        self.extra.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.extra.viewport().setStyleSheet("background: transparent;")
        w.setObjectName("page"); w.setStyleSheet("QWidget#page { background: transparent; }")
        self.extra.setWidget(w); self.extra.setStyleSheet("background: transparent;")
        self.stack.addWidget(self.extra); self.stack.setCurrentWidget(self.extra)
        width, base = self._design()["size"]
        self.setFixedSize(width, max(base, height))
        self._place()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            if self.stack.currentWidget() is self.queue and self.queue.picking:
                self.queue._delete()
            elif self.stack.currentWidget() is self.queue and self.queue.view is not None:
                self.queue.go(None)
            elif self.stack.currentWidget() is not self.player:
                self.show_player()
            else:
                self.dismiss()
        else:
            super().keyPressEvent(e)

    def changeEvent(self, e):
        if e.type() == QEvent.ActivationChange and not self.isActiveWindow():
            gen = self._nav_gen
            QTimer.singleShot(120, lambda: self._maybe_hide(gen))
        super().changeEvent(e)

    def _maybe_hide(self, gen):
        # a newer _place() (show_player/queue/search navigating back) ran since this timer was armed:
        # that is a fresh "show", not the deactivation this timer was meant to catch, so leave it alone.
        if gen != self._nav_gen:
            return
        if (self.isVisible() and not self.busy and not self.isActiveWindow()
                and not QApplication.activePopupWidget() and not self._closing):
            self.dismiss()

    def hideEvent(self, e):
        self.last_hidden = time.monotonic()
        self._morph_done()
        super().hideEvent(e)


# ----------------------------------------------------------------- hotkeys ---
class Hotkeys(QAbstractNativeEventFilter):
    """System-wide Alt+<key> shortcuts (Windows RegisterHotKey)."""
    WM_HOTKEY, MOD_ALT, MOD_NOREPEAT = 0x0312, 0x0001, 0x4000
    REPEAT_OK = {"vol_up", "vol_down"}

    def __init__(self, cb):
        super().__init__()
        self.cb, self.ids, self._next = cb, {}, 1

    def clear(self):
        if sys.platform == "win32":
            for hid in self.ids:
                ctypes.windll.user32.UnregisterHotKey(None, hid)
        self.ids.clear()

    def register(self, keys):
        """Returns the list of 'Alt+X' strings that could not be registered."""
        self.clear()
        failed = []
        if sys.platform != "win32":
            return failed
        for action, name in keys.items():
            vk = VK.get(name)
            if not vk:
                continue
            hid, self._next = self._next, self._next + 1
            mods = self.MOD_ALT | (0 if action in self.REPEAT_OK else self.MOD_NOREPEAT)
            if ctypes.windll.user32.RegisterHotKey(None, hid, mods, vk):
                self.ids[hid] = action
            else:
                failed.append(f"Alt+{name}")
        return failed

    def nativeEventFilter(self, eventType, message):
        try:
            try:
                et = bytes(eventType).decode()
            except Exception:
                et = str(eventType)
            if et in ("windows_generic_MSG", "windows_dispatcher_MSG"):
                from ctypes import wintypes
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == self.WM_HOTKEY and msg.wParam in self.ids:
                    QTimer.singleShot(0, lambda a=self.ids[msg.wParam]: self.cb(a))
                    return True, 0
        except Exception:
            pass
        return False, 0


# --------------------------------------------------------------------- app --
# ----------------------------------------------------------------------------------------------
#  Windows identity + "Start with Windows"
# ----------------------------------------------------------------------------------------------
APP_NAME = "TrayTune"
APP_ID = "TrayTune.App"                      # Windows AppUserModelID: names the app in notifications / taskbar
IS_WIN = sys.platform == "win32"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APPROVED_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
RUN_VALUE = "TrayTune"
AUTOSTART_MODE = "--autostart" in sys.argv     # launched by Windows at sign-in rather than by the user


def set_app_identity():
    """Tell Windows who we are (call before any window exists)."""
    if not IS_WIN:
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:
        pass


def autostart_command():
    """What Windows should run at sign-in: this exe, or pythonw + this script when run from source."""
    exe = sys.executable
    if getattr(sys, "frozen", False):
        return '"%s" --autostart' % exe
    pw = os.path.join(os.path.dirname(exe), "pythonw.exe")
    return '"%s" "%s" --autostart' % (pw if os.path.exists(pw) else exe, os.path.abspath(__file__))


def _reg_read(key, name):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_READ) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def autostart_get():
    return _reg_read(RUN_KEY, RUN_VALUE) if IS_WIN else None


def autostart_enabled():
    """On if the Run entry exists and the user has not switched it off in Task Manager / Windows Settings."""
    if not autostart_get():
        return False
    approved = _reg_read(APPROVED_KEY, RUN_VALUE)          # 12 bytes: even first byte = enabled, odd = disabled
    return not (isinstance(approved, (bytes, bytearray)) and len(approved) > 0 and approved[0] & 1)


def autostart_set(on, approve=True):
    if not IS_WIN:
        return False
    import winreg
    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if on:
                winreg.SetValueEx(k, RUN_VALUE, 0, winreg.REG_SZ, autostart_command())
            else:
                try:
                    winreg.DeleteValue(k, RUN_VALUE)
                except FileNotFoundError:
                    pass
        if approve:                                         # also clear a "disabled" mark left by Task Manager
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, APPROVED_KEY, 0, winreg.KEY_SET_VALUE) as k:
                if on:
                    winreg.SetValueEx(k, RUN_VALUE, 0, winreg.REG_BINARY, b"\x02" + b"\x00" * 11)
                else:
                    try:
                        winreg.DeleteValue(k, RUN_VALUE)
                    except FileNotFoundError:
                        pass
        return True
    except OSError:
        return False


def autostart_refresh():
    """If it is on but points to an old location (exe moved or rebuilt), point it here. Keeps the on/off choice."""
    cur = autostart_get()
    if cur and cur != autostart_command():
        autostart_set(True, approve=False)


class TrayApp:
    def __init__(self):
        global _tray_ref
        set_app_identity()
        self.app = QApplication(sys.argv)
        self.app.setApplicationName(APP_NAME)
        self.app.setApplicationDisplayName(APP_NAME)
        self.app.setQuitOnLastWindowClosed(False)

        self.lock = QLockFile(QDir.temp().filePath("traytune.lock"))
        self.lock.setStaleLockTime(0)
        self.locked = self.lock.tryLock(100)

        self.eng = Engine()
        apply_theme(self.eng.theme, self.eng.custom)
        self.app.setStyleSheet(build_qss())
        self.win = Window(self.eng)

        self.tray = QSystemTrayIcon(make_tray_icon())
        _tray_ref = self.tray
        self.app.setWindowIcon(make_tray_icon())
        if IS_WIN:
            try:
                autostart_refresh()
            except Exception:
                pass
        self.tray.setToolTip("TrayTune version 1.1")
        self.menu = QMenu()
        self.tray.activated.connect(self.on_activated)
        if not MENU_AT_CORNER:
            self.menu.aboutToShow.connect(self.build_menu)
            self.tray.setContextMenu(self.menu)
        self.tray.show()

        self.win.search.downloaded.connect(self.eng.play_paths)
        self.win.search.notify.connect(lambda t, m: self.tray.showMessage(t, m, QSystemTrayIcon.Information, 3000))
        self.eng.error.connect(lambda m: self.tray.showMessage("Playback error", m, QSystemTrayIcon.Warning, 3000))
        self.eng.notice.connect(lambda m: self.tray.showMessage("Audio output", m, QSystemTrayIcon.Information, 3500))
        if self.eng.router.tripped:
            QTimer.singleShot(2000, lambda: self.tray.showMessage(
                "Audio output", "The app froze last time while handling an audio device change, so automatic switching "
                "was turned off. Details are in audio.log. You can turn it back on in the Audio output menu.",
                QSystemTrayIcon.Warning, 9000))
        self.eng.state_changed.connect(lambda: self.tray.setToolTip(elide(self.eng.current_title, 60)))
        self.smtc = Smtc(self.eng)
        self.eng.state_changed.connect(self.smtc.update)
        self.eng.player.durationChanged.connect(lambda *_: self.smtc.timeline())
        self.smtc_timer = QTimer()
        self.smtc_timer.setInterval(5000)
        self.smtc_timer.timeout.connect(self.smtc.timeline)
        self.smtc_timer.start()
        self._premute = 60
        self.hk = Hotkeys(self._hotkey)
        self.app.installNativeEventFilter(self.hk)
        QTimer.singleShot(0, self.apply_hotkeys)
        if HAS_YTMAPI and USE_YT_MUSIC:      # warm up so the first search is fast
            threading.Thread(target=lambda: [get_ytm()], daemon=True).start()
        self.app.aboutToQuit.connect(self.cleanup)

        # yt-dlp auto-update: at start, every 6 h, and whenever a download fails
        self.upd_worker, self._last_upd, self._swap_failed = None, 0.0, set()
        self.win.search.notify.connect(lambda t, m: t == "Download failed" and self.check_update())
        QTimer.singleShot(10000, self.check_update)
        self.upd_timer = QTimer()
        self.upd_timer.setInterval(6 * 3600 * 1000)
        self.upd_timer.timeout.connect(self.check_update)
        self.upd_timer.start()

        if not self.smtc.ok:
            self.tray.showMessage("Media overlay (SMTC) unavailable", elide(self.smtc.err, 200),
                                  QSystemTrayIcon.Warning, 8000)
        if not HAS_FFMPEG and not AUTOSTART_MODE:
            self.tray.showMessage("ffmpeg not found",
                                  "Downloads keep the original audio format and covers are not embedded.",
                                  QSystemTrayIcon.Warning, 5000)

    def cleanup(self):
        self.hk.clear()
        self.win.player.lyrics_shutdown()
        self.smtc.close()
        self.eng.player.stop()
        self.eng.save()
        self.win.search.shutdown()
        self.eng.router.shutdown()
        if self.upd_worker is not None and self.upd_worker.isRunning():
            self.upd_worker.requestInterruption()
            if not self.upd_worker.wait(1500):
                self.upd_worker.terminate()
                self.upd_worker.wait(500)
        self.tray.hide()
        self.lock.unlock()

    def on_activated(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            if self.win.docked():
                self.win.toggle_player()
            elif self.win.isVisible() and not self.win._closing:
                self.win.dismiss()
            elif time.monotonic() - self.win.last_hidden > 0.3:
                self.win.show_player()
        elif reason == QSystemTrayIcon.Context and MENU_AT_CORNER:
            self.win.hide()
            self.build_menu()
            sz = self.menu.sizeHint()
            self.menu.popup(corner_pos(sz.width(), sz.height()))

    @staticmethod
    def act(menu, ico, text, fn, checked=None):
        # The tray menu is always black regardless of theme, so its icons need a fixed light
        # colour too - defaulting to the theme's TEXT (which can be near-black for a light theme)
        # made them invisible against the forced-black background.
        a = menu.addAction(icon(ico, "#f2f2f2") if ico else QIcon(), text)
        if checked is not None:
            a.setCheckable(True); a.setChecked(checked)
            a.toggled.connect(lambda v, f=fn: f(v))
        else:
            a.triggered.connect(lambda _=False, f=fn: f())
        return a

    def build_menu(self):
        m, e, pp = self.menu, self.eng, self.win.player
        m.clear()

        # A plain QAction's text sets the menu's width to fit it, so a long song title made the
        # whole menu grow/shrink every time the track changed. A fixed-width label that scrolls
        # instead keeps the menu a constant, normal size no matter how long the title is.
        np_label = MarqueeLabel(); np_label.setFixedWidth(190)
        np_label.setStyleSheet(f"padding: 4px 8px; font-weight: 600; color: {TEXT}; background: transparent;")
        np_label.setFullText(e.current_title)
        np_act = QWidgetAction(m); np_act.setDefaultWidget(np_label)
        m.addAction(np_act)
        m.addSeparator()
        self.act(m, "pause" if e.playing else "play", "Pause" if e.playing else "Play", e.toggle)
        self.act(m, "next", "Next", e.next)
        self.act(m, "prev", "Previous", e.prev)
        self.act(m, "shuffle", "Shuffle", pp.b_shuf.setChecked, e.shuffle)
        rm = m.addMenu(icon("repeat", "#f2f2f2"), "Repeat")
        for mode, label in (("off", "Off"), ("all", "Whole playlist"), ("one", "Single track")):
            a = rm.addAction(label)
            a.setCheckable(True); a.setChecked(e.repeat == mode)
            a.triggered.connect(lambda _=False, md=mode: pp.set_repeat(md))

        vm = m.addMenu(icon("volume", "#f2f2f2"), "Volume")
        for v in (0, 25, 50, 75, 100):
            self.act(vm, None, f"{v}%", lambda v=v: pp.vol.setValue(v))
        tm = m.addMenu(icon("palette", "#f2f2f2"), "Colors")
        for n, t in THEMES.items():
            # a custom icon (the swatch) suppresses most styles' native checkmark indicator, so the
            # tick for the active colour has to be spelled out in the label text instead. Every item
            # gets the same trailing width (tick or a blank standing in for it), or the menu's
            # auto-sized width shifts depending on which name happens to be the checked one.
            tick = "\u2713" if n == e.theme else " "
            label = f"{n}   {tick}"
            a = tm.addAction(swatch(theme_colors(n, e.custom)), label)
            a.setCheckable(True); a.setChecked(n == e.theme)
            a.triggered.connect(lambda _=False, n=n: self.set_theme(n))
        tm.addSeparator()
        self.act(tm, None, "Edit colors…", self.edit_colors)
        dg = m.addMenu(icon("palette", "#f2f2f2"), "Themes")
        for n in DESIGNS:
            a = dg.addAction(n)
            a.setCheckable(True); a.setChecked(n == e.design)
            a.triggered.connect(lambda _=False, n=n: self.win.set_design(n))
        dg.addSeparator()
        vs = dg.addMenu("Visualizer style")
        for n in VIZ_STYLES:
            a = vs.addAction(n)
            a.setCheckable(True); a.setChecked(n == e.viz_style)
            a.triggered.connect(lambda _=False, n=n: setattr(e, "viz_style", n) or e.save())
        wpm = m.addMenu(icon("pin", "#f2f2f2"), "Window position")
        for n in WINDOW_POSITIONS:
            a = wpm.addAction(n)
            a.setCheckable(True); a.setChecked(n == e.window_position)
            a.triggered.connect(lambda _=False, n=n: self.set_window_position(n))
        m.addSeparator()

        self.act(m, "list", "Playlists…", self.win.show_queue)     # the pill screen, from any design
        pm = m.addMenu(icon("list", "#f2f2f2"), f"Queue ({len(e.mine)})")
        for i, p in enumerate(e.mine[:30]):
            a = pm.addAction(QIcon(get_cover(p)), ("• " if i == e.idx and e.saved is None else "") + elide(p.stem, 40))
            a.triggered.connect(lambda _=False, i=i: e.play_queue(i))
        if len(e.mine) > 30:
            pm.addAction(f"…and {len(e.mine) - 30} more").setEnabled(False)
        if e.mine:
            pm.addSeparator()
        self.act(pm, "plus", "Add files…", pp.add_files)
        self.act(pm, "folder", "Add folder…", self.add_folder)
        self.act(pm, "trash", "Clear queue", e.clear)

        dm = m.addMenu(icon("folder", "#f2f2f2"), "Downloads")
        files = sorted((f for f in LIB_DIR.iterdir() if f.suffix.lower() in AUDIO_EXT),
                       key=lambda f: f.stat().st_mtime, reverse=True)
        for f in files[:30]:
            a = dm.addAction(QIcon(get_cover(f)), elide(f.stem, 40))
            a.triggered.connect(lambda _=False, f=f: e.play_path(f))
        if not files:
            dm.addAction("(empty)").setEnabled(False)
        dm.addSeparator()
        am = dm.addMenu(icon("plus", "#f2f2f2"), "Add all to")
        self.act(am, "list", "Queue", lambda: e.add(files))
        for n in e.playlists:
            am.addAction(n.replace("&", "&&")).triggered.connect(lambda _=False, n=n: e.pl_add(n, files))
        self.act(dm, "folder", "Open downloads folder", self.open_folder)

        self.act(m, "chart", "Listening metrics (beta)", self.show_metrics)
        self.act(m, "search", "Search && Download…", self.win.show_search)
        self.act(m, None, "Shortcuts…", self.edit_shortcuts)
        om = m.addMenu(icon("volume", "#f2f2f2"), "Audio output")
        r = e.router
        om.addAction(f"Playing on: {r.active_description() or 'no output device'}").setEnabled(False)
        om.addSeparator()
        a = om.addAction("Automatic (follow Windows)")
        a.setCheckable(True); a.setChecked(not e.out_pref)
        a.triggered.connect(lambda _=False: r.set_preferred(""))
        for idstr, desc, is_default in r.menu_items():
            a = om.addAction(desc + ("  (Windows default)" if is_default else ""))
            a.setCheckable(True); a.setChecked(e.out_pref == idstr)
            a.triggered.connect(lambda _=False, i=idstr: r.set_preferred(i))
        om.addSeparator()
        om.addAction("If the output disappears:").setEnabled(False)
        for mode, label in (("pause", "Pause playback"), ("play", "Keep playing on the new output")):
            a = om.addAction(label)
            a.setCheckable(True); a.setChecked(e.on_disconnect == mode)
            a.triggered.connect(lambda _=False, md=mode: r.set_on_disconnect(md))
        om.addSeparator()
        om.addAction("Automatic switching:").setEnabled(False)
        for mode, label in (("smart", "On (recommended)"), ("basic", "Basic - switch device only"),
                            ("off", "Off - leave it to Windows")):
            a = om.addAction(label)
            a.setCheckable(True); a.setChecked(e.out_mode == mode)
            a.triggered.connect(lambda _=False, md=mode: r.set_mode(md))
        om.addSeparator()
        self.act(om, "volume", "Reconnect audio (fix no sound)", r.reconnect)
        self.act(om, "folder", "Open audio log", r.open_log)
        if IS_WIN:
            self.act(m, None, "Start with Windows", self.set_autostart, autostart_enabled())
        ym = m.addMenu(icon("download", "#f2f2f2"), f"yt-dlp {YTDLP_VERSION}")
        ym.addAction(f"Source: {YTDLP_SOURCE}").setEnabled(False)
        self.act(ym, "download", "Check for update now", lambda: self.check_update(True))
        m.addSeparator()
        self.act(m, "list", "Open player", self.win.show_player)
        self.act(m, "close", "Quit", self.app.quit)

    def _refresh_theme(self):
        self.eng.save()
        apply_theme(self.eng.theme, self.eng.custom)
        self.app.setStyleSheet(build_qss())
        self.tray.setIcon(make_tray_icon())
        self.win.retheme()

    def set_theme(self, name):
        if name in THEMES:
            self.eng.theme = name
            self._refresh_theme()

    def set_window_position(self, name):
        self.eng.set_window_position(name)
        if self.win.isVisible():
            self.win.move(self.win.home_pos())

    def _set_color(self, key, hexv):
        ov = self.eng.custom.setdefault(self.eng.theme, {})
        ov[key] = hexv
        if key == "ACCENT":
            ov["ACCENT_HI"] = QColor(hexv).lighter(118).name()
            ov["DARK"] = "#1a1a1a" if QColor(hexv).lightnessF() > 0.5 else "#ffffff"
        elif key == "PANEL":
            ov["HOVER"] = mix(hexv, TEXT, 0.08)
        self._refresh_theme()

    def _present(self, dlg):
        """Show a dialog's contents as a page in the small window."""
        dlg.setWindowFlags(Qt.Widget)
        dlg.finished.connect(lambda _: self.win.hide() if self.win.docked() else self.win.show_player())
        self.win.show_widget(dlg, scroll=not getattr(dlg, "own_scroll", False))

    def _pick_color(self, label, key):
        """Preview, hex and HSB sliders; clicking the preview swaps in a colour wheel."""
        dlg = QDialog(); dlg.own_scroll = True
        lay = QVBoxLayout(dlg); lay.setContentsMargins(10, 10, 10, 10); lay.setSpacing(6)
        title = QLabel(label); title.setObjectName("title")
        bar = QPushButton("Click for colour wheel"); bar.setFixedHeight(34); bar.setCursor(Qt.PointingHandCursor)
        lay.addWidget(title); lay.addWidget(bar)
        hexlabel = QLabel("Hex"); hexlabel.setObjectName("muted")
        hexbox = QLineEdit(); hexbox.setMaxLength(7)
        rgb = QLabel(); rgb.setObjectName("muted")
        inner = QHBoxLayout(hexbox); inner.setContentsMargins(0, 0, 10, 0); inner.addStretch(); inner.addWidget(rgb)
        wheel = ColorWheel(); wheel.hide()
        lay.addWidget(hexlabel); lay.addWidget(hexbox); lay.addWidget(wheel, 0, Qt.AlignHCenter)
        sliders, rows, values = [], [], []
        for name, top in (("Hue", 359), ("Saturation", 255), ("Brightness", 255)):
            box = QWidget(); v = QVBoxLayout(box); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(1)
            head = QHBoxLayout(); n = QLabel(name); n.setObjectName("muted"); val = QLabel()
            head.addWidget(n); head.addStretch(); head.addWidget(val)
            sl = ClickSlider(Qt.Horizontal); sl.setRange(0, top)
            v.addLayout(head); v.addWidget(sl); lay.addWidget(box)
            sliders.append(sl); rows.append(box); values.append(val)

        def sync(write_hex=True, exact=None):
            h, sat, b = (sl.value() for sl in sliders)
            c = exact or QColor.fromHsv(h, sat, b)        # HSB rounding can shift a typed colour by 1
            if write_hex:
                hexbox.setText(c.name().upper())
            values[0].setText(f"{h}°"); values[1].setText(f"{round(sat / 2.55)}%"); values[2].setText(f"{round(b / 2.55)}%")
            rgb.setText(f"RGB({c.red()}, {c.green()}, {c.blue()})")
            bar.setStyleSheet(f"QPushButton {{ background: {c.name()}; border: 1px solid {BORDER}; border-radius: 8px;"
                              f" color: {'#000000' if c.lightness() > 110 else '#ffffff'}; }}")
            wheel.set_hsv(h, sat, b)

        def load(c, write_hex=True):
            for sl, v in zip(sliders, (max(0, c.hsvHue()), c.hsvSaturation(), c.value())):
                sl.blockSignals(True); sl.setValue(v); sl.blockSignals(False)
            sync(write_hex, c)

        def from_wheel(h, sat):
            if sliders[2].value() < 40:                 # a black starting colour would hide every choice
                sliders[2].setValue(255)
            load(QColor.fromHsv(h, sat, sliders[2].value()))

        def typed(text):
            if len(text) == 7 and QColor(text).isValid():
                load(QColor(text), False)

        def flip():
            show_wheel = wheel.isHidden()
            for x in (hexlabel, hexbox, rows[0], rows[1]):
                x.setVisible(not show_wheel)
            wheel.setVisible(show_wheel)
            bar.setText("Back to sliders" if show_wheel else "Click for colour wheel")

        load(QColor(globals()[key]))
        for sl in sliders:
            sl.valueChanged.connect(lambda _: sync())
        hexbox.textEdited.connect(typed)
        wheel.picked.connect(from_wheel)
        bar.clicked.connect(flip)
        lay.addStretch()
        row = QHBoxLayout(); row.addStretch()
        b_no, b_ok = QPushButton("Cancel"), QPushButton("Apply"); b_ok.setObjectName("accent")
        b_ok.setStyleSheet(f"QPushButton {{ color: {DARK}; font-weight: 700; }}")
        for b in (b_no, b_ok):
            b.setMinimumSize(88, 26); b.setAutoDefault(False); row.addWidget(b)
        b_no.clicked.connect(dlg.reject); b_ok.clicked.connect(dlg.accept)
        lay.addLayout(row)

        def done(ok):
            c = QColor(hexbox.text())
            if ok and c.isValid():
                self._set_color(key, c.name())
            self.edit_colors()

        dlg.setWindowFlags(Qt.Widget)
        dlg.finished.connect(done)
        self.win.show_widget(dlg, scroll=False)

    def _card(self, text):
        """One rounded settings row, as in the Stitch design."""
        card = QFrame(); card.setObjectName("card"); card.setFixedHeight(36)
        card.setStyleSheet(f"QFrame#card {{ background: {PANEL}; border-radius: 8px; }}")
        h = QHBoxLayout(card); h.setContentsMargins(10, 0, 8, 0); h.setSpacing(6)
        h.addWidget(QLabel(text)); h.addStretch()
        return card, h

    def edit_colors(self):
        e = self.eng
        dlg = QDialog(None, Qt.WindowStaysOnTopHint | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        dlg.setWindowTitle(f"Edit colors - {e.theme}")
        dlg.own_scroll = True
        lay = QVBoxLayout(dlg); lay.setContentsMargins(10, 10, 10, 10); lay.setSpacing(4)
        btns = {}

        def paint():
            for k, b in btns.items():
                c = QColor(globals()[k])
                b.setText(c.name().upper())
                b.setStyleSheet(f"QPushButton {{ background: {c.name()}; border: 1px solid {BORDER}; border-radius: 6px;"
                                f" color: {'#000000' if c.lightness() > 110 else '#a8a8a8'}; }}")

        for label, k in EDIT_KEYS:
            card, h = self._card(label)
            b = QPushButton(); b.setFixedSize(80, 24); b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, l=label, k=k: self._pick_color(l, k))
            btns[k] = b
            h.addWidget(b); lay.addWidget(card)

        def reset():
            e.custom.pop(e.theme, None)
            self._refresh_theme()
            self.edit_colors()

        row = QHBoxLayout()
        b_reset, b_close = QPushButton("Reset theme"), QPushButton("Close")
        for b in (b_reset, b_close):
            b.setMinimumSize(90, 26); b.setAutoDefault(False)
        b_reset.clicked.connect(reset); b_close.clicked.connect(dlg.accept)
        row.addStretch(); row.addWidget(b_reset); row.addWidget(b_close)
        lay.addStretch(); lay.addLayout(row)
        paint()
        self._present(dlg)

    def show_metrics(self):
        """Beta: listening stats - now a page in the main window (Window.show_metrics), not a
        separate popup dialog."""
        self.win.show_metrics()
        self.win.show(); self.win.raise_(); self.win.activateWindow()

    # ----- shortcuts
    def apply_hotkeys(self):
        failed = self.hk.register(self.eng.keys)
        if failed:
            self.tray.showMessage("Shortcut unavailable", "Already used by another app: " + ", ".join(failed),
                                  QSystemTrayIcon.Warning, 5000)

    def edit_shortcuts(self):
        e = self.eng
        dlg = QDialog(None, Qt.WindowStaysOnTopHint | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        dlg.setWindowTitle("Shortcuts (global, Alt + key)")
        dlg.own_scroll = True
        lay = QVBoxLayout(dlg); lay.setContentsMargins(10, 8, 6, 10); lay.setSpacing(4)
        area = QScrollArea(); area.setWidgetResizable(True); area.setFrameShape(QFrame.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget(); body.setObjectName("page")
        cards = QVBoxLayout(body); cards.setContentsMargins(0, 0, 4, 0); cards.setSpacing(4)
        combos = {}
        for act, label in ACTIONS:
            card, h = self._card(label)
            cb = QComboBox(); cb.setFixedWidth(95)
            cb.addItem("None"); cb.addItems(list(VK))
            cb.setCurrentText(e.keys.get(act) or "None")
            cb.setFocusPolicy(Qt.StrongFocus); cb.wheelEvent = lambda ev: ev.ignore()   # scroll the list, not the key
            combos[act] = cb
            alt = QLabel("Alt +"); alt.setObjectName("muted")
            h.addWidget(alt); h.addWidget(cb); cards.addWidget(card)
        area.setWidget(body); area.viewport().setStyleSheet("background: transparent;")
        area.setStyleSheet("QScrollArea { background: transparent; }")
        lay.addWidget(area, 1)
        status = QLabel(""); status.setObjectName("muted")
        lay.addWidget(status)

        def values():
            return {a: ("" if c.currentText() == "None" else c.currentText()) for a, c in combos.items()}

        def save():
            v = values()
            used = [x for x in v.values() if x]
            if len(used) != len(set(used)):
                status.setText("Each key can only be used for one action.")
                return
            e.keys = v
            e.save()
            self.apply_hotkeys()
            dlg.accept()

        def defaults():
            for a, c in combos.items():
                c.setCurrentText(DEFAULT_KEYS.get(a) or "None")

        row = QHBoxLayout()
        b_def, b_cancel, b_ok = QPushButton("Reset to defaults"), QPushButton("Cancel"), QPushButton("Save")
        b_ok.setObjectName("accent"); b_ok.setStyleSheet(f"QPushButton {{ color: {DARK}; font-weight: 700; }}")
        b_def.setMinimumWidth(108)
        for b in (b_def, b_cancel, b_ok):
            b.setMinimumHeight(26); b.setMinimumWidth(max(b.minimumWidth(), 64)); b.setAutoDefault(False)
        b_def.clicked.connect(defaults); b_cancel.clicked.connect(dlg.reject); b_ok.clicked.connect(save)
        row.addWidget(b_def); row.addStretch(); row.addWidget(b_cancel); row.addWidget(b_ok)
        lay.addLayout(row)
        self._present(dlg)

    def _hotkey(self, a):
        e, pp = self.eng, self.win.player
        if a == "play":
            e.toggle()
        elif a == "next":
            e.next()
        elif a == "prev":
            e.prev()
        elif a == "vol_up":
            pp.vol.setValue(min(100, pp.vol.value() + 5))
        elif a == "vol_down":
            pp.vol.setValue(max(0, pp.vol.value() - 5))
        elif a == "mute":
            if pp.vol.value() > 0:
                self._premute = pp.vol.value()
                pp.vol.setValue(0)
            else:
                pp.vol.setValue(self._premute or 60)
        elif a == "shuffle":
            pp.b_shuf.toggle()
        elif a == "repeat":
            pp.cycle_repeat()
        elif a == "show":
            self.win.toggle_player()
        elif self.win.docked() and a in ("search", "tab1", "tab2", "tab3"):
            self.win.hide()
            self.win.dock.toggle_page({"tab1": "player", "tab2": "queue"}.get(a, "search"))
        elif a == "search":
            self.win.show_search()
        elif a == "tab1":
            self.win.show_player()
        elif a == "tab2":
            self.win.show_queue()
        elif a == "tab3":
            self.win.show_search()

    # ----- yt-dlp auto-update
    def check_update(self, manual=False):
        if self.upd_worker is not None and self.upd_worker.isRunning():
            return
        if not manual and time.time() - self._last_upd < 600:
            return
        self._last_upd = time.time()
        w = UpdateWorker(manual)
        w.result.connect(lambda st, info, w=w: self.on_update(w, st, info))
        self.upd_worker = w
        w.start()

    def on_update(self, w, status, info):
        if status in ("updated", "pending"):
            self.apply_ytdlp(info)
        elif w.manual and status == "current":
            self.tray.showMessage("yt-dlp", f"Already up to date ({YTDLP_VERSION})", QSystemTrayIcon.Information, 3000)
        elif w.manual and status == "failed":
            self.tray.showMessage("yt-dlp update failed", elide(info, 120), QSystemTrayIcon.Warning, 5000)

    def apply_ytdlp(self, tag, tries=0):
        zp = _UPD_DIR / f"yt-dlp-{tag}.zip"
        if not zp.exists() or _vkey(tag) <= _vkey(YTDLP_VERSION):
            return
        if self.win.search.jobs and tries < 40:        # never swap while a search/download is running
            QTimer.singleShot(15000, lambda: self.apply_ytdlp(tag, tries + 1))
            return
        if hot_swap_ytdlp(zp):
            self.tray.showMessage("yt-dlp updated", f"Now using {YTDLP_VERSION}", QSystemTrayIcon.Information, 3000)
        elif tag not in self._swap_failed:
            self._swap_failed.add(tag)
            self.tray.showMessage("yt-dlp update downloaded", "It will be used the next time TrayTune starts.",
                                  QSystemTrayIcon.Information, 4000)

    def set_autostart(self, on):
        ok = autostart_set(bool(on))
        if ok:
            msg = "TrayTune will start when you sign in to Windows" if on else "TrayTune will no longer start with Windows"
        else:
            msg = "Could not change the startup setting"
        self.tray.showMessage(APP_NAME, msg, QSystemTrayIcon.Information if ok else QSystemTrayIcon.Warning, 3500)

    def add_folder(self):
        d = self.win.run_dialog(lambda: QFileDialog.getExistingDirectory(None, "Add folder", str(LIB_DIR)))
        if d:
            self.eng.add(sorted(Path(d).rglob("*")))

    def open_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(LIB_DIR)))

    def _ensure_tray_icon(self):
        """At sign-in the taskbar can appear after us: re-add the icon until Windows shows it (gives up after ~2 min)."""
        self._tray_checks += 1
        if not self.tray.geometry().isEmpty() or self._tray_checks > 24:
            self._tray_timer.stop()
            return
        self.tray.hide()
        self.tray.show()

    def run(self):
        if not self.locked:
            if not AUTOSTART_MODE:
                QMessageBox.information(None, "TrayTune", "TrayTune is already running (check the system tray).")
            return 0
        if not QSystemTrayIcon.isSystemTrayAvailable() and not AUTOSTART_MODE:
            QMessageBox.critical(None, "TrayTune", "No system tray available on this desktop.")
            return 1
        if AUTOSTART_MODE:
            self._tray_checks = 0
            self._tray_timer = QTimer(self.app)
            self._tray_timer.setInterval(5000)
            self._tray_timer.timeout.connect(self._ensure_tray_icon)
            QTimer.singleShot(6000, self._tray_timer.start)
        return self.app.exec()


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if "--selftest" in argv:                       # everything above imported fine -> the exe is healthy
        return 0
    if "--enable-autostart" in argv or "--disable-autostart" in argv:
        return 0 if autostart_set("--enable-autostart" in argv) else 1
    return TrayApp().run()


if __name__ == "__main__":
    sys.exit(main())
