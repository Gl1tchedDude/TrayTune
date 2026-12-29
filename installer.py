"""
TrayTune version 1.1 - Installer, built into Installer.exe by build_installer.bat

This is a SEPARATE small app from traytune.py. It is not TrayTune itself - it is a
one-file installer that carries a full copy of the already-built TrayTune app (whatever
is in dist\\traytune when build_installer.bat runs) baked inside it, so a person who
downloads Installer.exe from a GitHub release needs nothing else: no Python, no pip,
no PyInstaller. They double-click it, it copies TrayTune to their account, adds a
Start Menu entry, asks about Start with Windows, and launches it.

Run it again later (same file) to repair or update an existing install.

Uninstall: Start Menu > "Uninstall Tray Tune", or run this same exe with --uninstall.

Switches:
  --uninstall   remove TrayTune for this Windows account, then exit (used by the
                Start Menu uninstall shortcut created at install time)
  --silent      install with the default settings and no window (no uninstall use)
"""
import ctypes
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path

APP_NAME = "TrayTune"
APP_VERSION = "1.1.0"
DISPLAY_EXE = "traytune.exe"
UNINSTALL_EXE = "Uninstall traytune.exe"
ICON_NAME = "TrayTune.ico"
INSTALL_DIR = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "traytune"
PROGRAMS_DIR = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
RUN_KEY = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run"
STARTUP_APPROVED_KEY = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"

NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

# Same colours as the TrayTune tray icon (Spotify green circle, black play triangle)
BG = "#161616"
PANEL = "#1f1f1f"
BORDER = "#2e2e2e"
TEXT = "#f2f2f2"
MUTED = "#9a9a9a"
ACCENT = "#1ed760"
ACCENT_HI = "#4be382"
DARK = "#000000"
SUCCESS = "#53e076"
ERROR = "#ff6b6b"

FONT_TITLE = ("Segoe UI", 16, "bold")
FONT_BODY = ("Segoe UI", 10)
FONT_SMALL = ("Segoe UI", 9)
FONT_BTN = ("Segoe UI", 10, "bold")


def run(cmd, **kw):
    return subprocess.run(cmd, creationflags=NO_WINDOW, capture_output=True, text=True, **kw)


def bundled_root() -> Path:
    """Where PyInstaller unpacked the embedded files for this run."""
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def bundled_app_dir() -> Path:
    """Where PyInstaller unpacked the embedded 'app' folder for this run."""
    return bundled_root() / "app"


def this_exe() -> Path:
    """Path to the running Installer.exe (or this script, when not frozen)."""
    return Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve()


def unblock_files(folder: Path):
    """Remove the 'downloaded from the internet' flag Windows puts on extracted files."""
    for p in folder.rglob("*"):
        if p.is_file():
            try:
                os.remove(str(p) + ":Zone.Identifier")
            except OSError:
                pass


def install(report, cancel=None) -> Path:
    src = bundled_app_dir()
    if not src.is_dir():
        raise RuntimeError("The app files were not found inside this installer.")
    report("Closing a running copy\u2026", 2)
    run(["taskkill", "/f", "/im", DISPLAY_EXE])
    time.sleep(1)

    fresh = not (INSTALL_DIR / DISPLAY_EXE).exists()
    files = [p for p in src.rglob("*") if p.is_file()]
    total = sum(p.stat().st_size for p in files) or 1
    done = 0
    for p in files:
        if cancel is not None and cancel.is_set() and fresh:
            shutil.rmtree(INSTALL_DIR, ignore_errors=True)
            raise RuntimeError("Installation cancelled.")
        target = INSTALL_DIR / p.relative_to(src)
        target.parent.mkdir(parents=True, exist_ok=True)
        report("Extracting runtime & yt-dlp\u2026" if "yt" in str(p).lower() else "Copying app files\u2026",
               5 + int(80 * done / total))
        shutil.copy2(p, target)
        done += p.stat().st_size

    report("Adding the uninstaller\u2026", 86)
    try:
        shutil.copy2(this_exe(), INSTALL_DIR / UNINSTALL_EXE)
    except OSError:
        pass  # not fatal - the Start Menu uninstall entry just won't work if this fails
    unblock_files(INSTALL_DIR)
    return INSTALL_DIR / DISPLAY_EXE


def desktop_link(name: str) -> str:
    """PowerShell expression for a shortcut on the real Desktop (which OneDrive may have moved)."""
    return "(Join-Path ([Environment]::GetFolderPath('Desktop')) '" + name + ".lnk')"


