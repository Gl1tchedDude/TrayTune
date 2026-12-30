// TrayTune 1.1 setup. Compiled by build_installer.bat with the C# compiler that ships with Windows,
// so it starts instantly (nothing to unpack first). With /define:UNINSTALL it is the small uninstaller.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

class Setup : Form
{
    static readonly string Local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
    static readonly string Dir = Path.Combine(Local, "Programs", "traytune");
    static readonly string Exe = Path.Combine(Dir, "traytune.exe");
    static readonly string Uninstaller = Path.Combine(Dir, "Uninstall traytune.exe");

    static readonly Color Bg = Hex("#161616"), Panel = Hex("#1f1f1f"), Line = Hex("#2e2e2e"), Ink = Hex("#f2f2f2"),
                          Muted = Hex("#9a9a9a"), Green = Hex("#1ed760"), GreenHot = Hex("#4be382");
    static Color Hex(string h) { return ColorTranslator.FromHtml(h); }

    class Spot { public RectangleF R; public Action Click; }
    readonly List<Spot> spots = new List<Spot>();
    Action<Graphics> page;
    PointF mouse;
    float k = 1;
    bool autostart = true, desktop = true, wipe = false, busy = false, removed = false;
    volatile int percent;
    volatile string step = "Starting\u2026";

    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] static extern bool ReleaseCapture();
    [DllImport("user32.dll")] static extern IntPtr SendMessage(IntPtr h, int msg, IntPtr w, IntPtr l);
    [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr h, int attr, ref int value, int size);

    [STAThread]
    static void Main(string[] args)
    {
        try { SetProcessDPIAware(); } catch { }
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
#if !UNINSTALL
        if (Array.IndexOf(args, "--silent") >= 0)
        {
            try { new Setup(false).Install(true, true); Launch(); }
            catch (Exception e) { Console.Error.WriteLine(e.Message); Environment.ExitCode = 1; }
            return;
        }
#endif
        Application.Run(new Setup(true));
    }

    Setup(bool show)
    {
        if (!show) return;
        using (var g = CreateGraphics()) k = g.DpiX / 96f;
        Text = "TrayTune Setup";
        FormBorderStyle = FormBorderStyle.None;
        StartPosition = FormStartPosition.CenterScreen;
        DoubleBuffered = true;
        BackColor = Bg;
#if UNINSTALL
        ClientSize = new Size((int)(470 * k), (int)(290 * k));
        page = UninstallPage;
#else
        ClientSize = new Size((int)(470 * k), (int)(390 * k));
        page = OptionsPage;
#endif
        try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { }
    }

    protected override CreateParams CreateParams
    {
        get { var p = base.CreateParams; p.Style |= 0x20000; return p; }   // allow minimise from the taskbar
    }

    protected override void OnHandleCreated(EventArgs e)
    {
        base.OnHandleCreated(e);
        try { int round = 2; DwmSetWindowAttribute(Handle, 33, ref round, 4); } catch { }
    }

    // ---------------------------------------------------------------- drawing
    static GraphicsPath Round(float x, float y, float w, float h, float r)
    {
        var p = new GraphicsPath();
        float d = r * 2;
        p.AddArc(x, y, d, d, 180, 90); p.AddArc(x + w - d, y, d, d, 270, 90);
        p.AddArc(x + w - d, y + h - d, d, d, 0, 90); p.AddArc(x, y + h - d, d, d, 90, 90);
        p.CloseFigure();
        return p;
    }

    static void Box(Graphics g, float x, float y, float w, float h, float r, Color fill, Color edge)
    {
        using (var p = Round(x, y, w, h, r))
        using (var b = new SolidBrush(fill))
        using (var pen = new Pen(edge)) { g.FillPath(b, p); g.DrawPath(pen, p); }
    }

    static void Write(Graphics g, string text, float x, float y, float size, Color c, bool bold, float width, int align)
    {
        using (var f = new Font("Segoe UI", size * 1.33f, bold ? FontStyle.Bold : FontStyle.Regular, GraphicsUnit.Pixel))
        using (var b = new SolidBrush(c))
        using (var fmt = new StringFormat())
        {
            fmt.Alignment = align == 0 ? StringAlignment.Near : align == 1 ? StringAlignment.Center : StringAlignment.Far;
            fmt.LineAlignment = StringAlignment.Center;
            float left = align == 0 ? x : align == 1 ? x - width / 2 : x - width;
            g.DrawString(text, f, b, new RectangleF(left, y - 24, width, 48), fmt);
        }
    }

    bool Spot_(float x, float y, float w, float h, Action click)
    {
        var r = new RectangleF(x, y, w, h);
        spots.Add(new Spot { R = r, Click = click });
        return r.Contains(mouse);
    }

    void Button(Graphics g, float x, float y, float w, string label, bool primary, Action click)
    {
        bool hot = Spot_(x, y, w, 34, click);
        Box(g, x, y, w, 34, 9, primary ? (hot ? GreenHot : Green) : (hot ? Line : Panel), primary ? Green : Line);
        Write(g, label, x + w / 2, y + 17, 10, primary ? Color.Black : Ink, true, w, 1);
    }

    void Check(Graphics g, float x, float y, string label, bool on, Color c, Action click)
    {
        Spot_(x, y - 11, 380, 22, click);
        Box(g, x, y - 8, 16, 16, 4, on ? Green : Bg, on ? Green : Line);
        if (on)
            using (var pen = new Pen(Color.Black, 2))
                g.DrawLines(pen, new[] { new PointF(x + 4, y), new PointF(x + 7, y + 3), new PointF(x + 12, y - 3) });
        Write(g, label, x + 24, y, 10, c, false, 360, 0);
    }

    void Header(Graphics g, string title, string sub)
    {
        using (var b = new SolidBrush(Green)) g.FillEllipse(b, 24, 54, 62, 62);
        using (var b = new SolidBrush(Color.Black))
            g.FillPolygon(b, new[] { new PointF(46, 69), new PointF(46, 101), new PointF(70, 85) });
        Write(g, title, 98, 73, 16, Ink, true, 360, 0);
        Write(g, sub, 100, 100, 9, Muted, false, 350, 0);
        using (var pen = new Pen(Line)) g.DrawLine(pen, 24, 134, 446, 134);
    }

    protected override void OnPaint(PaintEventArgs e)
    {
        var g = e.Graphics;
        g.ScaleTransform(k, k);
        g.SmoothingMode = SmoothingMode.AntiAlias;
        g.TextRenderingHint = System.Drawing.Text.TextRenderingHint.ClearTypeGridFit;
        spots.Clear();
        float W = ClientSize.Width / k, H = ClientSize.Height / k;
        using (var b = new SolidBrush(Panel)) g.FillRectangle(b, 0, 0, W, 32);
        Write(g, Text, 12, 16, 9, Muted, false, 300, 0);
        if (Spot_(W - 64, 0, 32, 32, () => WindowState = FormWindowState.Minimized))
            using (var b = new SolidBrush(Line)) g.FillRectangle(b, W - 64, 0, 32, 32);
        if (Spot_(W - 32, 0, 32, 32, () => Close()))
            using (var b = new SolidBrush(Hex("#c42b1c"))) g.FillRectangle(b, W - 32, 0, 32, 32);
        Write(g, "\u2014", W - 48, 16, 9, Ink, false, 30, 1);
        Write(g, "\u2715", W - 16, 16, 9, Ink, false, 30, 1);
        using (var pen = new Pen(Line)) g.DrawRectangle(pen, 0, 0, W - 1, H - 1);
        if (page != null) page(g);
    }

    Spot At(Point p)
    {
        var at = new PointF(p.X / k, p.Y / k);
        return spots.FindLast(s => s.R.Contains(at));
    }

    protected override void OnMouseMove(MouseEventArgs e)
    {
        mouse = new PointF(e.X / k, e.Y / k);
        Cursor = At(e.Location) != null ? Cursors.Hand : Cursors.Default;
        Invalidate();
    }

    protected override void OnMouseDown(MouseEventArgs e)
    {
        if (e.Button == MouseButtons.Left && At(e.Location) == null && e.Y < 32 * k)
        {
            ReleaseCapture();
            SendMessage(Handle, 0xA1, (IntPtr)2, IntPtr.Zero);       // drag the window by the drawn bar
        }
    }

    protected override void OnMouseUp(MouseEventArgs e)
    {
        var s = At(e.Location);
        if (e.Button == MouseButtons.Left && s != null) { s.Click(); Invalidate(); }
    }

    protected override void OnKeyDown(KeyEventArgs e) { if (e.KeyCode == Keys.Escape) Close(); }

    protected override void OnFormClosing(FormClosingEventArgs e) { if (busy) e.Cancel = true; }

    void Show(Action<Graphics> next) { page = next; Invalidate(); }

    void Message(string title, string sub, string detail, string button, Action click)
    {
        Show(g =>
        {
            Header(g, title, sub);
            Box(g, 24, 150, 422, 62, 10, Panel, Line);
            Write(g, detail, 40, 181, 9, Muted, false, 395, 0);
            Button(g, 286, ClientSize.Height / k - 58, 160, button, true, click);
        });
    }

    void Work(Action job, Action done)
    {
        busy = true;
        var timer = new System.Windows.Forms.Timer { Interval = 60 };
        timer.Tick += (s, e) => Invalidate();
        timer.Start();
        new Thread(() =>
        {
            Exception error = null;
            try { job(); } catch (Exception ex) { error = ex; }
            BeginInvoke((Action)(() =>
            {
                timer.Stop(); busy = false;
                if (error == null) done();
                else Message("Something went wrong", "Close TrayTune and try again.", error.Message, "Close", Close);
            }));
        }) { IsBackground = true }.Start();
    }

    // ---------------------------------------------------------------- shared system helpers
    static void Run(string file, string args)
    {
        var info = new ProcessStartInfo(file, args) { UseShellExecute = false, CreateNoWindow = true };
        using (var p = Process.Start(info)) p.WaitForExit(30000);
    }

    static string StartMenu(string name) { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), name + ".lnk"); }
    static string DesktopLink(string name) { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), name + ".lnk"); }

