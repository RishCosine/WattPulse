// Copyright (c) 2026 Farish Syahmi (RishCosine). All Rights Reserved.
// Licensed under the WattPulse Source-Available Non-Commercial License (see LICENSE).
// Official repository: https://github.com/RishCosine/WattPulse

using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Principal;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

[assembly: AssemblyTitle("WattPulse")]
[assembly: AssemblyDescription("WattPulse PC Power & Electricity Cost Monitor")]
[assembly: AssemblyProduct("WattPulse")]
[assembly: AssemblyCompany("RishCosine")]
[assembly: AssemblyCopyright("Copyright © 2026 RishCosine")]
[assembly: AssemblyVersion("1.4.0.0")]
[assembly: AssemblyFileVersion("1.4.0.0")]

static class NativeWin32
{
    [DllImport("shell32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    public static extern int SetCurrentProcessExplicitAppUserModelID([MarshalAs(UnmanagedType.LPWStr)] string AppID);

    [DllImport("dwmapi.dll")]
    public static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int attrValue, int attrSize);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    public static extern IntPtr FindWindow(string lpClassName, string lpWindowName);

    [DllImport("user32.dll")]
    public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);

    [DllImport("user32.dll")]
    public static extern bool SetForegroundWindow(IntPtr hWnd);

    [DllImport("user32.dll")]
    public static extern bool IsIconic(IntPtr hWnd);

    public static void EnableDarkTitleBar(IntPtr handle)
    {
        if (handle == IntPtr.Zero) return;
        int dark = 1;
        // 20 = DWMWA_USE_IMMERSIVE_DARK_MODE (Windows 11 / 10 20H1+), 19 = older Windows 10 builds
        if (DwmSetWindowAttribute(handle, 20, ref dark, sizeof(int)) != 0)
        {
            DwmSetWindowAttribute(handle, 19, ref dark, sizeof(int));
        }
    }
}

class WattPulseMainForm : Form
{
    private const string BaseUrl = "http://127.0.0.1:8765";
    private const string DefaultTitle = "WattPulse \u2022 PC Power & Electricity Monitor";

    private readonly string _appDir;
    private readonly WebView2 _webView;
    private readonly Label _loadingLabel;

    public WattPulseMainForm(string appDir)
    {
        _appDir = appDir;

        Text = DefaultTitle;
        Rectangle wa = Screen.PrimaryScreen.WorkingArea;
        int initW = Math.Min(1280, (int)(wa.Width * 0.92));
        int initH = Math.Min(820, (int)(wa.Height * 0.90));
        Size = new Size(Math.Max(640, initW), Math.Max(480, initH));
        MinimumSize = new Size(Math.Min(720, Math.Max(480, wa.Width - 40)), Math.Min(520, Math.Max(400, wa.Height - 40)));
        StartPosition = FormStartPosition.CenterScreen;
        BackColor = Color.FromArgb(13, 15, 18);
        ForeColor = Color.FromArgb(232, 237, 245);
        Font = new Font("Segoe UI", 10f);

        TryLoadIcon();

        _loadingLabel = new Label();
        _loadingLabel.Text = "Starting WattPulse\u2026";
        _loadingLabel.AutoSize = false;
        _loadingLabel.Dock = DockStyle.Fill;
        _loadingLabel.TextAlign = ContentAlignment.MiddleCenter;
        _loadingLabel.Font = new Font("Segoe UI", 12f, FontStyle.Bold);
        _loadingLabel.ForeColor = Color.FromArgb(148, 163, 184);
        _loadingLabel.BackColor = Color.FromArgb(13, 15, 18);

        _webView = new WebView2();
        _webView.Dock = DockStyle.Fill;
        _webView.DefaultBackgroundColor = Color.FromArgb(13, 15, 18);

        Controls.Add(_webView);
        Controls.Add(_loadingLabel);
        _loadingLabel.BringToFront();

        Shown += OnFormShown;
        Resize += OnFormResize;
    }

    // While minimized the dashboard is invisible, so let WebView2 stop rendering and timers
    // (TrySuspendAsync) and hand back memory (MemoryUsageTargetLevel.Low). Restoring resumes it.
    private bool _suspended;
    private async void OnFormResize(object sender, EventArgs e)
    {
        CoreWebView2 core = _webView != null ? _webView.CoreWebView2 : null;
        if (core == null) return;
        try
        {
            if (WindowState == FormWindowState.Minimized && !_suspended)
            {
                _suspended = true;
                core.MemoryUsageTargetLevel = CoreWebView2MemoryUsageTargetLevel.Low;
                _webView.Visible = false;
                await core.TrySuspendAsync();
            }
            else if (WindowState != FormWindowState.Minimized && _suspended)
            {
                _suspended = false;
                _webView.Visible = true;
                core.Resume();
                core.MemoryUsageTargetLevel = CoreWebView2MemoryUsageTargetLevel.Normal;
            }
        }
        catch { }
    }

    protected override void OnHandleCreated(EventArgs e)
    {
        base.OnHandleCreated(e);
        NativeWin32.EnableDarkTitleBar(Handle);
    }