def make_shortcut(name: str, target: Path, args: str, desktop: bool = False):
    link = desktop_link(name) if desktop else "'" + str(PROGRAMS_DIR / f"{name}.lnk").replace("'", "''") + "'"
    ps = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut(" + link + "); "
        "$s.TargetPath = '" + str(target) + "'; "
        "$s.Arguments = '" + args + "'; "
        "$s.WorkingDirectory = '" + str(target.parent) + "'; "
        "$s.Description = '" + name + "'; $s.Save()"
    )
    run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps])


def remove_shortcut(name: str):
    try:
        (PROGRAMS_DIR / f"{name}.lnk").unlink(missing_ok=True)
    except OSError:
        pass


def set_autostart(target: Path, enable: bool):
    flag = "--enable-autostart" if enable else "--disable-autostart"
    run([str(target), flag])


def launch(target: Path):
    subprocess.Popen([str(target)], cwd=str(target.parent))


def schedule_self_cleanup(folder: Path, extra_file: Path):
    """
    Deletes `folder` after this process exits. Used for uninstall: Windows will not let
    us delete our own running exe (copied inside `folder`), so a tiny detached helper
    waits for us to exit first, then removes the folder, then deletes itself.
    """
    helper = Path(os.environ["TEMP"]) / "traytune_uninstall_cleanup.bat"
    pid = os.getpid()
    helper.write_text(
        "@echo off\r\n"
        ":wait\r\n"
        f'tasklist /fi "PID eq {pid}" | find "{pid}" >nul\r\n'
        "if not errorlevel 1 (\r\n"
        "    timeout /t 1 /nobreak >nul\r\n"
        "    goto wait\r\n"
        ")\r\n"
        f'if exist "{extra_file}" del /f /q "{extra_file}" >nul 2>nul\r\n'
        f'rd /s /q "{folder}" >nul 2>nul\r\n'
        'del /f /q "%~f0"\r\n',
        encoding="utf-8",
    )
    subprocess.Popen(["cmd", "/c", str(helper)], creationflags=NO_WINDOW)


def do_install(report, autostart: bool, desktop: bool = True, cancel=None) -> Path:
    exe = install(report, cancel)
    report("Creating shortcuts\u2026", 90)
    make_shortcut("Tray Tune", exe, "")
    make_shortcut("Uninstall Tray Tune", exe.parent / UNINSTALL_EXE, "--uninstall")
    if desktop:
        make_shortcut("Tray Tune", exe, "", desktop=True)
    report("Setting Start with Windows\u2026", 95)
    set_autostart(exe, autostart)
    report("Done", 100)
    return exe


def uninstall(log, wipe: bool = False):
    log("Closing Tray Tune...")
    run(["taskkill", "/f", "/im", DISPLAY_EXE])

    log("Removing Start with Windows...")
    run(["reg", "delete", RUN_KEY, "/v", "traytune", "/f"])
    run(["reg", "delete", STARTUP_APPROVED_KEY, "/v", "traytune", "/f"])

    log("Removing Start Menu entries...")
    remove_shortcut("Tray Tune")
    remove_shortcut("Uninstall Tray Tune")
    run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
         "Remove-Item " + desktop_link("Tray Tune") + " -ErrorAction SilentlyContinue"])

    if wipe:
        log("Deleting settings and downloaded music...")
        (Path.home() / ".traytune.json").unlink(missing_ok=True)
        shutil.rmtree(Path.home() / "Music" / APP_NAME, ignore_errors=True)

    log("Removing the signing certificate...")
    ps = (
        "foreach ($s in 'My','Root','TrustedPublisher') { "
        "Get-ChildItem ('Cert:\\CurrentUser\\' + $s) | "
        "Where-Object { $_.FriendlyName -eq 'Tray Tune local signing' } | "
        "Remove-Item -ErrorAction SilentlyContinue }"
    )
    run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps])

    log("Removing program files...")
    running_from = this_exe()
    if running_from.parent == INSTALL_DIR:
        # We are the copy inside INSTALL_DIR - hand off the final delete to a helper
        # that waits for us to exit, since Windows can't delete a running exe.
        schedule_self_cleanup(INSTALL_DIR, running_from)
    else:
        shutil.rmtree(INSTALL_DIR, ignore_errors=True)


