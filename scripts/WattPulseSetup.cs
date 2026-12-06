// Copyright (c) 2026 Farish Syahmi (RishCosine). All Rights Reserved.
// Licensed under the WattPulse Source-Available Non-Commercial License (see LICENSE).
// Official repository: https://github.com/RishCosine/WattPulse

using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("WattPulse Setup")]
[assembly: AssemblyDescription("WattPulse Installer & Uninstaller by RishCosine")]
[assembly: AssemblyProduct("WattPulse")]
[assembly: AssemblyCompany("RishCosine")]
[assembly: AssemblyCopyright("Copyright © 2026 RishCosine")]
[assembly: AssemblyVersion("1.2.5.0")]
[assembly: AssemblyFileVersion("1.2.5.0")]

static class SetupTheme
{
    public static readonly Color Bg = Color.FromArgb(13, 15, 18);
    public static readonly Color HeaderBg = Color.FromArgb(18, 21, 26);
    public static readonly Color CardBg = Color.FromArgb(23, 27, 34);
    public static readonly Color InputBg = Color.FromArgb(15, 19, 25);
    public static readonly Color Border = Color.FromArgb(46, 54, 68);
    public static readonly Color Text = Color.FromArgb(232, 237, 245);
    public static readonly Color Muted = Color.FromArgb(139, 149, 165);
    public static readonly Color Accent = Color.FromArgb(56, 189, 248);
    public static readonly Color Green = Color.FromArgb(16, 185, 129);
    public static readonly Color Amber = Color.FromArgb(245, 158, 11);
    public static readonly Color Red = Color.FromArgb(239, 68, 68);

    public static Button MakeButton(string text, bool primary)
    {
        Button btn = new Button();
        btn.Text = text;
        btn.FlatStyle = FlatStyle.Flat;
        btn.Font = new Font("Segoe UI", 9.5f, primary ? FontStyle.Bold : FontStyle.Regular);
        btn.Size = new Size(104, 34);
        btn.Cursor = Cursors.Hand;
        if (primary)
        {
            btn.BackColor = Accent;
            btn.ForeColor = Color.FromArgb(8, 16, 24);
            btn.FlatAppearance.BorderSize = 0;
        }
        else
        {
            btn.BackColor = CardBg;
            btn.ForeColor = Text;
            btn.FlatAppearance.BorderColor = Border;
            btn.FlatAppearance.BorderSize = 1;
        }
        return btn;
    }