#if UNINSTALL
    // ---------------------------------------------------------------- uninstall
    void UninstallPage(Graphics g)
    {
        Header(g, "Uninstall TrayTune", "Removes TrayTune from your Windows account.");
        Box(g, 24, 150, 422, 40, 9, Panel, Line);
        Check(g, 38, 170, "Also delete settings and everything in Music\\TrayTune", wipe, Ink, () => wipe = !wipe);
        Button(g, 338, 232, 108, "Uninstall", true, () =>
        {
            Show(x => Header(x, "Uninstalling TrayTune\u2026", "This only takes a moment."));
            Work(Uninstall, () => Message("TrayTune has been removed", "You can close this window.",
                                          "Thanks for listening.", "Close", Close));
        });
        Button(g, 244, 232, 82, "Cancel", false, Close);
    }

    void Uninstall()
    {
        Run("taskkill", "/f /im traytune.exe");
        foreach (var key in new[] { @"Software\Microsoft\Windows\CurrentVersion\Run",
                                    @"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run" })
            using (var r = Registry.CurrentUser.OpenSubKey(key, true))
                if (r != null) r.DeleteValue("traytune", false);
        foreach (var path in new[] { StartMenu("Tray Tune"), StartMenu("Uninstall Tray Tune"), DesktopLink("Tray Tune") })
            File.Delete(path);
        if (wipe)
        {
            var home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
            File.Delete(Path.Combine(home, ".traytune.json"));
            var music = Path.Combine(home, "Music", "TrayTune");
            if (Directory.Exists(music)) Directory.Delete(music, true);
        }
        Run("powershell", "-NoProfile -ExecutionPolicy Bypass -Command \"foreach ($s in 'My','Root','TrustedPublisher') " +
            "{ Get-ChildItem ('Cert:\\CurrentUser\\' + $s) | Where-Object { $_.FriendlyName -eq 'Tray Tune local signing' } " +
            "| Remove-Item -ErrorAction SilentlyContinue }\"");
        removed = true;
    }

    protected override void OnFormClosed(FormClosedEventArgs e)
    {
        // a running exe cannot delete itself, so a hidden command does it a moment after we exit
        if (removed && Directory.Exists(Dir))
                Process.Start(new ProcessStartInfo("cmd", "/c ping 127.0.0.1 -n 3 >nul & rd /s /q \"" + Dir + "\"")
                    { UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = Path.GetTempPath() });
    }