# ------------------------------------------------------------------------ GUI ----
def enable_dpi_awareness():
    """Stops Windows blurring the window on high-DPI screens."""
    if os.name == "nt":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass


def read_license() -> str:
    """The LICENSE file bundled into Installer.exe by build_installer.bat."""
    try:
        return (bundled_root() / "LICENSE").read_text(encoding="utf-8")
    except OSError:
        return "License text was not found in this installer."


def _mix(a, b, t):
    return "#%02x%02x%02x" % tuple(round(int(a[i:i + 2], 16) * (1 - t) + int(b[i:i + 2], 16) * t) for i in (1, 3, 5))


def rounded_image(master, w, h, r, fill, bg, border=None):
    """A smooth-cornered rectangle. Tk has no anti-aliasing, so the corner pixels are blended by hand."""
    img = tk.PhotoImage(master=master, width=w, height=h)
    edge = border or fill

    def pixel(x, y):
        dx = max(r - (x + 0.5), (x + 0.5) - (w - r), 0)
        dy = max(r - (y + 0.5), (y + 0.5) - (h - r), 0)
        if dx and dy:
            d = r - (dx * dx + dy * dy) ** 0.5            # distance inside the corner curve
        else:
            d = min(x + 0.5, w - x - 0.5, y + 0.5, h - y - 0.5)
        colour = _mix(edge, fill, max(0.0, min(1.0, d - 0.5)))
        return _mix(bg, colour, max(0.0, min(1.0, d + 0.5)))

    middle = None
    for y in range(h):
        if r + 1 <= y < h - r - 1:
            middle = middle or "{" + " ".join(pixel(x, y) for x in range(w)) + "}"
            img.put(middle, to=(0, y))
        else:
            img.put("{" + " ".join(pixel(x, y) for x in range(w)) + "}", to=(0, y))
    return img


