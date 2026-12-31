// 客户洞察分析系统 · Windows 启动器
// 编译：launcher\windows\build.bat（使用 Windows 自带的 .NET Framework 4 的 csc.exe，无需安装任何依赖）
// 双击「客户洞察分析系统.exe」：检查本地服务 → 没启动就后台启动 app\server.py（无黑窗）→ 用 Edge/Chrome 应用窗口打开
// 退出：点页面左下角「⏻ 退出系统」。
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

namespace CustomerInsightLauncher
{
    class PyCmd
    {
        public string Exe;
        public string Pre;
        public string Display { get { return (Pre + " " + Exe).Trim(); } }
    }

    static class Program
    {
        const string AppId = "customer-insight";
        static string Root;
        static string Port;
        static string Url;
        static string LogFile;

        [STAThread]
        static int Main(string[] args)
        {
            Root = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\', '/');
            // exe 也可能放在 launcher\windows 下：往上找含 app\server.py 的目录
            string dir = Root;
            for (int i = 0; i < 4; i++)
            {
                if (File.Exists(Path.Combine(dir, "app\\server.py"))) { Root = dir; break; }
                DirectoryInfo parent = Directory.GetParent(dir);
                if (parent == null) break;
                dir = parent.FullName;
            }
            string serverPy = Path.Combine(Root, "app\\server.py");
            if (!File.Exists(serverPy))
            {
                Fail("找不到程序文件：\n" + serverPy + "\n\n请把「客户洞察分析系统.exe」放在项目文件夹里（和 app 文件夹、start.bat 同一层）再双击。\n如果是从压缩包解压的，请先完整解压后再运行。");
                return 1;
            }

            Port = Environment.GetEnvironmentVariable("CI_PORT");
            if (string.IsNullOrEmpty(Port)) Port = "8765";
            Url = "http://127.0.0.1:" + Port;
            string dataDir = Environment.GetEnvironmentVariable("CI_DATA_DIR");
            if (string.IsNullOrEmpty(dataDir)) dataDir = Path.Combine(Root, "app\\data");
            try { Directory.CreateDirectory(dataDir); } catch { }
            LogFile = Path.Combine(dataDir, "launcher.log");

            bool createdNew;
            using (Mutex mutex = new Mutex(true, "Local\\customer-insight-launcher", out createdNew))
            {
                if (!createdNew)
                {
                    // 另一个启动器正在启动服务：等它完成
                    try { mutex.WaitOne(15000); } catch { }
                }
                try
                {
                    if (!HealthOk(1200))
                    {
                        PyCmd py = FindPython();
                        if (py == null)
                        {
                            Fail("没有找到 Python 3.9 及以上版本。\n\n请先安装 Python 3（https://www.python.org/downloads/），安装时勾选「Add python.exe to PATH」，装好后重新双击本程序。");
                            return 1;
                        }
                        RotateLog();
                        AppendLog("==== " + DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + " 启动：" + py.Display + " \"" + serverPy + "\" " + Port);
                        ProcessStartInfo psi = new ProcessStartInfo(py.Exe, (py.Pre + " \"" + serverPy + "\" " + Port).Trim());
                        psi.UseShellExecute = false;
                        psi.CreateNoWindow = true;
                        psi.WindowStyle = ProcessWindowStyle.Hidden;
                        psi.WorkingDirectory = Root;
                        psi.EnvironmentVariables["CI_LOG_FILE"] = LogFile;
                        psi.EnvironmentVariables["PYTHONUTF8"] = "1";
                        psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
                        // 安装包内置 Python 时，把 runtime\python 放到 PATH 最前面，供 wecom-agent 调用 python 使用
                        string bundledPyDir = Path.Combine(Root, "runtime\\python");
                        if (Directory.Exists(bundledPyDir))
                        {
                            string oldPath = Environment.GetEnvironmentVariable("PATH") ?? "";
                            psi.EnvironmentVariables["PATH"] = bundledPyDir + ";" + oldPath;
                        }
                        try { Process.Start(psi); }
                        catch (Exception ex)
                        {
                            Fail("启动 Python 失败：\n" + ex.Message + "\n\nPython：\n" + py.Display);
                            return 1;
                        }
                        bool ok = false;
                        for (int i = 0; i < 160; i++)
                        {
                            if (HealthOk(800)) { ok = true; break; }
                            Thread.Sleep(250);
                        }
                        if (!ok)
                        {
                            string tail = TailLog(400);
                            if (tail.Contains("Address already in use") || tail.Contains("10048"))
                                Fail("端口 " + Port + " 被其他程序占用了。\n\n请关闭占用该端口的程序，或设置环境变量 CI_PORT 用另一个端口后再启动。");
                            else
                                Fail("本地服务启动失败（端口 " + Port + "）。\n\n日志：" + LogFile + "\n\n" + tail);
                            return 1;
                        }
                    }
                }
                finally
                {
                    if (createdNew) { try { mutex.ReleaseMutex(); } catch { } }
                }
            }

            if (Environment.GetEnvironmentVariable("CI_NO_BROWSER") == "1") return 0;
            OpenWindow();
            return 0;
        }

