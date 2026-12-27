"""Run deployment shell fragments against a disposable local HU tree."""
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
api = runpy.run_path(str(TOOLS / 'pulse'))


class Plugin(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.base = self.root / 'var/opt/hmi/data/ID5'
        self.base.mkdir(parents=True)
        self.live = self.base / 'Plugins/Pulse'
        self.files = api['package']()
        self.corrupt = ''
        self.connector = 17
        self.calls = []

    def remote(self, script, data=b''):
        self.calls.append(script)
        if script.startswith('test "$(uname'):
            return b''
        if script == 'cat /opt/sys/etc/nbt_version.txt':
            return b'NBTevo_X20511I\r\n'
        if script.startswith('cat /opt/hmi/ID5/lib/'):
            return b'wrong library'
        if 'ls -a1 /opt/hmi/ID5/data/ro/PluginsCoded;' in script:
            return b'.\n..\nActiveSeating\nSecurityMenu\n'
        if script.endswith('.manifest') and 'PluginsCoded' in script:
            value = self.connector if 'ActiveSeating' in script else 200
            return f'<plugin><pluginAppConnector><id>{value}</id></pluginAppConnector></plugin>'.encode()
        if script.startswith('test ! -L /opt/'):
            return b'absent\n'
        self.assertIn(api['BASE'], script)
        cmd = script.replace(api['BASE'], str(self.base)).replace('ls -ld .', 'echo drwx------ 2 root')
        result = subprocess.check_output(['sh', '-ec', cmd], input=data)
        if self.corrupt and self.corrupt in script and script.endswith('cat libPulse.so'):
            return b'corrupt'
        return result

    def execute(self, action):
        from unittest.mock import patch
        with patch.dict(api['preflight'].__globals__, LIBS={}):
            api['deploy'](self.remote, action, self.files)

    def test_roundtrip(self):
        self.execute('check')
        self.assertFalse(self.live.parent.exists())
        self.execute('install')
        self.execute('install')
        self.assertEqual(len([s for s in self.calls if 'cat >' in s]), 4)
        self.execute('remove')
        self.assertFalse(self.live.exists())
        backup, = self.base.glob('.pulse-backup-*')
        self.assertEqual({p.name: p.read_bytes() for p in backup.iterdir()}, self.files)
        self.execute('remove')

    def test_conflict(self):
        self.connector = 223
        with self.assertRaises(ValueError):
            self.execute('install')
        self.assertFalse(self.live.parent.exists())

    def test_other_version_preserved(self):
        self.execute('install')
        changed = self.live / 'Pulse.xml'
        changed.write_bytes(b'other')
        for action in ['install', 'remove']:
            with self.assertRaises(ValueError):
                self.execute(action)
            self.assertEqual(changed.read_bytes(), b'other')

    def test_readback(self):
        for where in ['.pulse-stage-', '/Plugins/Pulse']:
            self.corrupt = where
            with self.assertRaises(ValueError):
                self.execute('install')
            self.assertFalse(self.live.exists())

    def test_wrong_framework(self):
        with self.assertRaises(ValueError):
            api['deploy'](self.remote, 'install', self.files)
        self.assertFalse(self.live.parent.exists())

    def test_modified_package(self):
        folder = self.root / 'release'
        shutil.copytree(api['PACKAGE'], folder)
        (folder / 'libPulse.so').write_bytes(b'other')
        with self.assertRaises(ValueError):
            api['package'](folder)

    def test_restart_requires_confirmation(self):
        from unittest.mock import Mock, patch
        remote = Mock()
        with patch('builtins.input', side_effect=['', 'RESTART']):
            api['restart'](remote)
            remote.assert_not_called()
            api['restart'](remote)
        remote.assert_called_once()
        self.assertTrue(remote.call_args.args[0].endswith('OnOffDSICommander appreset'))

    def test_restart_never_retries_disconnect(self):
        from unittest.mock import Mock, patch
        remote = Mock(side_effect=subprocess.CalledProcessError(255, 'ssh'))
        with patch('builtins.input', return_value='RESTART'), self.assertRaises(SystemExit):
            api['restart'](remote)
        remote.assert_called_once()

    def test_restart_cli(self):
        from unittest.mock import patch
        for action, flag, result, expected in [
            ('check', True, None, False), ('install', False, True, False),
            ('install', True, ValueError('readback'), False),
            ('install', True, True, True), ('install', True, None, True),
            ('remove', True, None, False), ('remove', True, True, True),
        ]:
            from unittest.mock import Mock
            restart = Mock()
            args = ['pulse', action, '192.0.2.1'] + (['--restart'] if flag else [])
            with patch.object(sys, 'argv', args), patch.dict(
                api['main'].__globals__, connection=Mock(), restart=restart,
                deploy=Mock(side_effect=[result])
            ):
                if action == 'check' or isinstance(result, ValueError):
                    with self.assertRaises(SystemExit):
                        api['main']()
                else:
                    api['main']()
                self.assertEqual(restart.call_count, int(expected))

    def test_read_only_runtime_status(self):
        from unittest.mock import Mock, patch
        from io import StringIO
        for modules, expected in [(b'libhmiremoting.so!', 'нет libPulse.so'),
                                  (b'libPulse.so', 'загрузил libPulse.so'),
                                  (b'', 'Не удалось определить')]:
            remote = Mock(side_effect=[modules,
                b'syset:> NAME: HMI\r\n FUNC: REMOTE_HMI\nVALUE: NICHT_AKTIV\n'
                b'syset:> NAME: HMI\n FUNC: A4A\nVALUE: AKTIV\n'
                b'NAME: OTHER\n FUNC: A4A_REMOTE_APPS\nVALUE: AKTIV\n'])
            with patch('sys.stdout', new_callable=StringIO) as output:
                api['runtime_status'](remote)
            report = output.getvalue()
            self.assertIn(expected, report)
            self.assertIn('REMOTE_HMI = NICHT_AKTIV', report)
            self.assertIn('A4A = AKTIV', report)
            self.assertIn('A4A_REMOTE_APPS = неизвестно', report)
            command = remote.call_args.args[0]
            self.assertEqual(command.count('getc '), 3)
            for forbidden in ('setc ', 'store', 'appreset'):
                self.assertNotIn(forbidden, command)