class Frameless(tk.Tk):
    """A window with no Windows title bar: it draws its own bar, which also drags the window."""
    width, height, bar_title = 470, 390, f"{APP_NAME} Setup"
    BAR_H = 32

    def __init__(self):
        super().__init__()
        self.withdraw()
        self.k = self.winfo_fpixels("1i") / 96.0          # display scaling (1.0, 1.25, 1.5 ...)
        self.title(self.bar_title)
        ico = bundled_root() / ICON_NAME
        if ico.exists():
            try:
                self.iconbitmap(default=str(ico))         # taskbar icon
            except tk.TclError:
                pass
        self.overrideredirect(True)
        w, h = self.S(self.width), self.S(self.height)
        self.geometry(f"{w}x{h}+{(self.winfo_screenwidth() - w) // 2}+{(self.winfo_screenheight() - h) // 2}")
        self.c = tk.Canvas(self, width=w, height=h, bg=BG, highlightthickness=0, bd=0)
        self.c.pack()
        self.images, self.actions, self._grab = {}, {}, None
        self.c.bind("<ButtonPress-1>", self._press)
        self.c.bind("<B1-Motion>", self._drag)
        self.bind("<Escape>", lambda e: self.close())
        self.deiconify()
        self.after(10, self._show_on_taskbar)

    def S(self, v):
        return int(round(v * self.k))

    def close(self):
        self.destroy()

    def _hwnd(self):
        return ctypes.windll.user32.GetParent(self.winfo_id())

    def _show_on_taskbar(self):
        if os.name != "nt":
            return
        user32, hwnd = ctypes.windll.user32, self._hwnd()
        style = user32.GetWindowLongW(hwnd, -20)
        user32.SetWindowLongW(hwnd, -20, (style & ~0x80) | 0x40000)      # not a tool window: an app window
        try:                                                             # Windows 11: rounded corners
            pref = ctypes.c_int(2)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref), 4)
        except Exception:
            pass
        self.withdraw()
        self.after(10, self.deiconify)

    def minimise(self):
        if os.name == "nt":
            ctypes.windll.user32.ShowWindow(self._hwnd(), 6)

    def _press(self, e):
        self._grab = (e.x_root - self.winfo_x(), e.y_root - self.winfo_y()) if e.y < self.S(self.BAR_H) else None

    def _drag(self, e):
        if self._grab:
            self.geometry(f"+{e.x_root - self._grab[0]}+{e.y_root - self._grab[1]}")

    # ----- drawing (coordinates are the design's own pixels)
    def box(self, x, y, w, h, r, fill, bg, border=None, tag=""):
        key = (self.S(w), self.S(h), self.S(r), fill, bg, border)
        if key not in self.images:
            self.images[key] = rounded_image(self, *key)
        return self.c.create_image(self.S(x), self.S(y), image=self.images[key], anchor="nw", tags=tag)

    def text(self, x, y, value, size=10, colour=TEXT, bold=False, anchor="w", width=0, tag=""):
        font = ("Segoe UI", -self.S(size * 1.33), "bold" if bold else "normal")
        return self.c.create_text(self.S(x), self.S(y), text=value, font=font, fill=colour, anchor=anchor,
                                  width=self.S(width) if width else 0, tags=tag)

    def clickable(self, tag, command, hover=None):
        self.c.tag_bind(tag, "<ButtonRelease-1>", lambda e: command())
        self.c.tag_bind(tag, "<Enter>", lambda e: (self.c.config(cursor="hand2"), hover and hover(True)))
        self.c.tag_bind(tag, "<Leave>", lambda e: (self.c.config(cursor=""), hover and hover(False)))

    def button(self, x, y, w, label, command, primary=True, tag=None):
        tag = tag or "b_" + label.replace(" ", "_")
        fills = (ACCENT, ACCENT_HI) if primary else (PANEL, BORDER)
        edge = None if primary else BORDER

        # Draw once and only swap the picture on hover. Deleting and recreating the item under the
        # pointer fires <Enter> again, which redraws forever and freezes the window.
        face = self.box(x, y, w, 34, 9, fills[0], BG, edge, tag)
        normal = self.c.itemcget(face, "image")
        spare = self.box(x, y, w, 34, 9, fills[1], BG, edge)
        hot_image = self.c.itemcget(spare, "image")
        self.c.delete(spare)
        self.text(x + w / 2, y + 17, label, 10, DARK if primary else TEXT, True, "center", tag=tag)
        self.clickable(tag, command, lambda on: self.c.itemconfig(face, image=hot_image if on else normal))

    def checkbox(self, x, y, label, value, command, colour=TEXT):
        tag = f"cb_{int(y)}"

        def draw():
            self.c.delete(tag)
            self.box(x, y - 8, 16, 16, 4, ACCENT if value() else BG, PANEL, None if value() else BORDER, tag)
            if value():
                self.c.create_line(*(self.S(v) for v in (x + 4, y, x + 7, y + 3, x + 12, y - 3)),
                                   fill=DARK, width=max(2, self.S(2)), tags=tag)
            self.text(x + 26, y, label, 10, colour, tag=tag)

        draw()
        self.clickable(tag, lambda: (command(), draw() if self.c.winfo_exists() else None))

    def chrome(self):
        """Clears the page and draws the fake title bar with minimise and close."""
        self.c.delete("all")
        w = self.width
        self.c.create_rectangle(0, 0, self.S(w), self.S(self.BAR_H), fill=PANEL, outline="")
        self.c.create_line(0, self.S(self.BAR_H), self.S(w), self.S(self.BAR_H), fill=BORDER)
        self.text(12, self.BAR_H / 2, self.bar_title, 9, MUTED)
        for tag, x, glyph, cmd, hot in (("min", w - 64, "\u2014", self.minimise, BORDER),
                                        ("x", w - 32, "\u2715", self.close, "#c42b1c")):
            rect = self.c.create_rectangle(self.S(x), 0, self.S(x + 32), self.S(self.BAR_H), fill=PANEL,
                                           outline="", tags=tag)
            self.text(x + 16, self.BAR_H / 2, glyph, 9, TEXT, anchor="center", tag=tag)
            self.clickable(tag, cmd, lambda on, r=rect, h=hot: self.c.itemconfig(r, fill=h if on else PANEL))
        self.c.create_rectangle(0, 0, self.S(w) - 1, self.S(self.height) - 1, outline=BORDER)

    def header(self, title, subtitle):
        self.chrome()
        self.box(24, 54, 62, 62, 31, ACCENT, BG)          # the TrayTune tray icon
        k = 62 / 64
        self.c.create_polygon(*(self.S(v) for v in (24 + 23 * k, 54 + 15 * k, 24 + 23 * k, 54 + 45 * k,
                                                     24 + 47 * k, 54 + 30 * k + 2)), fill=DARK, outline="")
        self.text(101, 73, title, 16, TEXT, True)
        self.text(101, 90, subtitle, 9, MUTED, anchor="nw", width=self.width - 115)
        self.c.create_line(self.S(24), self.S(134), self.S(self.width - 24), self.S(134), fill=BORDER)