        static void Fail(string msg)
        {
            MessageBox.Show(msg, "客户洞察分析系统", MessageBoxButtons.OK, MessageBoxIcon.Warning);
        }

        static void AppendLog(string line)
        {
            try { File.AppendAllText(LogFile, line + "\r\n", Encoding.UTF8); } catch { }
        }

        static void RotateLog()
        {
            try
            {
                if (File.Exists(LogFile) && new FileInfo(LogFile).Length > 2000000)
                {
                    if (File.Exists(LogFile + ".1")) File.Delete(LogFile + ".1");
                    File.Move(LogFile, LogFile + ".1");
                }
            }
            catch { }
        }

        static string TailLog(int maxChars)
        {
            try
            {
                string text = File.ReadAllText(LogFile, Encoding.UTF8);
                text = text.Replace("\r", "").Replace("\n", " | ");
                if (text.Length > maxChars) text = text.Substring(text.Length - maxChars);
                return text;
            }
            catch { return ""; }
        }

        static bool HealthOk(int timeoutMs)
        {
            try
            {
                HttpWebRequest req = (HttpWebRequest)WebRequest.Create(Url + "/api/health");
                req.Timeout = timeoutMs;
                req.ReadWriteTimeout = timeoutMs;
                req.Proxy = null;
                req.KeepAlive = false;
                using (HttpWebResponse resp = (HttpWebResponse)req.GetResponse())
                using (StreamReader sr = new StreamReader(resp.GetResponseStream(), Encoding.UTF8))
                {
                    string body = sr.ReadToEnd();
                    return body.IndexOf(AppId, StringComparison.Ordinal) >= 0;
                }
            }
            catch { return false; }
        }

        static PyCmd TestPython(string exe, string pre)
        {
            try
            {
                ProcessStartInfo psi = new ProcessStartInfo(exe, (pre + " -c \"import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)\"").Trim());
                psi.UseShellExecute = false;
                psi.CreateNoWindow = true;
                psi.WindowStyle = ProcessWindowStyle.Hidden;
                psi.RedirectStandardOutput = true;
                psi.RedirectStandardError = true;
                using (Process p = Process.Start(psi))
                {
                    if (!p.WaitForExit(6000))
                    {
                        try { p.Kill(); } catch { }
                        return null;
                    }
                    if (p.ExitCode == 0) return new PyCmd { Exe = exe, Pre = pre };
                }
            }
            catch { }
            return null;
        }

        static List<string> WhereExe(string name)
        {
            List<string> list = new List<string>();
            try
            {
                ProcessStartInfo psi = new ProcessStartInfo("cmd.exe", "/c where " + name);
                psi.UseShellExecute = false;
                psi.CreateNoWindow = true;
                psi.WindowStyle = ProcessWindowStyle.Hidden;
                psi.RedirectStandardOutput = true;
                psi.RedirectStandardError = true;
                using (Process p = Process.Start(psi))
                {
                    string outp = p.StandardOutput.ReadToEnd();
                    p.WaitForExit(3000);
                    foreach (string line in outp.Split(new string[] { "\r\n", "\n" }, StringSplitOptions.RemoveEmptyEntries))
                    {
                        string t = line.Trim();
                        if (t.Length > 0 && File.Exists(t)) list.Add(t);
                    }
                }
            }
            catch { }
            return list;
        }