    public static void CreateShortcut(string lnkPath, string targetPath, string workingDir, string args, string iconPath, string desc)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(lnkPath));
        Type shellType = Type.GetTypeFromProgID("WScript.Shell");
        object shell = Activator.CreateInstance(shellType);
        object shortcut = shellType.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell, new object[] { lnkPath });
        Type scType = shortcut.GetType();
        scType.InvokeMember("TargetPath", BindingFlags.SetProperty, null, shortcut, new object[] { targetPath });
        scType.InvokeMember("WorkingDirectory", BindingFlags.SetProperty, null, shortcut, new object[] { workingDir });
        if (!string.IsNullOrEmpty(args))
            scType.InvokeMember("Arguments", BindingFlags.SetProperty, null, shortcut, new object[] { args });
        if (!string.IsNullOrEmpty(iconPath) && File.Exists(iconPath))
            scType.InvokeMember("IconLocation", BindingFlags.SetProperty, null, shortcut, new object[] { iconPath });
        scType.InvokeMember("Description", BindingFlags.SetProperty, null, shortcut, new object[] { desc });
        scType.InvokeMember("Save", BindingFlags.InvokeMethod, null, shortcut, null);
    }

    public static int RunHidden(string exe, string args, string workDir)
    {
        ProcessStartInfo psi = new ProcessStartInfo();
        psi.FileName = exe;
        psi.Arguments = args;
        if (!string.IsNullOrEmpty(workDir)) psi.WorkingDirectory = workDir;
        psi.CreateNoWindow = true;
        psi.UseShellExecute = false;
        psi.WindowStyle = ProcessWindowStyle.Hidden;
        using (Process p = Process.Start(psi))
        {
            p.WaitForExit();
            return p.ExitCode;
        }
    }

    public static void StopExistingWattPulse()
    {
        RunHidden("powershell.exe",
            "-NoProfile -ExecutionPolicy Bypass -Command \"" +
            "Stop-ScheduledTask -TaskName 'PCWattageTracker' -ErrorAction SilentlyContinue; " +
            "Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { " +
            "$_.CommandLine -match 'tracker\\.py' -or $_.CommandLine -match 'cpu_sensor_stream\\.ps1' -or " +
            "$_.Name -eq 'CpuSensorHelper.exe' -or $_.Name -eq 'WattPulse.exe' " +
            "} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }\"",
            null);
        Thread.Sleep(500);
    }

    public static bool HasPython()
    {
        try
        {
            ProcessStartInfo psi = new ProcessStartInfo("python.exe", "--version");
            psi.CreateNoWindow = true;
            psi.UseShellExecute = false;
            psi.RedirectStandardOutput = true;
            psi.RedirectStandardError = true;
            using (Process p = Process.Start(psi))
            {
                p.WaitForExit(3000);
                return p.ExitCode == 0;
            }
        }
        catch { return false; }
    }

    public static string FindLhmDll()
    {
        string wingetDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Microsoft", "WinGet", "Packages");
        if (!Directory.Exists(wingetDir)) return null;
        try
        {
            string[] files = Directory.GetFiles(wingetDir, "LibreHardwareMonitorLib.dll", SearchOption.AllDirectories);
            return files.Length > 0 ? files[0] : null;
        }
        catch { return null; }
    }

    public static void RefreshProcessPath()
    {
        string machinePath = Environment.GetEnvironmentVariable("PATH", EnvironmentVariableTarget.Machine) ?? "";
        string userPath = Environment.GetEnvironmentVariable("PATH", EnvironmentVariableTarget.User) ?? "";
        Environment.SetEnvironmentVariable("PATH", machinePath + ";" + userPath, EnvironmentVariableTarget.Process);
    }

    [DllImport("shell32.dll", CharSet = CharSet.Auto, SetLastError = true)]
    private static extern void SHChangeNotify(uint wEventId, uint uFlags, IntPtr dwItem1, IntPtr dwItem2);

    public static void RefreshShell()
    {
        try { SHChangeNotify(0x08000000, 0x0000, IntPtr.Zero, IntPtr.Zero); } catch { }
    }

    public static void ExecuteInstall(string installDir, bool desktopShortcut, bool startMenuShortcut, bool autoStart, Action<int, string, string> progress)
    {
        Action<int, string, string> report = progress ?? delegate(int p, string s, string l) { };

        report(10, "Stopping any running WattPulse background tasks…", "[1/6] Stopping previous tracker instances…");
        StopExistingWattPulse();

        report(22, "Checking Python & LibreHardwareMonitor dependencies…", "[2/6] Verifying Python & sensor driver…");
        if (!HasPython())
        {
            report(26, "Installing Python 3.13 via winget…", "      Installing Python 3.13 silently via winget…");
            RunHidden("winget", "install --id Python.Python.3.13 --exact --accept-package-agreements --accept-source-agreements --silent", null);
            RefreshProcessPath();
        }
        if (FindLhmDll() == null)
        {
            report(35, "Installing LibreHardwareMonitor & PawnIO driver…", "      Installing LibreHardwareMonitor via winget…");
            RunHidden("winget", "install --id LibreHardwareMonitor.LibreHardwareMonitor --exact --accept-package-agreements --accept-source-agreements --silent", null);
        }

        report(50, "Extracting WattPulse application files…", "[3/6] Extracting files to " + installDir);
        Directory.CreateDirectory(installDir);
        Assembly asm = Assembly.GetExecutingAssembly();
        using (Stream resStream = asm.GetManifestResourceStream("WattPulse.payload.zip"))
        {
            if (resStream == null) throw new Exception("Embedded payload resource 'WattPulse.payload.zip' is missing.");
            using (ZipArchive archive = new ZipArchive(resStream, ZipArchiveMode.Read))
            {
                foreach (ZipArchiveEntry entry in archive.Entries)
                {
                    string destPath = Path.GetFullPath(Path.Combine(installDir, entry.FullName));
                    if (!destPath.StartsWith(Path.GetFullPath(installDir), StringComparison.OrdinalIgnoreCase)) continue;
                    if (string.IsNullOrEmpty(entry.Name))
                    {
                        Directory.CreateDirectory(destPath);
                    }
                    else
                    {
                        Directory.CreateDirectory(Path.GetDirectoryName(destPath));
                        entry.ExtractToFile(destPath, true);
                    }
                }
            }
        }

        string selfDest = Path.Combine(installDir, "WattPulse-Setup.exe");
        if (!string.Equals(Path.GetFullPath(Application.ExecutablePath), Path.GetFullPath(selfDest), StringComparison.OrdinalIgnoreCase))
        {
            File.Copy(Application.ExecutablePath, selfDest, true);
        }

        report(70, "Compiling native C# sensor helper…", "[4/6] Building native CpuSensorHelper.exe & WattPulse.exe…");
        string buildPs1 = Path.Combine(installDir, "scripts", "build_helper.ps1");
        if (File.Exists(buildPs1))
        {
            RunHidden("powershell.exe", "-NoProfile -ExecutionPolicy Bypass -File \"" + buildPs1 + "\"", installDir);
        }

        report(85, "Configuring Windows auto-start & shortcuts…", "[5/6] Registering background task & shortcuts…");
        if (autoStart)
        {
            string autoPs1 = Path.Combine(installDir, "scripts", "install_autostart.ps1");
            if (File.Exists(autoPs1))
            {
                RunHidden("powershell.exe", "-NoProfile -ExecutionPolicy Bypass -File \"" + autoPs1 + "\"", installDir);
            }
        }

        string launcherExe = Path.Combine(installDir, "bin", "WattPulse.exe");
        string iconFile = Path.Combine(installDir, "assets", "wattpulse.ico");
        string iconLoc = File.Exists(iconFile) ? iconFile : (launcherExe + ",0");

        // Clean up any stale per-user Desktop duplicate and legacy Start Menu subfolder
        try
        {
            string staleDesk = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "WattPulse.lnk");
            if (File.Exists(staleDesk)) File.Delete(staleDesk);
            string legacyProgDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonPrograms), "WattPulse");
            if (Directory.Exists(legacyProgDir)) Directory.Delete(legacyProgDir, true);
        }
        catch { }

        if (desktopShortcut)
        {
            string pubDeskLnk = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonDesktopDirectory), "WattPulse.lnk");
            CreateShortcut(pubDeskLnk, launcherExe, installDir, null, iconLoc, "WattPulse PC Power Monitor");
        }
        if (startMenuShortcut)
        {
            string topStartLnk = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonPrograms), "WattPulse.lnk");
            CreateShortcut(topStartLnk, launcherExe, installDir, null, iconLoc, "WattPulse PC Power Monitor");
        }

        report(95, "Registering WattPulse (Publisher: RishCosine)…", "[6/6] Writing Windows Installed Apps & App Paths entries…");
        using (RegistryKey key = Registry.LocalMachine.CreateSubKey(@"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\WattPulse"))
        {
            key.SetValue("DisplayName", "WattPulse");
            key.SetValue("Publisher", "RishCosine");
            key.SetValue("DisplayVersion", "1.2.5");
            key.SetValue("InstallLocation", installDir);
            key.SetValue("InstallDate", DateTime.Now.ToString("yyyyMMdd"));
            key.SetValue("DisplayIcon", iconLoc);
            key.SetValue("UninstallString", "\"" + selfDest + "\" --uninstall");
            key.SetValue("QuietUninstallString", "\"" + selfDest + "\" --uninstall");
            key.SetValue("URLInfoAbout", "https://github.com/RishCosine/WattPulse");
            key.SetValue("NoModify", 1, RegistryValueKind.DWord);
            key.SetValue("NoRepair", 1, RegistryValueKind.DWord);
            key.SetValue("EstimatedSize", 4096, RegistryValueKind.DWord);
        }

        using (RegistryKey apKey = Registry.LocalMachine.CreateSubKey(@"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\WattPulse.exe"))
        {
            apKey.SetValue("", launcherExe);
            apKey.SetValue("Path", Path.Combine(installDir, "bin"));
        }

        RefreshShell();
        report(100, "Done!", "Installation finished successfully.");
    }
}

