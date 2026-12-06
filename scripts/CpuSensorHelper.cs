// Copyright (c) 2026 Farish Syahmi (RishCosine). All Rights Reserved.
// Licensed under the WattPulse Source-Available Non-Commercial License (see LICENSE).
// Official repository: https://github.com/RishCosine/WattPulse

using System;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;
using System.Threading;
using LibreHardwareMonitor.Hardware;

[assembly: AssemblyTitle("WattPulse CPU Sensor Helper")]
[assembly: AssemblyDescription("Native CPU RAPL Power Telemetry Helper")]
[assembly: AssemblyProduct("WattPulse")]
[assembly: AssemblyCompany("RishCosine")]
[assembly: AssemblyCopyright("Copyright © 2026 RishCosine")]
[assembly: AssemblyVersion("1.1.0.0")]
[assembly: AssemblyFileVersion("1.1.0.0")]

class CpuSensorHelper
{
    private static string _lhmDir = "";

    [DllImport("kernel32.dll")]
    private static extern bool SetProcessWorkingSetSize(IntPtr hProcess, IntPtr dwMinimumWorkingSetSize, IntPtr dwMaximumWorkingSetSize);

    private static void TrimWorkingSet()
    {
        try
        {
            GC.Collect();
            GC.WaitForPendingFinalizers();
            SetProcessWorkingSetSize(Process.GetCurrentProcess().Handle, (IntPtr)(-1), (IntPtr)(-1));
        }
        catch { }
    }

    static int Main(string[] args)
    {
        if (args.Length < 1 || string.IsNullOrEmpty(args[0]))
        {
            Console.Error.WriteLine("Usage: CpuSensorHelper.exe <LhmDirectory> [IntervalSeconds]");
            return 1;
        }

        _lhmDir = args[0];
        if (File.Exists(_lhmDir))
        {
            _lhmDir = Path.GetDirectoryName(_lhmDir);
        }

        int intervalMs = 10000;
        if (args.Length >= 2)
        {
            int sec;
            if (int.TryParse(args[1], out sec) && sec >= 1)
            {
                intervalMs = sec * 1000;
            }
        }

        AppDomain.CurrentDomain.AssemblyResolve += OnAssemblyResolve;
        return RunSensorLoop(intervalMs);
    }

    private static Assembly OnAssemblyResolve(object sender, ResolveEventArgs args)
    {
        string simpleName = new AssemblyName(args.Name).Name;
        string candidate = Path.Combine(_lhmDir, simpleName + ".dll");
        if (File.Exists(candidate))
        {
            return Assembly.LoadFrom(candidate);
        }
        return null;
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    private static int RunSensorLoop(int intervalMs)
    {
        Computer comp = new Computer();
        comp.IsCpuEnabled = true;

        try
        {
            comp.Open();

            foreach (IHardware hw in comp.Hardware)
            {
                hw.Update();
            }
            Thread.Sleep(500);

            TrimWorkingSet();
            int loopCount = 0;

            while (true)
            {
                string cpuName = "";
                double cpuPackage = 0.0;
                double cpuCores = 0.0;
                double cpuLoad = 0.0;

                foreach (IHardware hw in comp.Hardware)
                {
                    hw.Update();
                    cpuName = hw.Name ?? "";
                    foreach (ISensor s in hw.Sensors)
                    {
                        if (!s.Value.HasValue) continue;
                        if (s.SensorType == SensorType.Power)
                        {
                            if (s.Name == "CPU Package") cpuPackage = Math.Round((double)s.Value.Value, 2);
                            else if (s.Name == "CPU Cores") cpuCores = Math.Round((double)s.Value.Value, 2);
                        }
                        else if (s.SensorType == SensorType.Load && s.Name == "CPU Total")
                        {
                            cpuLoad = Math.Round((double)s.Value.Value, 1);
                        }
                    }
                }

                string safeName = cpuName.Replace("\\", "\\\\").Replace("\"", "\\\"");
                string json = string.Format(
                    CultureInfo.InvariantCulture,
                    "{{\"cpu_name\":\"{0}\",\"cpu_package_w\":{1:0.##},\"cpu_cores_w\":{2:0.##},\"cpu_load_pct\":{3:0.#}}}",
                    safeName, cpuPackage, cpuCores, cpuLoad
                );

                Console.Out.WriteLine(json);
                Console.Out.Flush();

                loopCount++;
                if (loopCount % 60 == 0)
                {
                    TrimWorkingSet();
                }

                Thread.Sleep(intervalMs);
            }
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine(ex.Message);
            return 1;
        }
        finally
        {
            try { comp.Close(); } catch { }
        }
    }
}