        static PyCmd FindPython()
        {
            List<PyCmd> cands = new List<PyCmd>();
            string envPy = Environment.GetEnvironmentVariable("CI_PYTHON");
            if (!string.IsNullOrEmpty(envPy)) cands.Add(new PyCmd { Exe = envPy, Pre = "" });

            // 0) 安装包内置的便携 Python（runtime\python）
            string bundledPython = Path.Combine(Root, "runtime\\python\\python.exe");
            if (File.Exists(bundledPython)) cands.Add(new PyCmd { Exe = bundledPython, Pre = "" });

            // 1) python.org 安装的 Python（注册表）
            string[] regPaths = new string[] { "SOFTWARE\\Python\\PythonCore", "SOFTWARE\\WOW6432Node\\Python\\PythonCore" };
            RegistryKey[] hives = new RegistryKey[] { Registry.LocalMachine, Registry.CurrentUser };
            foreach (RegistryKey hive in hives)
            {
                foreach (string regPath in regPaths)
                {
                    try
                    {
                        using (RegistryKey core = hive.OpenSubKey(regPath))
                        {
                            if (core == null) continue;
                            foreach (string ver in core.GetSubKeyNames())
                            {
                                try
                                {
                                    using (RegistryKey ip = core.OpenSubKey(ver + "\\InstallPath"))
                                    {
                                        if (ip == null) continue;
                                        string exe = ip.GetValue("ExecutablePath") as string;
                                        if (!string.IsNullOrEmpty(exe)) cands.Add(new PyCmd { Exe = exe, Pre = "" });
                                        else
                                        {
                                            string dirPath = ip.GetValue(null) as string;
                                            if (!string.IsNullOrEmpty(dirPath)) cands.Add(new PyCmd { Exe = Path.Combine(dirPath, "python.exe"), Pre = "" });
                                        }
                                    }
                                }
                                catch { }
                            }
                        }
                    }
                    catch { }
                }
            }

            // 2) 常见安装目录 %LocalAppData%\Programs\Python\Python3*
            try
            {
                string pyDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs\\Python");
                if (Directory.Exists(pyDir))
                {
                    foreach (string d in Directory.GetDirectories(pyDir, "Python3*"))
                        cands.Add(new PyCmd { Exe = Path.Combine(d, "python.exe"), Pre = "" });
                }
            }
            catch { }

            // 3) PATH 上的 python / python3 / py（跳过 WindowsApps 的微软商店占位别名）
            foreach (string name in new string[] { "python", "python3", "py" })
            {
                foreach (string exe in WhereExe(name))
                {
                    if (exe.IndexOf("WindowsApps", StringComparison.OrdinalIgnoreCase) >= 0) continue;
                    cands.Add(new PyCmd { Exe = exe, Pre = name == "py" ? "-3" : "" });
                }
            }

            foreach (PyCmd c in cands)
            {
                if (string.IsNullOrEmpty(c.Exe) || !File.Exists(c.Exe)) continue;
                PyCmd ok = TestPython(c.Exe, c.Pre);
                if (ok != null) return ok;
            }
            return null;
        }

        static void OpenWindow()
        {
            string[] browsers = new string[] {
                Environment.ExpandEnvironmentVariables("%ProgramFiles(x86)%\\Microsoft\\Edge\\Application\\msedge.exe"),
                Environment.ExpandEnvironmentVariables("%ProgramFiles%\\Microsoft\\Edge\\Application\\msedge.exe"),
                Environment.ExpandEnvironmentVariables("%LocalAppData%\\Microsoft\\Edge\\Application\\msedge.exe"),
                Environment.ExpandEnvironmentVariables("%ProgramFiles%\\Google\\Chrome\\Application\\chrome.exe"),
                Environment.ExpandEnvironmentVariables("%ProgramFiles(x86)%\\Google\\Chrome\\Application\\chrome.exe"),
                Environment.ExpandEnvironmentVariables("%LocalAppData%\\Google\\Chrome\\Application\\chrome.exe")
            };
            foreach (string b in browsers)
            {
                if (File.Exists(b))
                {
                    try
                    {
                        ProcessStartInfo psi = new ProcessStartInfo(b, "--app=" + Url + " --window-size=1440,920");
                        psi.UseShellExecute = false;
                        Process.Start(psi);
                        return;
                    }
                    catch { }
                }
            }
            try { Process.Start(Url); }
            catch (Exception ex) { Fail("无法自动打开浏览器窗口：\n" + ex.Message + "\n\n请手动打开浏览器访问 " + Url); }
        }
    }
}