class InstallForm : Form
{
    private Panel[] _pages = new Panel[4];
    private int _step = 0;

    private Label _lblPyStatus;
    private Label _lblLhmStatus;
    private TextBox _txtPath;
    private CheckBox _chkDesktop;
    private CheckBox _chkStartMenu;
    private CheckBox _chkAutostart;
    private ProgressBar _progressBar;
    private Label _lblProgressPct;
    private Label _lblProgressStep;
    private TextBox _txtLog;
    private CheckBox _chkLaunchNow;
    private Label _lblDonePath;

    private Button _btnBack;
    private Button _btnNext;
    private Button _btnCancel;

    public InstallForm()
    {
        Text = "WattPulse Setup — RishCosine";
        Size = new Size(580, 460);
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = false;
        StartPosition = FormStartPosition.CenterScreen;
        BackColor = SetupTheme.Bg;
        ForeColor = SetupTheme.Text;
        Font = new Font("Segoe UI", 9.5f);
        try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { }

        BuildHeader();
        BuildPages();
        BuildFooter();
        ShowStep(0);
        CheckPrerequisitesAsync();
    }

    private void BuildHeader()
    {
        Panel header = new Panel();
        header.Dock = DockStyle.Top;
        header.Height = 68;
        header.BackColor = SetupTheme.HeaderBg;

        PictureBox pic = new PictureBox();
        pic.Size = new Size(36, 36);
        pic.Location = new Point(22, 16);
        pic.SizeMode = PictureBoxSizeMode.StretchImage;
        try { pic.Image = Icon.ExtractAssociatedIcon(Application.ExecutablePath).ToBitmap(); } catch { }
        header.Controls.Add(pic);

        Label title = new Label();
        title.Text = "WattPulse Setup";
        title.Font = new Font("Segoe UI", 13f, FontStyle.Bold);
        title.ForeColor = SetupTheme.Text;
        title.Location = new Point(68, 13);
        title.AutoSize = true;
        header.Controls.Add(title);

        Label sub = new Label();
        sub.Text = "Version 1.2.5  •  Publisher: RishCosine";
        sub.Font = new Font("Segoe UI", 8.8f);
        sub.ForeColor = SetupTheme.Muted;
        sub.Location = new Point(70, 38);
        sub.AutoSize = true;
        header.Controls.Add(sub);

        Panel sep = new Panel();
        sep.Dock = DockStyle.Bottom;
        sep.Height = 1;
        sep.BackColor = SetupTheme.Border;
        header.Controls.Add(sep);

        Controls.Add(header);
    }