class LicenseViewer(tk.Toplevel):
    """Read-only licence window with the same kind of title bar."""

    def __init__(self, parent):
        super().__init__(parent)
        self.overrideredirect(True)
        S = parent.S
        self.geometry(f"{S(445)}x{S(410)}+{parent.winfo_x() + S(12)}+{parent.winfo_y()}")
        self.configure(bg=BG, highlightthickness=1, highlightbackground=BORDER)
        bar = tk.Frame(self, bg=PANEL, height=S(32))
        bar.pack(fill="x")
        bar.pack_propagate(False)
        title = tk.Label(bar, text=f"{APP_NAME} License", bg=PANEL, fg=MUTED, font=("Segoe UI", 9))
        title.pack(side="left", padx=S(12))
        x = tk.Label(bar, text="\u2715", bg=PANEL, fg=TEXT, width=4, cursor="hand2")
        x.pack(side="right", fill="y")
        x.bind("<Button-1>", lambda e: self.destroy())
        grab = []
        for widget in (bar, title):
            widget.bind("<ButtonPress-1>", lambda e: grab.__setitem__(
                slice(None), [e.x_root - self.winfo_x(), e.y_root - self.winfo_y()]))
            widget.bind("<B1-Motion>", lambda e: self.geometry(f"+{e.x_root - grab[0]}+{e.y_root - grab[1]}"))
        tk.Button(self, text="Close", command=self.destroy, bg=ACCENT, fg=DARK, activebackground=ACCENT_HI,
                  relief="flat", bd=0, font=("Segoe UI", 10, "bold"), padx=S(18), pady=S(5),
                  cursor="hand2").pack(side="bottom", anchor="e", padx=S(16), pady=S(12))
        body = tk.Text(self, wrap="word", bg=PANEL, fg=TEXT, font=("Segoe UI", 9), relief="flat", bd=0,
                       padx=S(12), pady=S(10), highlightthickness=0)
        body.pack(fill="both", expand=True, padx=S(16), pady=(S(14), 0))
        body.insert("1.0", read_license())
        body.config(state="disabled")
        self.lift()
        self.focus_force()
        self.bind("<Escape>", lambda e: self.destroy())


class Task(Frameless):
    """Runs slow work on a thread and shows real progress."""
    busy = cancellable = False

    def close(self):
        if not self.busy:
            self.destroy()
        elif self.cancellable:
            self.cancel.set()

    def progress_page(self, title, subtitle, path):
        self.header(title, subtitle)
        self.box(24, 152, self.width - 48, 96, 10, PANEL, BG, BORDER)
        self.step = self.text(40, 176, "Starting\u2026", 10, TEXT, True)
        self.pct = self.text(self.width - 40, 176, "0%", 10, ACCENT, True, "e")
        self.c.create_rectangle(self.S(40), self.S(195), self.S(self.width - 40), self.S(200), fill=BG, outline="")
        self.bar = self.c.create_rectangle(self.S(40), self.S(195), self.S(40), self.S(200), fill=ACCENT, outline="")
        self.text(40, 224, path, 9, MUTED)

    def run_task(self, work, done, failed):
        self.busy, self.q, self.cancel = True, queue.Queue(), threading.Event()

        def report(label, percent):
            self.q.put(("progress", (label, percent)))

        def runner():
            try:
                self.q.put(("ok", work(report, self.cancel)))
            except Exception as e:
                self.q.put(("err", str(e) or repr(e)))

        threading.Thread(target=runner, daemon=True).start()
        self._poll(done, failed)

    def _poll(self, done, failed):
        while not self.q.empty():
            kind, val = self.q.get()
            if kind == "progress":
                label, percent = val
                self.c.itemconfig(self.step, text=label)
                self.c.itemconfig(self.pct, text=f"{percent}%")
                self.c.coords(self.bar, self.S(40), self.S(195),
                              self.S(40 + (self.width - 80) * percent / 100), self.S(200))
            else:
                self.busy = False
                return (done if kind == "ok" else failed)(val)
        self.after(50, self._poll, done, failed)

    def message_page(self, title, subtitle, head, detail, button, command):
        self.header(title, subtitle)
        self.box(24, 152, self.width - 48, 84, 10, PANEL, BG, BORDER)
        self.text(40, 177, head, 10, TEXT, True, width=self.width - 80)
        self.text(40, 208, detail, 9, MUTED, width=self.width - 80)
        self.button(self.width - 184, self.height - 58, 160, button, command)


