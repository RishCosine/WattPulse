using System;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Reflection;
using System.Threading;

[assembly: AssemblyTitle("WattPulse")]
[assembly: AssemblyDescription("WattPulse PC Power & Electricity Cost Monitor")]
[assembly: AssemblyProduct("WattPulse")]
[assembly: AssemblyCompany("RishCosine")]
[assembly: AssemblyCopyright("Copyright © 2026 RishCosine")]
[assembly: AssemblyVersion("1.1.0.0")]
[assembly: AssemblyFileVersion("1.1.0.0")]

class WattPulseLauncher
{
    private const string Url = "http://127.0.0.1:8765";

    [STAThread]
    static void Main()
    {
        string baseDir = AppDomain.CurrentDomain.BaseDirectory;
        string appDir = File.Exists(Path.Combine(baseDir, "tracker.py"))
            ? baseDir
            : Directory.GetParent(baseDir.TrimEnd(Path.DirectorySeparatorChar)).FullName;

        if (!IsServerAlive())
        {
            StartTracker(appDir);
            for (int i = 0; i < 20; i++)
            {
                if (IsServerAlive()) break;
                Thread.Sleep(250);
            }
        }

        OpenAppWindow();
    }

    private static bool IsServerAlive()
    {
        try
        {
            HttpWebRequest req = (HttpWebRequest)WebRequest.Create(Url + "/api/stats");
            req.Timeout = 300;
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

    private static void OpenAppWindow()
    {
        string[] browserCandidates = new string[]
        {
            @"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            @"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            @"C:\Program Files\Google\Chrome\Application\chrome.exe",
            @"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"
        };

        foreach (string exe in browserCandidates)
        {
            if (File.Exists(exe))
            {
                ProcessStartInfo psi = new ProcessStartInfo();
                psi.FileName = exe;
                psi.Arguments = "--app=" + Url + " --window-size=1280,840";
                psi.UseShellExecute = false;
                Process.Start(psi);
                return;
            }
        }

        Process.Start(new ProcessStartInfo(Url) { UseShellExecute = true });
    }
}