    private void BuildPages()
    {
        for (int i = 0; i < 4; i++)
        {
            Panel p = new Panel();
            p.Location = new Point(0, 68);
            p.Size = new Size(564, 294);
            p.BackColor = SetupTheme.Bg;
            p.Visible = false;
            _pages[i] = p;
            Controls.Add(p);
        }

        // --- Page 0: Welcome ---
        Panel p0 = _pages[0];
        Label wTitle = new Label { Text = "Welcome to WattPulse", Font = new Font("Segoe UI", 13.5f, FontStyle.Bold), Location = new Point(26, 20), AutoSize = true };
        Label wDesc = new Label
        {
            Text = "WattPulse monitors your PC's live CPU, GPU, and estimated wall wattage (~16 MB RAM), breaks down power per app and game (Detail Mode), and calculates electricity costs for Malaysia & global tariffs.",
            Location = new Point(26, 54),
            Size = new Size(510, 56),
            ForeColor = SetupTheme.Muted
        };

        Panel checkCard = new Panel { Location = new Point(26, 122), Size = new Size(510, 118), BackColor = SetupTheme.CardBg };
        checkCard.Paint += (s, e) => ControlPaint.DrawBorder(e.Graphics, checkCard.ClientRectangle, SetupTheme.Border, ButtonBorderStyle.Solid);
        Label chkHdr = new Label { Text = "SYSTEM PREREQUISITE CHECK", Font = new Font("Segoe UI", 8f, FontStyle.Bold), ForeColor = SetupTheme.Muted, Location = new Point(16, 14), AutoSize = true };
        _lblPyStatus = new Label { Text = "• Python 3.10+: Checking...", Location = new Point(16, 44), Size = new Size(478, 22), ForeColor = SetupTheme.Text };
        _lblLhmStatus = new Label { Text = "• LibreHardwareMonitor Sensors: Checking...", Location = new Point(16, 72), Size = new Size(478, 22), ForeColor = SetupTheme.Text };
        checkCard.Controls.AddRange(new Control[] { chkHdr, _lblPyStatus, _lblLhmStatus });

        Label wNote = new Label { Text = "Missing components will be installed automatically during setup.", Location = new Point(26, 254), AutoSize = true, ForeColor = SetupTheme.Muted, Font = new Font("Segoe UI", 8.5f) };
        p0.Controls.AddRange(new Control[] { wTitle, wDesc, checkCard, wNote });

        // --- Page 1: Install Location & Options ---
        Panel p1 = _pages[1];
        Label oTitle = new Label { Text = "Choose Install Location & Options", Font = new Font("Segoe UI", 12.5f, FontStyle.Bold), Location = new Point(26, 18), AutoSize = true };
        Label oPathLbl = new Label { Text = "Destination Folder:", Location = new Point(26, 56), AutoSize = true, ForeColor = SetupTheme.Muted };

        _txtPath = new TextBox
        {
            Text = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "WattPulse"),
            Location = new Point(26, 78),
            Size = new Size(410, 26),
            BackColor = SetupTheme.InputBg,
            ForeColor = SetupTheme.Text,
            BorderStyle = BorderStyle.FixedSingle
        };
        Button btnBrowse = SetupTheme.MakeButton("Browse…", false);
        btnBrowse.Size = new Size(92, 26);
        btnBrowse.Location = new Point(444, 77);
        btnBrowse.Click += (s, e) =>
        {
            using (FolderBrowserDialog fbd = new FolderBrowserDialog())
            {
                fbd.SelectedPath = _txtPath.Text;
                if (fbd.ShowDialog() == DialogResult.OK)
                {
                    string picked = fbd.SelectedPath;
                    if (!picked.EndsWith("WattPulse", StringComparison.OrdinalIgnoreCase))
                        picked = Path.Combine(picked, "WattPulse");
                    _txtPath.Text = picked;
                }
            }
        };

