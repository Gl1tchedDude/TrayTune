"""
TrayTune Installer  -  built into Installer.exe by build_installer.bat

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
from tkinter import ttk
from pathlib import Path

APP_NAME = "TrayTune"
DISPLAY_EXE = "traytune.exe"
UNINSTALL_EXE = "Uninstall traytune.exe"
ICON_NAME = "TrayTune.ico"
INSTALL_DIR = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "traytune"
PROGRAMS_DIR = Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
RUN_KEY = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run"
STARTUP_APPROVED_KEY = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"

NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

# Same colours as the TrayTune tray icon (orange circle, dark play triangle)
BG = "#161616"
PANEL = "#1f1f1f"
BORDER = "#2e2e2e"
TEXT = "#f2f2f2"
MUTED = "#9a9a9a"
ACCENT = "#d97757"
ACCENT_HI = "#e88a6b"
DARK = "#1a1a1a"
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


def install(log) -> Path:
    src = bundled_app_dir()
    if not src.is_dir():
        raise RuntimeError("The app files were not found inside this installer.")

    log("Closing a running copy if there is one...")
    run(["taskkill", "/f", "/im", DISPLAY_EXE])
    time.sleep(1)

    log(f"Installing {APP_NAME} to {INSTALL_DIR} ...")
    INSTALL_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, INSTALL_DIR, dirs_exist_ok=True)

    log("Adding the uninstaller...")
    try:
        shutil.copy2(this_exe(), INSTALL_DIR / UNINSTALL_EXE)
    except OSError:
        pass  # not fatal - the Start Menu uninstall entry just won't work if this fails

    unblock_files(INSTALL_DIR)
    return INSTALL_DIR / DISPLAY_EXE


def make_shortcut(name: str, target: Path, args: str, log):
    log(f"Adding '{name}' to the Start Menu...")
    link = PROGRAMS_DIR / f"{name}.lnk"
    ps = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut('" + str(link) + "'); "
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


def set_autostart(target: Path, enable: bool, log):
    log("Turning Start with Windows " + ("on" if enable else "off") + " ...")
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


def do_install(log, autostart: bool) -> Path:
    exe = install(log)
    make_shortcut("Tray Tune", exe, "", log)
    make_shortcut("Uninstall Tray Tune", exe.parent / UNINSTALL_EXE, "--uninstall", log)
    set_autostart(exe, autostart, log)
    log("Starting Tray Tune...")
    launch(exe)
    return exe


def uninstall(log):
    log("Closing Tray Tune...")
    run(["taskkill", "/f", "/im", DISPLAY_EXE])

    log("Removing Start with Windows...")
    run(["reg", "delete", RUN_KEY, "/v", "traytune", "/f"])
    run(["reg", "delete", STARTUP_APPROVED_KEY, "/v", "traytune", "/f"])

    log("Removing Start Menu entries...")
    remove_shortcut("Tray Tune")
    remove_shortcut("Uninstall Tray Tune")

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


def make_button(parent, text, cmd, primary=True):
    bg, fg, hover = (ACCENT, DARK, ACCENT_HI) if primary else (PANEL, TEXT, BORDER)
    b = tk.Button(
        parent, text=text, command=cmd, bg=bg, fg=fg,
        activebackground=hover, activeforeground=fg,
        relief="flat", bd=0, padx=22, pady=8, font=FONT_BTN,
        cursor="hand2", highlightthickness=0, disabledforeground=MUTED,
    )
    b.bind("<Enter>", lambda e: b.config(bg=hover) if b.cget("state") == "normal" else None)
    b.bind("<Leave>", lambda e: b.config(bg=bg) if b.cget("state") == "normal" else None)
    return b


def draw_logo(canvas, size=64):
    """Same design as the tray icon: orange circle with a dark play triangle."""
    k = size / 64.0
    canvas.create_oval(2 * k, 2 * k, 62 * k, 62 * k, fill=ACCENT, outline="")
    canvas.create_polygon(25 * k, 17 * k, 25 * k, 47 * k, 49 * k, 32 * k, fill=DARK, outline="")


def set_enabled(btn, on, primary=True):
    """Enable/disable a make_button() button, with a matching look."""
    on_bg, on_fg = (ACCENT, DARK) if primary else (PANEL, TEXT)
    btn.config(state="normal" if on else "disabled",
               bg=on_bg if on else PANEL, fg=on_fg if on else MUTED)


def read_license() -> str:
    """The LICENSE file bundled into Installer.exe by build_installer.bat."""
    try:
        return (bundled_root() / "LICENSE").read_text(encoding="utf-8")
    except OSError:
        return "License text was not found in this installer."


class ThemedWindow(tk.Tk):
    width, height = 480, 330

    def __init__(self, title: str, subtitle: str):
        super().__init__()
        self.title(title)
        self.configure(bg=BG)
        self.resizable(False, False)
        self.geometry(f"{self.width}x{self.height}")
        self._apply_icon()
        self._style_progressbar()

        # header: logo + title
        header = tk.Frame(self, bg=BG)
        header.pack(fill="x", padx=28, pady=(22, 16))
        logo = tk.Canvas(header, width=64, height=64, bg=BG, highlightthickness=0)
        logo.pack(side="left")
        draw_logo(logo)
        text_col = tk.Frame(header, bg=BG)
        text_col.pack(side="left", padx=(16, 0))
        tk.Label(text_col, text=title, font=FONT_TITLE, fg=TEXT, bg=BG, anchor="w").pack(fill="x")
        tk.Label(text_col, text=subtitle, font=FONT_SMALL, fg=MUTED, bg=BG, anchor="w").pack(fill="x")

        tk.Frame(self, bg=BORDER, height=1).pack(fill="x")

        # footer buttons - packed first (anchored to the bottom) so it always has room,
        # even if a subclass's body content grows and would otherwise push it off-screen
        self.footer = tk.Frame(self, bg=BG)
        self.footer.pack(side="bottom", fill="x", padx=28, pady=(0, 22))
        self.build_footer(self.footer)

        # body
        self.body = tk.Frame(self, bg=BG)
        self.body.pack(fill="both", expand=True, padx=28, pady=18)
        self.build_body(self.body)

        self.progress = ttk.Progressbar(self.body, style="Accent.Horizontal.TProgressbar",
                                        mode="determinate", maximum=100)
        self.progress.pack(fill="x", pady=(16, 6))
        self.status = tk.Label(self.body, text="", font=FONT_SMALL, fg=MUTED, bg=BG,
                               anchor="w", justify="left", wraplength=self.width - 60)
        self.status.pack(fill="x")

    # hooks for subclasses
    def build_body(self, parent):
        pass

    def build_footer(self, parent):
        pass

    def _apply_icon(self):
        ico = bundled_root() / ICON_NAME
        if ico.exists():
            try:
                self.iconbitmap(str(ico))   # title bar + taskbar: the real TrayTune icon
            except tk.TclError:
                pass

    def _style_progressbar(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Accent.Horizontal.TProgressbar", troughcolor=PANEL, background=ACCENT,
                        bordercolor=PANEL, lightcolor=ACCENT, darkcolor=ACCENT, thickness=6)

    def set_status(self, text, color=MUTED):
        self.status.config(text=text, fg=color)

    # background work, so the window stays responsive while files are copied
    def run_task(self, work, on_success, on_error):
        self.q = queue.Queue()
        self.progress.configure(mode="indeterminate")
        self.progress.start(12)

        def log(msg):
            self.q.put(("log", msg))

        def runner():
            try:
                self.q.put(("ok", work(log)))
            except Exception as e:
                self.q.put(("err", str(e) or repr(e)))

        threading.Thread(target=runner, daemon=True).start()
        self.after(60, self._poll, on_success, on_error)

    def _poll(self, on_success, on_error):
        while True:
            try:
                kind, val = self.q.get_nowait()
            except queue.Empty:
                break
            if kind == "log":
                self.set_status(val)
            elif kind == "ok":
                self.progress.stop()
                self.progress.configure(mode="determinate", value=100)
                on_success(val)
                return
            else:
                self.progress.stop()
                self.progress.configure(mode="determinate", value=0)
                on_error(val)
                return
        self.after(60, self._poll, on_success, on_error)


class LicenseViewer(tk.Toplevel):
    """A small read-only window, opened only if someone clicks 'View License'."""

    def __init__(self, parent):
        super().__init__(parent)
        self.title(f"{APP_NAME} License")
        self.configure(bg=BG)
        self.geometry("460x420")
        ico = bundled_root() / ICON_NAME
        if ico.exists():
            try:
                self.iconbitmap(str(ico))
            except tk.TclError:
                pass
        box = tk.Frame(self, bg=PANEL, highlightthickness=1, highlightbackground=BORDER)
        box.pack(fill="both", expand=True, padx=16, pady=16)
        scroll = tk.Scrollbar(box, orient="vertical")
        scroll.pack(side="right", fill="y")
        text = tk.Text(
            box, wrap="word", bg=PANEL, fg=TEXT, font=FONT_SMALL,
            relief="flat", bd=0, padx=10, pady=8, highlightthickness=0,
            yscrollcommand=scroll.set,
        )
        text.pack(side="left", fill="both", expand=True)
        scroll.config(command=text.yview)
        text.insert("1.0", read_license())
        text.config(state="disabled")
        make_button(self, "Close", self.destroy, primary=False).pack(pady=(0, 14))


class InstallWindow(ThemedWindow):
    width, height = 480, 400

    def __init__(self):
        super().__init__(f"Install {APP_NAME}", "Sets up TrayTune for your Windows account")

    def build_body(self, parent):
        tk.Label(
            parent,
            text=f"This installs {APP_NAME} for your Windows account only.\nNo admin rights needed.",
            font=FONT_BODY, fg=TEXT, bg=BG, anchor="w", justify="left",
        ).pack(fill="x")

        self.autostart = tk.BooleanVar(value=True)
        tk.Checkbutton(
            parent, text="Start Tray Tune automatically when I sign in", variable=self.autostart,
            font=FONT_BODY, fg=TEXT, bg=BG, activeforeground=TEXT, activebackground=BG,
            selectcolor=PANEL, highlightthickness=0, bd=0, anchor="w",
        ).pack(fill="x", pady=(14, 0))

        terms = tk.Frame(parent, bg=BG)
        terms.pack(fill="x", pady=(16, 0))
        tk.Label(
            terms, text="By clicking Install, you agree to the", font=FONT_SMALL,
            fg=MUTED, bg=BG,
        ).pack(side="left")
        link = tk.Label(
            terms, text=" license", font=(FONT_SMALL[0], FONT_SMALL[1], "underline"),
            fg=ACCENT_HI, bg=BG, cursor="hand2",
        )
        link.pack(side="left")
        tk.Label(terms, text=".", font=FONT_SMALL, fg=MUTED, bg=BG).pack(side="left")
        link.bind("<Button-1>", lambda e: LicenseViewer(self))

    def build_footer(self, parent):
        self.btn_install = make_button(parent, "Install", self.start_install)
        self.btn_install.pack(side="right")
        self.btn_cancel = make_button(parent, "Cancel", self.destroy, primary=False)
        self.btn_cancel.pack(side="right", padx=(0, 10))

    def start_install(self):
        set_enabled(self.btn_install, False)
        set_enabled(self.btn_cancel, False, primary=False)
        autostart = self.autostart.get()
        self.run_task(lambda log: do_install(log, autostart), self.on_installed, self.on_failed)

    def on_installed(self, _exe):
        self.set_status(f"Installed. {APP_NAME} is running in your system tray.", SUCCESS)
        self.btn_cancel.pack_forget()
        set_enabled(self.btn_install, True)
        self.btn_install.config(text="Finish", command=self.destroy)

    def on_failed(self, msg):
        self.set_status(f"Install failed: {msg}", ERROR)
        set_enabled(self.btn_install, True)
        set_enabled(self.btn_cancel, True, primary=False)


class UninstallWindow(ThemedWindow):
    width, height = 480, 300

    def __init__(self):
        super().__init__(f"Uninstall {APP_NAME}", "Removes TrayTune from your Windows account")

    def build_body(self, parent):
        tk.Label(
            parent,
            text="This removes Tray Tune, its Start Menu and Start with Windows entries,\n"
                 "and its local signing certificate.",
            font=FONT_BODY, fg=TEXT, bg=BG, anchor="w", justify="left",
        ).pack(fill="x")
        tk.Label(
            parent,
            text="Your music, playlists and settings are not deleted.",
            font=FONT_SMALL, fg=MUTED, bg=BG, anchor="w", justify="left",
        ).pack(fill="x", pady=(10, 0))

    def build_footer(self, parent):
        self.btn_uninstall = make_button(parent, "Uninstall", self.start_uninstall)
        self.btn_uninstall.pack(side="right")
        self.btn_cancel = make_button(parent, "Cancel", self.destroy, primary=False)
        self.btn_cancel.pack(side="right", padx=(0, 10))

    def start_uninstall(self):
        set_enabled(self.btn_uninstall, False)
        set_enabled(self.btn_cancel, False, primary=False)
        self.run_task(lambda log: uninstall(log), self.on_removed, self.on_failed)

    def on_removed(self, _):
        self.set_status(f"{APP_NAME} has been removed.", SUCCESS)
        self.btn_cancel.pack_forget()
        set_enabled(self.btn_uninstall, True)
        self.btn_uninstall.config(text="Finish", command=self.destroy)

    def on_failed(self, msg):
        self.set_status(f"Uninstall failed: {msg}", ERROR)
        set_enabled(self.btn_uninstall, True)
        set_enabled(self.btn_cancel, True, primary=False)


# ------------------------------------------------------------------ entry point ----
def main():
    args = sys.argv[1:]
    if "--silent" in args:
        do_install(print, autostart=True)
        return
    enable_dpi_awareness()
    if "--uninstall" in args:
        UninstallWindow().mainloop()
    else:
        InstallWindow().mainloop()


if __name__ == "__main__":
    main()