class InstallWindow(Task):
    width, height = 470, 390

    def __init__(self):
        super().__init__()
        self.autostart, self.desktop = True, True
        self.options()

    def options(self):
        self.header(f"Install {APP_NAME}", f"Version 1.1 \u00b7 sets up {APP_NAME} for your Windows account")
        self.text(24, 158, "No admin rights needed.", 9, MUTED)
        self.box(24, 178, self.width - 48, 100, 10, PANEL, BG, BORDER)
        self.checkbox(38, 201, f"Start {APP_NAME} automatically with Windows", lambda: self.autostart,
                      lambda: setattr(self, "autostart", not self.autostart))
        self.checkbox(38, 228, "Create Desktop shortcut", lambda: self.desktop,
                      lambda: setattr(self, "desktop", not self.desktop))
        self.checkbox(38, 255, "View license agreement", lambda: False, lambda: LicenseViewer(self), MUTED)
        self.button(self.width - 116, self.height - 58, 92, "Install", self.start)
        self.button(self.width - 208, self.height - 58, 80, "Cancel", self.destroy, primary=False)

    def start(self):
        fresh = not (INSTALL_DIR / DISPLAY_EXE).exists()
        self.cancellable = fresh                      # stopping an update halfway would break the old copy
        self.progress_page(f"Installing {APP_NAME}\u2026", "Copying files to your Windows user profile",
                           rf"%LOCALAPPDATA%\Programs\{INSTALL_DIR.name}\{DISPLAY_EXE}")
        if fresh:
            self.button(self.width - 116, self.height - 58, 92, "Cancel", self.close, primary=False)
        auto, desk = self.autostart, self.desktop
        self.run_task(lambda report, cancel: do_install(report, auto, desk, cancel), self.ready, self.failed)

    def ready(self, exe):
        self.message_page(f"{APP_NAME} is ready", f"{APP_NAME} version 1.1 has been installed for your account.",
                          "Look for the \u266a icon in your Windows system tray.",
                          "Press Alt+O anytime to show or hide the player.",
                          f"Launch {APP_NAME}", lambda: (launch(exe), self.destroy()))

    def failed(self, message):
        self.message_page("Install stopped", "Nothing else was changed after this point.", message,
                          "Close TrayTune if it is running, then try again.", "Close", self.destroy)


class UninstallWindow(Task):
    width, height, bar_title = 470, 290, f"{APP_NAME} Uninstall"

    def __init__(self):
        super().__init__()
        self.wipe = False
        self.header(f"Uninstall {APP_NAME}", f"Removes {APP_NAME} version 1.1 from your Windows account.")
        self.box(24, 150, self.width - 48, 40, 9, PANEL, BG, BORDER)
        self.checkbox(38, 170, rf"Also delete settings and everything in Music\{APP_NAME}", lambda: self.wipe,
                      lambda: setattr(self, "wipe", not self.wipe))
        self.button(self.width - 132, self.height - 58, 108, "Uninstall", self.start)
        self.button(self.width - 226, self.height - 58, 82, "Cancel", self.destroy, primary=False)

    def start(self):
        wipe = self.wipe
        self.header(f"Uninstalling {APP_NAME}\u2026", "This only takes a moment.")
        self.busy, self.q = True, queue.Queue()

        def runner():
            try:
                uninstall(print, wipe)
                self.q.put(("ok", None))
            except Exception as e:
                self.q.put(("err", str(e)))

        threading.Thread(target=runner, daemon=True).start()
        self._poll(self.removed, self.failed)

    def removed(self, _):
        self.header(f"{APP_NAME} has been removed", "You can close this window.")
        self.button(self.width - 132, self.height - 58, 108, "Close", self.destroy)

    def failed(self, message):
        self.header("Uninstall failed", message)
        self.button(self.width - 132, self.height - 58, 108, "Close", self.destroy)


# ------------------------------------------------------------------ entry point ----
def main():
    args = sys.argv[1:]
    if "--silent" in args:
        launch(do_install(lambda label, pct: None, autostart=True))
        return
    enable_dpi_awareness()
    (UninstallWindow() if "--uninstall" in args else InstallWindow()).mainloop()


if __name__ == "__main__":
    main()
