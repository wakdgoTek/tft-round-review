// Opt-in, per-user launcher. No capture, game hooks or network access.
using System;
using System.Diagnostics;
using System.IO;
using System.Threading;
using Microsoft.Win32;

internal static class TftWatcher {
    const string RunKey = @"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run";
    const string Name = "HexNoteTFT";
    const string Game = "TFTClient-Win64-Shipping";
    const string App = "TFT-Round-Review";

    internal sealed class Session {
        int last;
        public bool ShouldLaunch(int gamePid, bool running) {
            bool launch = gamePid > 0 && gamePid != last && !running;
            last = gamePid;
            return launch;
        }
    }

    static int Find(string name, int session) {
        int result = 0;
        foreach (Process proc in Process.GetProcessesByName(name)) {
            using (proc) {
                try {
                    if (proc.SessionId == session && (result == 0 || proc.Id < result))
                        result = proc.Id;
                } catch (InvalidOperationException) {}
                  catch (System.ComponentModel.Win32Exception) {}
            }
        }
        return result;
    }

    static int Main() {
        try {
            string folder = AppDomain.CurrentDomain.BaseDirectory;
            string target = Path.Combine(folder, App + ".exe");
            string expected = "\"" + System.Reflection.Assembly.GetExecutingAssembly().Location + "\"";
            int session;
            using (Process self = Process.GetCurrentProcess()) session = self.SessionId;
            bool first;
            using (var lease = new Mutex(false, @"Local\HexNoteTftWatcher", out first)) {
                if (!first) return 0;
                var state = new Session();
                while (String.Equals(Registry.GetValue(RunKey,Name,null) as string, expected,
                                     StringComparison.OrdinalIgnoreCase)) {
                    int game = Find(Game,session);
                    if (File.Exists(target) && state.ShouldLaunch(game, game != 0 && Find(App,session) != 0)) {
                        try {
                            var info = new ProcessStartInfo(target,"--tft-launch");
                            info.WorkingDirectory = folder;
                            info.UseShellExecute = false;
                            using (Process child = Process.Start(info)) {}
                        } catch (System.ComponentModel.Win32Exception) {
                            state = new Session();
                        }
                    }
                    Thread.Sleep(4000);
                }
            }
            return 0;
        } catch (Exception) { return 1; }
    }
}
