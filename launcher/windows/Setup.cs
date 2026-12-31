// 客户洞察分析系统 · Windows 安装程序
// 编译：launcher\windows\build_installer.ps1（使用 Windows 自带的 .NET Framework csc.exe）
// 内嵌 payload.zip，安装到 %LOCALAPPDATA%\Programs\LingxingCustomerInsight，创建桌面/开始菜单快捷方式。
// 覆盖安装时保留 app\data 下的客户数据与设置。
using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;

namespace CustomerInsightSetup
{
    static class Program
    {
        const string AppName = "客户洞察分析系统";
        const string ResourceName = "payload.zip";

        [STAThread]
        static int Main(string[] args)
        {
            bool silent = false;
            string target = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "Programs\\LingxingCustomerInsight");
            foreach (string a in args)
            {
                if (a == "/S" || a == "/silent" || a == "--silent") silent = true;
                if (a.StartsWith("/DIR=")) target = a.Substring(5).Trim('"');
            }

            if (!silent)
            {
                string note = Directory.Exists(target)
                    ? "检测到已安装过，将覆盖程序文件并保留已有数据。"
                    : "首次安装。";
                DialogResult r = MessageBox.Show(
                    AppName + "\n\n将安装到：\n" + target + "\n\n" + note + "\n\n是否继续？",
                    AppName + " 安装程序",
                    MessageBoxButtons.YesNo,
                    MessageBoxIcon.Question);
                if (r != DialogResult.Yes) return 0;
            }

            if (HealthOk())
            {
                if (silent) return 2;
                MessageBox.Show(
                    "检测到系统正在运行。\n\n请先打开系统，在页面左下角点击「退出系统」，关闭后再重新运行安装程序。",
                    AppName + " 安装程序",
                    MessageBoxButtons.OK,
                    MessageBoxIcon.Warning);
                return 2;
            }

            try
            {
                Directory.CreateDirectory(target);
                string exe = Path.Combine(target, "客户洞察分析系统.exe");
                string zip = Path.Combine(Path.GetTempPath(), "ci_setup_" + Guid.NewGuid().ToString("N") + ".zip");
                try
                {
                    Assembly asm = Assembly.GetExecutingAssembly();
                    Stream res = null;
                    foreach (string name in asm.GetManifestResourceNames())
                    {
                        if (name == ResourceName || name.EndsWith("." + ResourceName, StringComparison.OrdinalIgnoreCase))
                        {
                            res = asm.GetManifestResourceStream(name);
                            break;
                        }
                    }
                    if (res == null) throw new Exception("安装包资源缺失（payload.zip）。");
                    using (res)
                    using (FileStream fs = File.Create(zip))
                    {
                        res.CopyTo(fs);
                    }

                    ExtractZip(zip, target);

                    if (!File.Exists(exe)) throw new Exception("安装完成后未找到启动程序：" + exe);

                    CreateShortcut(Path.Combine(
                        Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), AppName + ".lnk"), exe, target);
                    CreateShortcut(Path.Combine(
                        Environment.GetFolderPath(Environment.SpecialFolder.Programs), AppName + ".lnk"), exe, target);
                }
                finally
                {
                    try { File.Delete(zip); } catch { }
                }

                if (silent) return 0;
                DialogResult launch = MessageBox.Show(
                    "安装完成！\n\n已创建桌面快捷方式「" + AppName + "」。\n是否现在启动？",
                    AppName + " 安装程序",
                    MessageBoxButtons.YesNo,
                    MessageBoxIcon.Information);
                if (launch == DialogResult.Yes)
                {
                    ProcessStartInfo psi = new ProcessStartInfo(exe);
                    psi.WorkingDirectory = target;
                    Process.Start(psi);
                }
                return 0;
            }
            catch (Exception ex)
            {
                if (silent) return 1;
                MessageBox.Show("安装失败：\n" + ex.Message, AppName + " 安装程序", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 1;
            }
        }

        static void ExtractZip(string zip, string target)
        {
            string root = Path.GetFullPath(target);
            if (!root.EndsWith(Path.DirectorySeparatorChar.ToString())) root += Path.DirectorySeparatorChar;
            using (ZipArchive archive = ZipFile.OpenRead(zip))
            {
                foreach (ZipArchiveEntry entry in archive.Entries)
                {
                    string dest = Path.GetFullPath(Path.Combine(target, entry.FullName.Replace('/', Path.DirectorySeparatorChar)));
                    if (!dest.StartsWith(root, StringComparison.OrdinalIgnoreCase) && dest != root.TrimEnd(Path.DirectorySeparatorChar))
                        throw new Exception("安装包包含非法路径：" + entry.FullName);
                    if (entry.Name.Length == 0)
                    {
                        Directory.CreateDirectory(dest);
                        continue;
                    }
                    Directory.CreateDirectory(Path.GetDirectoryName(dest));
                    entry.ExtractToFile(dest, true);
                }
            }
        }

        static void CreateShortcut(string lnkPath, string exe, string workDir)
        {
            Type shellType = Type.GetTypeFromProgID("WScript.Shell");
            if (shellType == null) return;
            object shell = Activator.CreateInstance(shellType);
            object sc = shellType.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell, new object[] { lnkPath });
            Type scType = sc.GetType();
            scType.InvokeMember("TargetPath", BindingFlags.SetProperty, null, sc, new object[] { exe });
            scType.InvokeMember("WorkingDirectory", BindingFlags.SetProperty, null, sc, new object[] { workDir });
            scType.InvokeMember("IconLocation", BindingFlags.SetProperty, null, sc, new object[] { exe + ",0" });
            scType.InvokeMember("Description", BindingFlags.SetProperty, null, sc, new object[] { AppName });
            scType.InvokeMember("Save", BindingFlags.InvokeMethod, null, sc, null);
        }

        static bool HealthOk()
        {
            try
            {
                HttpWebRequest req = (HttpWebRequest)WebRequest.Create("http://127.0.0.1:8765/api/health");
                req.Timeout = 800;
                req.ReadWriteTimeout = 800;
                req.Proxy = null;
                req.KeepAlive = false;
                using (HttpWebResponse resp = (HttpWebResponse)req.GetResponse())
                using (StreamReader sr = new StreamReader(resp.GetResponseStream()))
                {
                    return sr.ReadToEnd().IndexOf("customer-insight", StringComparison.Ordinal) >= 0;
                }
            }
            catch { return false; }
        }
    }
}