    protected override void OnFormClosed(FormClosedEventArgs e)
    {
        try
        {
            if (_webView != null)
            {
                _webView.Dispose();
            }
        }
        catch { }
        base.OnFormClosed(e);
    }

    private void TryLoadIcon()
    {
        try
        {
            Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            return;
        }
        catch { }

        try
        {
            string icoPath = Path.Combine(_appDir, "assets", "wattpulse.ico");
            if (File.Exists(icoPath))
            {
                Icon = new Icon(icoPath);
            }
        }
        catch { }
    }

    private async void OnFormShown(object sender, EventArgs e)
    {
        Shown -= OnFormShown;
        await InitializeWebViewAsync();
    }

    private async Task InitializeWebViewAsync()
    {
        try
        {
            string userDataDir = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "WattPulse",
                "WebView2"
            );
            Directory.CreateDirectory(userDataDir);

            // Ensure WinForms control HWND exists before attaching WebView2 controller
            _webView.CreateControl();
            IntPtr unusedHandle = _webView.Handle;

            // Start/verify backend concurrently while WebView2 runtime spins up
            Task backendTask = EnsureBackendRunningAsync();

            // Trim browser features a local dashboard never uses: background networking, component
            // updates, sync, extensions, translate and SmartScreen lookups each cost RAM or wakeups.
            // One renderer process is enough for a single local page.
            CoreWebView2EnvironmentOptions options = new CoreWebView2EnvironmentOptions(
                "--disable-background-networking --disable-component-update --disable-sync " +
                "--disable-extensions --disable-default-apps --no-first-run --renderer-process-limit=1 " +
                "--disable-features=Translate,msSmartScreenProtection,OptimizationHints,MediaRouter,AutofillServerCommunication");
            CoreWebView2Environment env = await CoreWebView2Environment.CreateAsync(null, userDataDir, options);
            await _webView.EnsureCoreWebView2Async(env);

            CoreWebView2 core = _webView.CoreWebView2;
            core.Settings.IsStatusBarEnabled = false;
            core.Settings.AreDefaultContextMenusEnabled = true;
            core.Settings.AreBrowserAcceleratorKeysEnabled = true;
            core.Settings.AreDevToolsEnabled = true;
            core.Settings.IsPasswordAutosaveEnabled = false;
            core.Settings.IsGeneralAutofillEnabled = false;
            core.Settings.IsSwipeNavigationEnabled = false;

            core.NewWindowRequested += OnNewWindowRequested;
            core.NavigationStarting += OnNavigationStarting;
            core.NavigationCompleted += OnNavigationCompleted;
            core.DocumentTitleChanged += OnDocumentTitleChanged;

            await backendTask;

            core.Navigate(BaseUrl);
        }
        catch (WebView2RuntimeNotFoundException)
        {
            HandleFallback("Microsoft Edge WebView2 Runtime was not found on this PC.");
        }
        catch (Exception ex)
        {
            HandleFallback("Could not initialize WattPulse desktop window:\n" + ex.Message);
        }
    }

    private void OnNewWindowRequested(object sender, CoreWebView2NewWindowRequestedEventArgs e)
    {
        if (IsLocalAppUri(e.Uri))
        {
            e.Handled = true;
            _webView.CoreWebView2.Navigate(e.Uri);
        }
        else
        {
            e.Handled = true;
            OpenExternalUri(e.Uri);
        }
    }

    private void OnNavigationStarting(object sender, CoreWebView2NavigationStartingEventArgs e)
    {
        if (!IsAllowedInAppUri(e.Uri))
        {
            e.Cancel = true;
            OpenExternalUri(e.Uri);
        }
    }

    private void OnNavigationCompleted(object sender, CoreWebView2NavigationCompletedEventArgs e)
    {
        _loadingLabel.Visible = false;
        _webView.BringToFront();
        _webView.Focus();
    }

    private void OnDocumentTitleChanged(object sender, object e)
    {
        if (_webView.CoreWebView2 != null)
        {
            string title = _webView.CoreWebView2.DocumentTitle;
            if (!string.IsNullOrEmpty(title))
            {
                Text = title;
            }
        }
    }

    private static bool IsLocalAppUri(string uri)
    {
        if (string.IsNullOrEmpty(uri)) return false;
        return uri.StartsWith("http://127.0.0.1:8765", StringComparison.OrdinalIgnoreCase)
            || uri.StartsWith("http://localhost:8765", StringComparison.OrdinalIgnoreCase);
    }

    private static bool IsAllowedInAppUri(string uri)
    {
        if (string.IsNullOrEmpty(uri)) return true;
        if (IsLocalAppUri(uri)) return true;
        return uri.StartsWith("about:", StringComparison.OrdinalIgnoreCase)
            || uri.StartsWith("blob:", StringComparison.OrdinalIgnoreCase)
            || uri.StartsWith("data:", StringComparison.OrdinalIgnoreCase);
    }

    private static void OpenExternalUri(string uri)
    {
        if (string.IsNullOrEmpty(uri)) return;
        try
        {
            Process.Start(new ProcessStartInfo(uri) { UseShellExecute = true });
        }
        catch { }
    }

    private Task EnsureBackendRunningAsync()
    {
        return Task.Run(() =>
        {
            if (IsServerAlive()) return;
            StartTracker(_appDir);
            for (int i = 0; i < 50; i++)
            {
                if (IsServerAlive()) break;
                Thread.Sleep(200);
            }
        });
    }

    private static bool IsServerAlive()
    {
        try
        {
            // /api/ping does no database work. The old check hit /api/stats with a 350 ms timeout;
            // on a busy PC that timed out, the launcher assumed the tracker was down and started
            // another copy (5 were found running at once, each recording the same energy).
            HttpWebRequest req = (HttpWebRequest)WebRequest.Create(BaseUrl + "/api/ping");
            req.Timeout = 2000;
            req.Proxy = null;
            req.Method = "GET";
            using (HttpWebResponse resp = (HttpWebResponse)req.GetResponse())
            {
                return (int)resp.StatusCode == 200;
            }
        }
        catch
        {
            return false;
        }
    }

    private static void StartTracker(string appDir)
    {
        string trackerPy = Path.Combine(appDir, "tracker.py");
        if (!File.Exists(trackerPy)) return;

        ProcessStartInfo psi = new ProcessStartInfo();
        psi.FileName = "pythonw.exe";
        psi.Arguments = "\"" + trackerPy + "\" run";
        psi.WorkingDirectory = appDir;
        psi.CreateNoWindow = true;
        psi.UseShellExecute = false;
        try
        {
            Process.Start(psi);
        }
        catch
        {
            psi.FileName = "python.exe";
            psi.WindowStyle = ProcessWindowStyle.Hidden;
            try { Process.Start(psi); } catch { }
        }
    }

    private void HandleFallback(string message)
    {
        DialogResult dr = MessageBox.Show(
            message + "\n\nOpen WattPulse dashboard (" + BaseUrl + ") in your default browser instead?",
            "WattPulse Desktop",
            MessageBoxButtons.YesNo,
            MessageBoxIcon.Warning
        );
        if (dr == DialogResult.Yes)
        {
            OpenExternalUri(BaseUrl);
        }
        Close();
    }
}