#else
    // ---------------------------------------------------------------- install
    static void Launch() { Process.Start(new ProcessStartInfo(Exe) { WorkingDirectory = Dir }); }

    static Stream Resource(string name) { return Assembly.GetExecutingAssembly().GetManifestResourceStream(name); }

    static void Save(string name, string path)
    {
        using (var from = Resource(name))
        using (var to = File.Create(path)) from.CopyTo(to);
    }

    static void Shortcut(string link, string target, string args)
    {
        var type = Type.GetTypeFromProgID("WScript.Shell");
        var shell = Activator.CreateInstance(type);
        var lnk = type.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell, new object[] { link });
        Action<string, string> set = (prop, value) =>
            lnk.GetType().InvokeMember(prop, BindingFlags.SetProperty, null, lnk, new object[] { value });
        set("TargetPath", target); set("Arguments", args); set("WorkingDirectory", Path.GetDirectoryName(target));
        lnk.GetType().InvokeMember("Save", BindingFlags.InvokeMethod, null, lnk, null);
    }

    void Install(bool auto, bool desk)
    {
        step = "Closing a running copy\u2026"; percent = 2;
        Run("taskkill", "/f /im traytune.exe");
        Thread.Sleep(600);
        var temp = Path.Combine(Path.GetTempPath(), "traytune-setup-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(temp);
        try
        {
            var cab = Path.Combine(temp, "payload.cab");
            var zip = Path.Combine(temp, "payload.zip");
            step = "Unpacking\u2026"; percent = 10;
            Save("payload", cab);
            Run(Path.Combine(Environment.SystemDirectory, "expand.exe"), "\"" + cab + "\" \"" + zip + "\"");
            percent = 45;
            using (var archive = ZipFile.OpenRead(zip))         // throws first if unpacking failed
            {
                var old = Path.Combine(Dir, "_internal");       // drop what an older, bigger version left
                if (Directory.Exists(old)) Directory.Delete(old, true);
                int done = 0;
                foreach (var entry in archive.Entries)
                {
                    var target = Path.Combine(Dir, entry.FullName.Replace('/', '\\'));
                    Directory.CreateDirectory(Path.GetDirectoryName(target));
                    if (entry.Name.Length > 0) entry.ExtractToFile(target, true);
                    step = "Copying app files\u2026"; percent = 45 + 40 * ++done / archive.Entries.Count;
                }
            }
        }
        finally { try { Directory.Delete(temp, true); } catch { } }

        step = "Creating shortcuts\u2026"; percent = 88;
        Save("uninstaller", Uninstaller);
        Shortcut(StartMenu("Tray Tune"), Exe, "");
        Shortcut(StartMenu("Uninstall Tray Tune"), Uninstaller, "");
        if (desk) Shortcut(DesktopLink("Tray Tune"), Exe, "");
        step = "Setting Start with Windows\u2026"; percent = 95;
        Run(Exe, auto ? "--enable-autostart" : "--disable-autostart");
        percent = 100;
    }

    void OptionsPage(Graphics g)
    {
        Header(g, "Install TrayTune", "Version 1.1 \u00b7 for your Windows account");
        Write(g, "No admin rights needed.", 24, 158, 9, Muted, false, 300, 0);
        Box(g, 24, 178, 422, 100, 10, Panel, Line);
        Check(g, 38, 201, "Start TrayTune automatically with Windows", autostart, Ink, () => autostart = !autostart);
        Check(g, 38, 228, "Create Desktop shortcut", desktop, Ink, () => desktop = !desktop);
        Check(g, 38, 255, "View license agreement", false, Muted, License);
        Button(g, 354, 332, 92, "Install", true, () =>
        {
            Show(ProgressPage);
            Work(() => Install(autostart, desktop), () => Message("TrayTune is ready",
                "Look for the icon in your system tray.", "Press Alt+O anytime to show or hide the player.",
                "Launch TrayTune", () => { Launch(); Close(); }));
        });
        Button(g, 262, 332, 80, "Cancel", false, Close);
    }

    void ProgressPage(Graphics g)
    {
        Header(g, "Installing TrayTune\u2026", "Copying files to your Windows user profile");
        Box(g, 24, 152, 422, 96, 10, Panel, Line);
        Write(g, step, 40, 176, 10, Ink, true, 300, 0);
        Write(g, percent + "%", 430, 176, 10, Green, true, 60, 2);
        Box(g, 40, 196, 390, 5, 2.5f, Bg, Bg);
        if (percent > 1) Box(g, 40, 196, 390 * percent / 100f, 5, 2.5f, Green, Green);
        Write(g, @"%LOCALAPPDATA%\Programs\traytune", 40, 224, 9, Muted, false, 390, 0);
    }

    void License()
    {
        var f = new Form { Text = "TrayTune License", ClientSize = new Size((int)(445 * k), (int)(410 * k)),
                           StartPosition = FormStartPosition.CenterParent, BackColor = Bg, MinimizeBox = false,
                           MaximizeBox = false, FormBorderStyle = FormBorderStyle.FixedDialog, ShowIcon = false };
        var box = new TextBox { Multiline = true, ReadOnly = true, Dock = DockStyle.Fill, BackColor = Panel,
                                ForeColor = Ink, BorderStyle = BorderStyle.None, ScrollBars = ScrollBars.Vertical,
                                Font = new Font("Segoe UI", 9) };
        using (var r = new StreamReader(Resource("license"))) box.Text = r.ReadToEnd().Replace("\r", "").Replace("\n", "\r\n");
        box.Select(0, 0);
        f.Controls.Add(box);
        f.ShowDialog(this);
    }
#endif
}
