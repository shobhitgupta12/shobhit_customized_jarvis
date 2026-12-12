using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Runtime.InteropServices;
using System.Windows.Forms;
using Microsoft.Win32;

// Separate from the main form so minimizing WebView2 never minimizes the ball.
internal sealed class FloatingBall : Form {
    [DllImport("user32.dll")]
    private static extern bool SetWindowPos(IntPtr hwnd, IntPtr after, int x, int y, int w, int h, uint flags);
    private readonly Action expand;
    private readonly string positionFile;
    private readonly Icon mark;
    private readonly ToolTip tip = new ToolTip();
    private readonly ToolStripMenuItem pause;
    private readonly ToolStripMenuItem startup;
    private readonly string startupLink = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.Startup), "JARVIS floating ball.lnk");
    private Point down, origin;
    private bool pressed, moved, hover, microphone;

    internal FloatingBall(string root, Action open, Action pauseMic, Action exit) {
        expand = open;
        positionFile = Path.Combine(root, "data", "ball-position.txt");
        Text = "JARVIS floating ball";
        AccessibleName = "Open JARVIS";
        AccessibleRole = AccessibleRole.PushButton;
        FormBorderStyle = FormBorderStyle.None;
        ShowInTaskbar = false;
        TopMost = true;
        DoubleBuffered = true;
        AutoScaleMode = AutoScaleMode.None;
        StartPosition = FormStartPosition.Manual;
        Cursor = Cursors.Hand;
        int size;
        using (var graphics = Graphics.FromHwnd(IntPtr.Zero))
            size = Math.Max(48, (int)Math.Round(52 * graphics.DpiX / 96));
        ClientSize = new Size(size, size);
        using (var circle = new GraphicsPath()) {
            circle.AddEllipse(0, 0, size, size);
            Region = new Region(circle);
        }
        mark = new Icon(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "JARVIS.ico"), size, size);
        ContextMenuStrip = new ContextMenuStrip();
        ContextMenuStrip.Items.Add("Open JARVIS", null, delegate { expand(); });
        pause = new ToolStripMenuItem("Pause microphone", null, delegate { pauseMic(); });
        ContextMenuStrip.Items.Add(pause);
        ContextMenuStrip.Items.Add("Reset position", null, delegate {
            Location = DefaultLocation();
            Remember();
        });
        startup = new ToolStripMenuItem("Start at sign-in", null, ToggleStartup);
        ContextMenuStrip.Items.Add(startup);
        ContextMenuStrip.Opening += delegate { startup.Checked = File.Exists(startupLink); };
        ContextMenuStrip.Items.Add(new ToolStripSeparator());
        ContextMenuStrip.Items.Add("Exit desktop app", null, delegate { exit(); });
        SetMicrophone(false);
        Location = DefaultLocation();
        try {
            string[] xy = File.ReadAllText(positionFile).Split(',');
            int x, y;
            if (xy.Length == 2 && int.TryParse(xy[0], out x) && int.TryParse(xy[1], out y))
                Location = Confine(new Point(x, y));
        } catch (IOException) { }
          catch (UnauthorizedAccessException) { }
        SystemEvents.DisplaySettingsChanged += DisplayChanged;
    }

    protected override bool ShowWithoutActivation { get { return true; } }
    internal void Present() {
        if (!Visible) Show();
        // Reapply the native topmost band after WinForms shows the tool window.
        // Keep both focus and keyboard input with the user's current application.
        SetWindowPos(Handle, new IntPtr(-1), 0, 0, 0, 0, 0x0013);
    }
    protected override CreateParams CreateParams {
        get {
            var p = base.CreateParams;
            p.ExStyle |= 0x08000000 | 0x80; // WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
            return p;
        }
    }

    private Point DefaultLocation() {
        var area = Screen.PrimaryScreen.WorkingArea;
        return new Point(area.Right - Width - 16, area.Top + (area.Height - Height) * 2 / 3);
    }

    private Point Confine(Point p) {
        var area = Screen.FromPoint(new Point(p.X + Width/2, p.Y + Height/2)).WorkingArea;
        return new Point(Math.Max(area.Left, Math.Min(area.Right - Width, p.X)),
                         Math.Max(area.Top, Math.Min(area.Bottom - Height, p.Y)));
    }

    private void DisplayChanged(object sender, EventArgs e) {
        if (!IsDisposed && IsHandleCreated)
            BeginInvoke((Action)delegate { if (!IsDisposed) Location = Confine(Location); });
    }

    private void Remember() {
        try {
            Directory.CreateDirectory(Path.GetDirectoryName(positionFile));
            File.WriteAllText(positionFile, Left + "," + Top);
        } catch (IOException) { }
          catch (UnauthorizedAccessException) { }
    }

    private void ToggleStartup(object sender, EventArgs e) {
        if (startup.Checked != File.Exists(startupLink)) return;
        try {
            if (!Path.IsPathRooted(startupLink)) throw new IOException();
            dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell", true));
            dynamic link = shell.CreateShortcut(startupLink);
            if (startup.Checked) {
                if (!string.Equals((string)link.TargetPath, Application.ExecutablePath, StringComparison.OrdinalIgnoreCase)
                    || link.Arguments != "--orb") throw new IOException();
                File.Delete(startupLink);
            } else {
                link.TargetPath = Application.ExecutablePath;
                link.Arguments = "--orb";
                link.WorkingDirectory = AppDomain.CurrentDomain.BaseDirectory;
                link.Description = "Show the JARVIS floating ball at sign-in";
                link.Save();
            }
        } catch (Exception ex) {
            if (!(ex is IOException || ex is UnauthorizedAccessException || ex is COMException)) throw;
            MessageBox.Show("Could not change the JARVIS shortcut in your Windows Startup folder.",
                            "JARVIS", MessageBoxButtons.OK, MessageBoxIcon.Warning);
        }
    }

    internal void SetMicrophone(bool active) {
        microphone = active;
        pause.Visible = active;
        tip.SetToolTip(this, (active ? "Microphone active\n" : "") +
            "Click to open JARVIS · Drag to move\nRight-click for options");
        Invalidate();
    }

    protected override void OnPaint(PaintEventArgs e) {
        var g = e.Graphics;
        g.SmoothingMode = SmoothingMode.AntiAlias;
        g.Clear(Color.FromArgb(6, 17, 32));
        g.DrawIcon(mark, ClientRectangle);
        using (var edge = new Pen(hover ? Color.White : Color.FromArgb(90, 212, 248), hover ? 2 : 1))
            g.DrawEllipse(edge, 1, 1, Width - 2, Height - 2);
        if (microphone) {
            int d = Width / 4;
            var dot = new Rectangle(Width - d - Width/8, Height - d - Height/8, d, d);
            g.FillEllipse(Brushes.Crimson, dot);
            using (var border = new Pen(Color.White, 2)) g.DrawEllipse(border, dot);
        }
    }

    protected override void OnMouseEnter(EventArgs e) { hover = true; Invalidate(); base.OnMouseEnter(e); }
    protected override void OnMouseLeave(EventArgs e) { hover = false; Invalidate(); base.OnMouseLeave(e); }
    protected override void OnMouseDown(MouseEventArgs e) {
        base.OnMouseDown(e);
        if (e.Button != MouseButtons.Left) return;
        down = PointToScreen(e.Location);
        origin = Location;
        moved = false;
        pressed = Capture = true;
    }
    protected override void OnMouseMove(MouseEventArgs e) {
        base.OnMouseMove(e);
        if (!pressed || !Capture) return;
        var point = PointToScreen(e.Location);
        int dx = point.X - down.X, dy = point.Y - down.Y;
        if (!moved && Math.Abs(dx) < SystemInformation.DragSize.Width &&
            Math.Abs(dy) < SystemInformation.DragSize.Height) return;
        moved = true;
        Location = Confine(new Point(origin.X + dx, origin.Y + dy));
    }
    protected override void OnMouseUp(MouseEventArgs e) {
        base.OnMouseUp(e);
        if (!pressed || e.Button != MouseButtons.Left) return;
        pressed = Capture = false;
        if (moved) Remember();
        else expand();
    }
    protected override void OnMouseCaptureChanged(EventArgs e) {
        if (!Capture) pressed = false;
        base.OnMouseCaptureChanged(e);
    }

    protected override void Dispose(bool disposing) {
        if (disposing && !IsDisposed) {
            SystemEvents.DisplaySettingsChanged -= DisplayChanged;
            tip.Dispose();
            mark.Dispose();
            ContextMenuStrip.Dispose();
        }
        base.Dispose(disposing);
    }
}