        Panel optCard = new Panel { Location = new Point(26, 120), Size = new Size(510, 120), BackColor = SetupTheme.CardBg };
        optCard.Paint += (s, e) => ControlPaint.DrawBorder(e.Graphics, optCard.ClientRectangle, SetupTheme.Border, ButtonBorderStyle.Solid);
        _chkDesktop = new CheckBox { Text = "Create a Desktop shortcut (WattPulse)", Checked = true, Location = new Point(16, 16), AutoSize = true, ForeColor = SetupTheme.Text };
        _chkStartMenu = new CheckBox { Text = "Create Start Menu shortcuts", Checked = true, Location = new Point(16, 48), AutoSize = true, ForeColor = SetupTheme.Text };
        _chkAutostart = new CheckBox { Text = "Start WattPulse background tracker on Windows logon", Checked = true, Location = new Point(16, 80), AutoSize = true, ForeColor = SetupTheme.Text };
        optCard.Controls.AddRange(new Control[] { _chkDesktop, _chkStartMenu, _chkAutostart });

        Label oSafe = new Label { Text = "Saved data & backups in %LOCALAPPDATA%\\WattPulse are always preserved.", Location = new Point(26, 254), AutoSize = true, ForeColor = SetupTheme.Green, Font = new Font("Segoe UI", 8.5f) };
        p1.Controls.AddRange(new Control[] { oTitle, oPathLbl, _txtPath, btnBrowse, optCard, oSafe });

        // --- Page 2: Installing ---
        Panel p2 = _pages[2];
        Label iTitle = new Label { Text = "Installing WattPulse…", Font = new Font("Segoe UI", 12.5f, FontStyle.Bold), Location = new Point(26, 18), AutoSize = true };
        _lblProgressStep = new Label { Text = "Preparing installation…", Location = new Point(26, 54), Size = new Size(430, 20), ForeColor = SetupTheme.Accent };
        _lblProgressPct = new Label { Text = "0%", Location = new Point(480, 54), Size = new Size(56, 20), TextAlign = ContentAlignment.MiddleRight, ForeColor = SetupTheme.Text, Font = new Font("Segoe UI", 9f, FontStyle.Bold) };
        _progressBar = new ProgressBar { Location = new Point(26, 80), Size = new Size(510, 18), Minimum = 0, Maximum = 100 };
        _txtLog = new TextBox
        {
            Location = new Point(26, 112),
            Size = new Size(510, 162),
            Multiline = true,
            ReadOnly = true,
            ScrollBars = ScrollBars.Vertical,
            BackColor = SetupTheme.InputBg,
            ForeColor = SetupTheme.Muted,
            BorderStyle = BorderStyle.FixedSingle,
            Font = new Font("Consolas", 8.5f)
        };
        p2.Controls.AddRange(new Control[] { iTitle, _lblProgressStep, _lblProgressPct, _progressBar, _txtLog });