static class WattPulseProgram
{
    private static bool IsRunningElevated()
    {
        try
        {
            WindowsIdentity identity = WindowsIdentity.GetCurrent();
            if (identity == null) return false;
            WindowsPrincipal principal = new WindowsPrincipal(identity);
            return principal.IsInRole(WindowsBuiltInRole.Administrator);
        }
        catch
        {
            return false;
        }
    }

    [STAThread]
    static void Main(string[] args)
    {
        bool allowElevated = false;
        if (args != null)
        {
            foreach (string a in args)
            {
                if (string.Equals(a, "--allow-elevated", StringComparison.OrdinalIgnoreCase))
                {
                    allowElevated = true;
                    break;
                }
            }
        }

        if (!allowElevated && IsRunningElevated())
        {
            try
            {
                if (Process.GetProcessesByName("explorer").Length > 0)
                {
                    ProcessStartInfo psi = new ProcessStartInfo("explorer.exe", "\"" + Application.ExecutablePath + "\"");
                    psi.UseShellExecute = false;
                    Process.Start(psi);
                    return;
                }
            }
            catch { }
        }

        try
        {
            NativeWin32.SetCurrentProcessExplicitAppUserModelID("RishCosine.WattPulse");
        }
        catch { }

        bool createdNew;
        using (Mutex instanceMutex = new Mutex(true, "Local\\RishCosine_WattPulse_DesktopApp", out createdNew))
        {
            if (!createdNew)
            {
                FocusExistingWindow();
                return;
            }

            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);

            string baseDir = AppDomain.CurrentDomain.BaseDirectory;
            string appDir = File.Exists(Path.Combine(baseDir, "tracker.py"))
                ? baseDir
                : Directory.GetParent(baseDir.TrimEnd(Path.DirectorySeparatorChar)).FullName;

            Application.Run(new WattPulseMainForm(appDir));
            GC.KeepAlive(instanceMutex);
        }

        Environment.Exit(0);
    }

    private static void FocusExistingWindow()
    {
        try
        {
            int currentPid = Process.GetCurrentProcess().Id;
            Process[] procs = Process.GetProcessesByName("WattPulse");
            foreach (Process p in procs)
            {
                if (p.Id == currentPid) continue;
                IntPtr h = p.MainWindowHandle;
                if (h != IntPtr.Zero)
                {
                    if (NativeWin32.IsIconic(h))
                        NativeWin32.ShowWindow(h, 9);
                    NativeWin32.SetForegroundWindow(h);
                    return;
                }
            }
        }
        catch { }

        IntPtr byTitle = NativeWin32.FindWindow(null, "WattPulse \u2022 PC Power & Electricity Monitor");
        if (byTitle != IntPtr.Zero)
        {
            if (NativeWin32.IsIconic(byTitle))
                NativeWin32.ShowWindow(byTitle, 9);
            NativeWin32.SetForegroundWindow(byTitle);
        }
    }
}
