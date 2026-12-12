using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net;
using System.Net.NetworkInformation;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

[assembly: AssemblyTitle("JARVIS")]
[assembly: AssemblyProduct("JARVIS Local Assistant")]
[assembly: AssemblyVersion("1.0.0.0")]

internal sealed class Jarvis : Form {
    private const string Home = "http://127.0.0.1:8765/";
    private const int VoiceId = 0x4A56, HotkeyMessage = 0x0312;
    private static readonly string Root = Path.GetFullPath(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "..", ".."));
    private readonly WebView2 web = new WebView2();
    private readonly Label status = new Label();
    private readonly Button retry = new Button();
    private bool registered, ready;
    private readonly FloatingBall ball;
    private bool exiting;
    private readonly NotifyIcon notice = new NotifyIcon();
    private DateTime lastNotice = DateTime.MinValue;

    [DllImport("user32.dll", SetLastError=true)]
    private static extern bool RegisterHotKey(IntPtr hwnd, int id, uint modifiers, uint key);
    [DllImport("user32.dll")] private static extern bool UnregisterHotKey(IntPtr hwnd, int id);
    [DllImport("user32.dll")] private static extern bool ShowWindowAsync(IntPtr hwnd, int command);
    [DllImport("user32.dll")] private static extern bool SetForegroundWindow(IntPtr hwnd);
    [DllImport("user32.dll")] private static extern bool IsIconic(IntPtr hwnd);
    [DllImport("user32.dll")] private static extern bool SetProcessDPIAware();

    [STAThread]
    public static void Main(string[] args) {
        SetProcessDPIAware();
        bool startSmall = args.Length == 1 && args[0] == "--orb";
        bool first;
        using (var instance = new Mutex(true, @"Local\JarvisLocalDesktop-8765", out first)) {
            if (!first) {
                if (startSmall) return;
                var self = Process.GetCurrentProcess();
                foreach (var other in Process.GetProcessesByName(self.ProcessName)) {
                    try {
                        if (other.Id == self.Id || other.SessionId != self.SessionId ||
                            other.MainModule.FileName != Application.ExecutablePath) continue;
                        var hwnd = other.MainWindowHandle;
                        if (IsIconic(hwnd)) ShowWindowAsync(hwnd, 9);
                        SetForegroundWindow(hwnd);
                        return;
                    } catch (System.ComponentModel.Win32Exception) { }
                      catch (InvalidOperationException) { }
                }
                return;
            }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new Jarvis(startSmall));
        }
    }

    private Jarvis(bool startSmall) {
        Text = "JARVIS";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        ball = new FloatingBall(Root, delegate { Expand(true); }, PauseMicrophone,
            delegate { exiting = true; Close(); });
        notice.Icon = Icon;
        notice.Text = "JARVIS PC care";
        notice.BalloonTipClosed += delegate { notice.Visible = false; };
        notice.BalloonTipClicked += async delegate {
            notice.Visible = false;
            if (!ready || IsDisposed) return;
            Expand(false);
            try { await web.CoreWebView2.ExecuteScriptAsync("setView('care')"); }
            catch (InvalidOperationException) { }
            catch (COMException) { }
        };
        StartPosition = FormStartPosition.CenterScreen;
        var screen = Screen.PrimaryScreen.WorkingArea;
        Size = new Size(Math.Min(screen.Width - 32, 1320), Math.Min(screen.Height - 32, 900));
        MinimumSize = new Size(600, 470);
        BackColor = Color.FromArgb(9, 15, 22);
        status.TextAlign = ContentAlignment.MiddleCenter;
        status.ForeColor = Color.FromArgb(126, 230, 248);
        status.Font = new Font("Segoe UI", 13);
        status.Dock = DockStyle.Fill;
        retry.Dock = DockStyle.Bottom;
        retry.Height = 40;
        retry.Text = "Retry connection";
        retry.Visible = false;
        retry.Click += delegate { Connect(); };
        web.Dock = DockStyle.Fill;
        web.Visible = false;
        web.DefaultBackgroundColor = BackColor;
        Controls.Add(status);
        Controls.Add(retry);
        Controls.Add(web);
        if (startSmall) WindowState = FormWindowState.Minimized;
        Shown += delegate {
            if (startSmall) {
                WindowState = FormWindowState.Minimized;
                ShowBall();
            }
            Connect();
        };
        Activated += delegate { ball.Hide(); };
        Deactivate += delegate { ShowBall(); };
        Resize += delegate { if (WindowState == FormWindowState.Minimized) ShowBall(); };
    }

    private void ShowBall() {
        if (!exiting && Visible && !ball.IsDisposed) ball.Present();
    }

    private void Expand(bool maximize) {
        ball.Hide();
        if (maximize) WindowState = FormWindowState.Maximized;
        else if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Normal;
        Activate();
        SetForegroundWindow(Handle);
        if (ready) web.Focus();
    }

    private async void PauseMicrophone() {
        if (!ready || IsDisposed) return;
        try { await web.CoreWebView2.ExecuteScriptAsync("window.jarvisPauseMicrophone()"); }
        catch (InvalidOperationException) { }
        catch (COMException) { }
    }

    private static bool Healthy() {
        // Windows may take longer than the HTTP timeout to reject an unbound port.
        if (!Array.Exists(IPGlobalProperties.GetIPGlobalProperties().GetActiveTcpListeners(),
                endpoint => endpoint.Port == 8765 && endpoint.Address.Equals(IPAddress.Loopback))) return false;
        var request = (HttpWebRequest)WebRequest.Create(Home + "api/health");
        request.Proxy = null;
        request.AllowAutoRedirect = false;
        request.Timeout = request.ReadWriteTimeout = 3000;
        try {
            using (var response = (HttpWebResponse)request.GetResponse())
            using (var reader = new StreamReader(response.GetResponseStream())) {
                if (response.StatusCode != HttpStatusCode.OK || response.ContentLength > 512)
                    throw new InvalidOperationException();
                var health = reader.ReadToEnd();
                if (!health.Contains("\"ok\": true") || !health.Contains("\"build\":") ||
                    !health.Contains("\"hotkey\": true")) throw new InvalidOperationException();
                return true;
            }
        } catch (WebException e) {
            if (e.Status == WebExceptionStatus.ConnectFailure) return false;
            throw;
        }
    }

    private static void EnsureServer() {
        if (Healthy()) return;
        var python = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                  @"Programs\Python\Python311\python.exe");
        var script = Path.Combine(Root, "jarvis.py");
        if (!File.Exists(python) || !File.Exists(script)) throw new FileNotFoundException();
        using (var backend = Process.Start(new ProcessStartInfo(python, "\"" + script + "\" --no-browser") {
            WorkingDirectory = Root, UseShellExecute = false, CreateNoWindow = true
        })) {
            for (int i = 0; i < 60; i++) {
                Thread.Sleep(160);
                if (Healthy()) return;
                if (backend.HasExited) break;
            }
        }
        throw new InvalidOperationException();
    }

    private async void Connect() {
        ready = false;
        retry.Visible = web.Visible = false;
        status.Visible = true;
        status.Text = "Starting JARVIS…";
        try {
            await Task.Run((Action)EnsureServer);
            if (IsDisposed) return;
            if (web.CoreWebView2 == null) {
                var profile = Path.Combine(Root, "data", "desktop-profile");
                var environment = await CoreWebView2Environment.CreateAsync(null, profile);
                await web.EnsureCoreWebView2Async(environment);
                var core = web.CoreWebView2;
                core.Settings.AreHostObjectsAllowed = false;
                core.Settings.IsWebMessageEnabled = true;
                core.WebMessageReceived += (sender, e) => {
                    if (e.Source != Home && e.Source != Home + "index.html") return;
                    if (e.WebMessageAsJson == "\"mic-on\"" || e.WebMessageAsJson == "\"mic-off\"") {
                        ball.SetMicrophone(e.WebMessageAsJson == "\"mic-on\"");
                        return;
                    }
                    if (e.WebMessageAsJson != "\"care-alert\"" ||
                        (DateTime.UtcNow - lastNotice).TotalMinutes < 5) return;
                    lastNotice = DateTime.UtcNow;
                    notice.Visible = true;
                    notice.ShowBalloonTip(8000, "JARVIS PC care",
                        "New findings are ready. Open PC care to review them.", ToolTipIcon.Info);
                };
                core.Settings.IsPasswordAutosaveEnabled = false;
                core.Settings.IsGeneralAutofillEnabled = false;
                core.NavigationStarting += (sender, e) => {
                    if (e.Uri != Home && e.Uri != Home + "index.html") e.Cancel = true;
                    else ready = false;
                };
                core.NewWindowRequested += (sender, e) => { e.Handled = true; };
                core.NavigationCompleted += (sender, e) => {
                    if (!e.IsSuccess) { Failed(); return; }
                    status.Visible = false;
                    web.Visible = true;
                    web.BringToFront();
                    if (WindowState != FormWindowState.Minimized && Form.ActiveForm == this) web.Focus();
                    ready = true;
                };
                core.ProcessFailed += (sender, e) => {
                    if (e.ProcessFailedKind == CoreWebView2ProcessFailedKind.RenderProcessExited) Failed();
                };
            }
            if (!registered) registered = RegisterHotKey(Handle, VoiceId, 0x4003, (uint)Keys.J);
            Text = registered ? "JARVIS  ·  Ctrl+Alt+J for voice" : "JARVIS  ·  Alt+M for voice (global shortcut busy)";
            web.CoreWebView2.Navigate(Home);
        } catch (Exception e) {
            if (!IsDisposed) {
                Failed();
                Text = "JARVIS  ·  " + e.GetType().Name;
            }
        }
    }

    private void Failed() {
        ready = false;
        web.Visible = false;
        status.Visible = retry.Visible = true;
        status.Text = "JARVIS could not connect. Check the local server and WebView2.";
    }

    protected override void WndProc(ref Message m) {
        if (m.Msg == HotkeyMessage && m.WParam.ToInt32() == VoiceId) {
            Expand(false);
            if (ready) Voice();
            return;
        }
        base.WndProc(ref m);
    }

    private async void Voice() {
        try {
            web.Focus();
            await web.CoreWebView2.ExecuteScriptAsync("window.jarvisVoiceShortcut()");
        } catch (InvalidOperationException) { if (!IsDisposed) Failed(); }
          catch (COMException) { if (!IsDisposed) Failed(); }
    }

    protected override void OnFormClosing(FormClosingEventArgs e) {
        if (!exiting && e.CloseReason == CloseReason.UserClosing) {
            e.Cancel = true;
            PauseMicrophone();
            WindowState = FormWindowState.Minimized;
            ShowBall();
        }
        base.OnFormClosing(e);
    }

    protected override void OnFormClosed(FormClosedEventArgs e) {
        exiting = true;
        ball.Dispose();
        notice.Dispose();
        if (registered) UnregisterHotKey(Handle, VoiceId);
        base.OnFormClosed(e);
    }
}