        // --- Page 3: Complete ---
        Panel p3 = _pages[3];
        Label fTitle = new Label { Text = "✓  WattPulse Installation Complete", Font = new Font("Segoe UI", 13.5f, FontStyle.Bold), ForeColor = SetupTheme.Green, Location = new Point(26, 28), AutoSize = true };
        _lblDonePath = new Label { Text = "Installed cleanly.", Location = new Point(26, 70), Size = new Size(510, 56), ForeColor = SetupTheme.Muted };
        Panel doneCard = new Panel { Location = new Point(26, 140), Size = new Size(510, 86), BackColor = SetupTheme.CardBg };
        doneCard.Paint += (s, e) => ControlPaint.DrawBorder(e.Graphics, doneCard.ClientRectangle, SetupTheme.Border, ButtonBorderStyle.Solid);
        _chkLaunchNow = new CheckBox { Text = "Launch WattPulse now (http://127.0.0.1:8765)", Checked = true, Location = new Point(16, 18), AutoSize = true, ForeColor = SetupTheme.Text, Font = new Font("Segoe UI", 9.5f, FontStyle.Bold) };
        Label fTip = new Label { Text = "You can uninstall anytime via Windows Settings → Apps → Installed Apps (RishCosine).", Location = new Point(16, 50), AutoSize = true, ForeColor = SetupTheme.Muted, Font = new Font("Segoe UI", 8.3f) };
        doneCard.Controls.AddRange(new Control[] { _chkLaunchNow, fTip });
        p3.Controls.AddRange(new Control[] { fTitle, _lblDonePath, doneCard });
    }

    private void BuildFooter()
    {
        Panel footer = new Panel { Dock = DockStyle.Bottom, Height = 58, BackColor = SetupTheme.HeaderBg };
        Panel sep = new Panel { Dock = DockStyle.Top, Height = 1, BackColor = SetupTheme.Border };
        footer.Controls.Add(sep);

        _btnBack = SetupTheme.MakeButton("< Back", false);
        _btnBack.Location = new Point(236, 13);
        _btnBack.Click += (s, e) => ShowStep(_step - 1);

        _btnNext = SetupTheme.MakeButton("Next >", true);
        _btnNext.Location = new Point(348, 13);
        _btnNext.Click += OnNextClick;

        _btnCancel = SetupTheme.MakeButton("Cancel", false);
        _btnCancel.Location = new Point(460, 13);
        _btnCancel.Click += (s, e) => Close();

        footer.Controls.AddRange(new Control[] { _btnBack, _btnNext, _btnCancel });
        Controls.Add(footer);
    }

    private void ShowStep(int idx)
    {
        _step = idx;
        for (int i = 0; i < 4; i++) _pages[i].Visible = (i == idx);

        _btnBack.Visible = (idx == 1);
        _btnCancel.Visible = (idx < 3);
        _btnCancel.Enabled = (idx != 2);
        _btnNext.Enabled = (idx != 2);

        if (idx == 0) _btnNext.Text = "Next >";
        else if (idx == 1) _btnNext.Text = "Install";
        else if (idx == 2) _btnNext.Text = "Installing…";
        else if (idx == 3) _btnNext.Text = "Finish";
    }

    private void CheckPrerequisitesAsync()
    {
        Thread t = new Thread(() =>
        {
            bool hasPy = SetupTheme.HasPython();
            string lhm = SetupTheme.FindLhmDll();
            try
            {
                BeginInvoke((MethodInvoker)delegate
                {
                    _lblPyStatus.Text = hasPy ? "• Python 3.10+: Detected ✓" : "• Python 3.10+: Not found (will install via winget)";
                    _lblPyStatus.ForeColor = hasPy ? SetupTheme.Green : SetupTheme.Amber;
                    _lblLhmStatus.Text = lhm != null ? "• LibreHardwareMonitor Sensors: Detected ✓" : "• LibreHardwareMonitor Sensors: Not found (will install via winget)";
                    _lblLhmStatus.ForeColor = lhm != null ? SetupTheme.Green : SetupTheme.Amber;
                });
            }
            catch { }
        });
        t.IsBackground = true;
        t.Start();
    }

    private void OnNextClick(object sender, EventArgs e)
    {
        if (_step == 0) { ShowStep(1); return; }
        if (_step == 1)
        {
            string target = _txtPath.Text.Trim();
            if (string.IsNullOrEmpty(target))
            {
                MessageBox.Show("Please select an installation folder.", "WattPulse Setup", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }
            ShowStep(2);
            RunInstallation(target, _chkDesktop.Checked, _chkStartMenu.Checked, _chkAutostart.Checked);
            return;
        }
        if (_step == 3)
        {
            if (_chkLaunchNow.Checked)
            {
                string exe = Path.Combine(_txtPath.Text.Trim(), "bin", "WattPulse.exe");
                if (File.Exists(exe))
                {
                    try
                    {
                        Process.Start(new ProcessStartInfo("explorer.exe", "\"" + exe + "\"") { UseShellExecute = false });
                    }
                    catch
                    {
                        try { Process.Start(new ProcessStartInfo(exe) { WorkingDirectory = _txtPath.Text.Trim() }); } catch { }
                    }
                }
            }
            Close();
        }
    }

    private void UpdateProgress(int pct, string status, string logLine)
    {
        try
        {
            BeginInvoke((MethodInvoker)delegate
            {
                _progressBar.Value = Math.Max(0, Math.Min(100, pct));
                _lblProgressPct.Text = pct + "%";
                if (!string.IsNullOrEmpty(status)) _lblProgressStep.Text = status;
                if (!string.IsNullOrEmpty(logLine)) _txtLog.AppendText(logLine + Environment.NewLine);
            });
        }
        catch { }
    }

    private void RunInstallation(string installDir, bool desktopShortcut, bool startMenuShortcut, bool autoStart)
    {
        Thread worker = new Thread(() =>
        {
            try
            {
                SetupTheme.ExecuteInstall(installDir, desktopShortcut, startMenuShortcut, autoStart, UpdateProgress);
                BeginInvoke((MethodInvoker)delegate
                {
                    _lblDonePath.Text = "WattPulse has been installed to:\r\n" + installDir + "\r\n\r\nPublisher: RishCosine • Auto-save protected in %LOCALAPPDATA%\\WattPulse";
                    ShowStep(3);
                });
            }
            catch (Exception ex)
            {
                BeginInvoke((MethodInvoker)delegate
                {
                    MessageBox.Show("Installation failed:\r\n" + ex.Message, "WattPulse Setup Error", MessageBoxButtons.OK, MessageBoxIcon.Error);
                    _btnCancel.Enabled = true;
                    _btnBack.Visible = true;
                    _btnNext.Enabled = true;
                    ShowStep(1);
                });
            }
        });
        worker.IsBackground = true;
        worker.Start();
    }
}

