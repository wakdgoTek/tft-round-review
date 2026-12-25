import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

import desktop
import tft_startup


class TftStartupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        bundle = self.folder / 'bundle'
        bundle.mkdir()
        (bundle / tft_startup.HELPER).write_bytes(b'fixture')
        self.reg = MagicMock()
        self.reg.QueryValueEx.side_effect = FileNotFoundError
        self.spawn = Mock()
        self.startup = tft_startup.Startup(self.folder / 'app.exe', bundle, self.reg, self.spawn)

    def test_opt_in_only_and_reversible(self):
        self.assertFalse(self.startup.status())
        self.assertFalse(self.startup.helper.exists())
        self.spawn.assert_not_called()
        self.assertTrue(self.startup.configure(True))
        cmd = self.reg.SetValueEx.call_args.args[-1]
        self.assertEqual(cmd, '"' + str(self.startup.helper) + '"')
        self.reg.QueryValueEx.side_effect = None
        self.reg.QueryValueEx.return_value = (cmd,1)
        self.assertTrue(self.startup.status())
        self.spawn.assert_called_once()
        self.assertFalse(self.startup.configure(False))
        self.reg.DeleteValue.assert_called_once()

    def test_failure_rolls_back_and_respects_other_installations(self):
        self.spawn.side_effect = OSError()
        with self.assertRaises(OSError):
            self.startup.configure(True)
        self.reg.DeleteValue.assert_called_once()
        self.reg.QueryValueEx.side_effect = None
        self.reg.QueryValueEx.return_value = ('another install',1)
        for flag in [True,False]:
            with self.assertRaises(OSError):
                self.startup.configure(flag)
        with self.assertRaises(ValueError):
            self.startup.configure('false')
        self.reg.DeleteValue.assert_called_once()

    def test_game_signal_never_activates_existing_window(self):
        args = SimpleNamespace(cleanup_update=None,tft_launch=True,port=0,update_error='',no_browser=False,browser=False)
        with patch.object(desktop.windows_instance,'Signal') as signal, patch.object(desktop,'run_desktop',return_value=0) as run, patch.object(desktop,'set_app_identity'):
            lease = signal.return_value.__enter__.return_value
            lease.existing = True
            desktop.launch_once(self.folder / 'a.exe',args)
            lease.send.assert_not_called()
            run.assert_not_called()
            lease.existing = False
            desktop.launch_once(self.folder / 'a.exe',args)
            self.assertTrue(run.call_args.kwargs['game_launch'])
            self.assertFalse(run.call_args.args[3])

    @unittest.skipUnless(os.name=='nt','Windows compiler')
    def test_real_watcher_transitions_without_registering_or_launching_apps(self):
        compiler = Path(os.environ['WINDIR']) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
        test = self.folder / 'Transition.cs'
        test.write_text('''class Transition {
          static int Main() {
            var s = new TftWatcher.Session();
            if(s.ShouldLaunch(0,false) || !s.ShouldLaunch(11,false)) return 1;
            if(s.ShouldLaunch(11,false) || s.ShouldLaunch(12,true)) return 2;
            if(s.ShouldLaunch(12,false) || !s.ShouldLaunch(13,false)) return 3;
            return 0;
          }
        }''')
        exe = self.folder / 'Transition.exe'
        subprocess.run([compiler,'/nologo','/target:winexe','/main:Transition','/out:'+str(exe),
                        Path(__file__).resolve().parents[1]/'TftWatcher.cs',test],check=True)
        subprocess.run([exe],check=True,timeout=10)