class UninstallForm : Form
{
    private CheckBox _chkDeleteData;
    private Button _btnUninstall;
    private Button _btnCancel;
    private Label _lblStatus;
    private string _installDir;

    public UninstallForm()
    {
        _installDir = DetectInstallDir();
        Text = "Uninstall WattPulse — RishCosine";
        Size = new Size(490, 290);
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = false;
        StartPosition = FormStartPosition.CenterScreen;
        BackColor = SetupTheme.Bg;
        ForeColor = SetupTheme.Text;
        Font = new Font("Segoe UI", 9.5f);
        try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch { }

        Label title = new Label { Text = "Uninstall WattPulse", Font = new Font("Segoe UI", 13f, FontStyle.Bold), Location = new Point(24, 22), AutoSize = true };
        Label sub = new Label
        {
            Text = "Publisher: RishCosine\r\nLocation: " + _installDir,
            Location = new Point(24, 54),
            Size = new Size(430, 40),
            ForeColor = SetupTheme.Muted
        };

        Panel card = new Panel { Location = new Point(24, 106), Size = new Size(428, 66), BackColor = SetupTheme.CardBg };
        card.Paint += (s, e) => ControlPaint.DrawBorder(e.Graphics, card.ClientRectangle, SetupTheme.Border, ButtonBorderStyle.Solid);
        _chkDeleteData = new CheckBox
        {
            Text = "Also delete saved wattage history & backups (%LOCALAPPDATA%\\WattPulse)",
            Checked = false,
            Location = new Point(14, 22),
            AutoSize = true,
            ForeColor = SetupTheme.Text
        };
        card.Controls.Add(_chkDeleteData);

        _lblStatus = new Label { Text = "", Location = new Point(24, 182), Size = new Size(430, 20), ForeColor = SetupTheme.Accent };

        _btnUninstall = SetupTheme.MakeButton("Uninstall", true);
        _btnUninstall.BackColor = SetupTheme.Red;
        _btnUninstall.ForeColor = Color.White;
        _btnUninstall.Location = new Point(236, 208);
        _btnUninstall.Click += OnUninstall;

        _btnCancel = SetupTheme.MakeButton("Cancel", false);
        _btnCancel.Location = new Point(348, 208);
        _btnCancel.Click += (s, e) => Close();

        Controls.AddRange(new Control[] { title, sub, card, _lblStatus, _btnUninstall, _btnCancel });
    }

    private string DetectInstallDir()
    {
        try
        {
            using (RegistryKey key = Registry.LocalMachine.OpenSubKey(@"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\WattPulse"))
            {
                if (key != null)
                {
                    object loc = key.GetValue("InstallLocation");
                    if (loc != null && Directory.Exists(loc.ToString())) return loc.ToString();
                }
            }
        }
        catch { }
        return AppDomain.CurrentDomain.BaseDirectory.TrimEnd(Path.DirectorySeparatorChar);
    }

    private void OnUninstall(object sender, EventArgs e)
    {
        _btnUninstall.Enabled = false;
        _btnCancel.Enabled = false;
        bool deleteData = _chkDeleteData.Checked;

        Thread t = new Thread(() =>
        {
            try
            {
                BeginInvoke((MethodInvoker)delegate { _lblStatus.Text = "Stopping WattPulse service & removing scheduled task…"; });
                SetupTheme.StopExistingWattPulse();
                SetupTheme.RunHidden("powershell.exe", "-NoProfile -ExecutionPolicy Bypass -Command \"Unregister-ScheduledTask -TaskName 'PCWattageTracker' -Confirm:$false -ErrorAction SilentlyContinue\"", null);

                BeginInvoke((MethodInvoker)delegate { _lblStatus.Text = "Removing shortcuts & registry entries…"; });
                string pubDeskLnk = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonDesktopDirectory), "WattPulse.lnk");
                if (File.Exists(pubDeskLnk)) File.Delete(pubDeskLnk);

                string deskLnk = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "WattPulse.lnk");
                if (File.Exists(deskLnk)) File.Delete(deskLnk);

                string topStartLnk = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonPrograms), "WattPulse.lnk");
                if (File.Exists(topStartLnk)) File.Delete(topStartLnk);

                string progDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonPrograms), "WattPulse");
                if (Directory.Exists(progDir)) Directory.Delete(progDir, true);

                Registry.LocalMachine.DeleteSubKeyTree(@"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\WattPulse", false);
                Registry.LocalMachine.DeleteSubKeyTree(@"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\WattPulse.exe", false);
                SetupTheme.RefreshShell();

                if (deleteData)
                {
                    string dataDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "WattPulse");
                    if (Directory.Exists(dataDir)) Directory.Delete(dataDir, true);
                }

                // Schedule clean removal of install folder after this process exits
                if (Directory.Exists(_installDir) && _installDir.IndexOf("WattPulse", StringComparison.OrdinalIgnoreCase) >= 0)
                {
                    ProcessStartInfo psi = new ProcessStartInfo("cmd.exe", "/c ping 127.0.0.1 -n 3 > nul & rmdir /s /q \"" + _installDir + "\"");
                    psi.CreateNoWindow = true;
                    psi.UseShellExecute = false;
                    psi.WindowStyle = ProcessWindowStyle.Hidden;
                    Process.Start(psi);
                }

                BeginInvoke((MethodInvoker)delegate
                {
                    MessageBox.Show("WattPulse has been uninstalled.", "WattPulse Uninstall", MessageBoxButtons.OK, MessageBoxIcon.Information);
                    Close();
                });
            }
            catch (Exception ex)
            {
                BeginInvoke((MethodInvoker)delegate
                {
                    MessageBox.Show("Uninstall error: " + ex.Message, "WattPulse Uninstall", MessageBoxButtons.OK, MessageBoxIcon.Error);
                    _btnUninstall.Enabled = true;
                    _btnCancel.Enabled = true;
                });
            }
        });
        t.IsBackground = true;
        t.Start();
    }
}

static class Program
{
    [STAThread]
    static int Main(string[] args)
    {
        bool silent = false;
        bool uninstall = false;
        string targetDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "WattPulse");

        foreach (string a in args)
        {
            if (string.Equals(a, "--uninstall", StringComparison.OrdinalIgnoreCase) ||
                string.Equals(a, "/uninstall", StringComparison.OrdinalIgnoreCase))
            {
                uninstall = true;
            }
            else if (string.Equals(a, "--silent", StringComparison.OrdinalIgnoreCase) ||
                     string.Equals(a, "/S", StringComparison.OrdinalIgnoreCase))
            {
                silent = true;
            }
            else if (a.StartsWith("--dir=", StringComparison.OrdinalIgnoreCase))
            {
                string val = a.Substring(6).Trim().Trim('"');
                if (!string.IsNullOrEmpty(val)) targetDir = val;
            }
        }

        if (silent && !uninstall)
        {
            try
            {
                SetupTheme.ExecuteInstall(targetDir, true, true, true, null);
                return 0;
            }
            catch
            {
                return 1;
            }
        }

        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        if (uninstall)
        {
            Application.Run(new UninstallForm());
            return 0;
        }
        Application.Run(new InstallForm());
        return 0;
    }
}
