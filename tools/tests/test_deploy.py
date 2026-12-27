import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
api = runpy.run_path(str(TOOLS / 'nbt-deploy'))


class Deployment(unittest.TestCase):
    def test_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / 'source'
            folder = Path(tmp) / '1.0.0'
            src.write_bytes(b'wrong')
            with self.assertRaises(ValueError):
                api['release'](folder, src)
            src.write_bytes(b'\x7fELF\x01\x01' + bytes(10) + b'\x02\0\x28\0' +
                            bytes(32) + b'/usr/lib/ldqnx.so.2\0Pulse self-test OK\0')
            self.assertEqual(api['release'](folder, src), src.read_bytes())
            with self.assertRaises(FileExistsError):
                api['release'](folder, src)
            (folder / 'pulse').write_bytes(src.read_bytes() + b'x')
            with self.assertRaisesRegex(ValueError, 'mismatch'):
                api['release'](folder)

    def test_local_demo_validates_before_ssh_and_skips_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / 'pulse'
            args = ['nbt-deploy', 'demo-local', str(src), '192.0.2.1']
            with patch.object(sys, 'argv', args), patch.dict(api['main'].__globals__, ROOT=None), \
                    patch.object(subprocess, 'check_output') as remote:
                src.write_bytes(b'wrong')
                with self.assertRaises(SystemExit):
                    api['main']()
                remote.assert_not_called()
                data = (b'\x7fELF\x01\x01' + bytes(10) + b'\x02\0\x28\0' +
                        bytes(32) + b'/usr/lib/ldqnx.so.2\0Pulse self-test OK\0')
                src.write_bytes(data)
                remote.side_effect = [b'', data, b'Pulse self-test OK\n', b'', b'']
                with patch.dict(api['main'].__globals__, ssh_command=lambda ip: ['ssh']):
                    api['main']()
                self.assertIn('--demo', remote.call_args_list[3].args[0][-1])

    def test_demo_requires_readback_and_self_test(self):
        for replies, error in [([b'', b'bad', b''], True),
                               ([b'', b'elf', b'bad', b''], True),
                               ([b'', b'elf', b'Pulse self-test OK\n', b'', b''], False)]:
            with patch.dict(api['deploy'].__globals__, ssh_command=lambda ip: ['ssh']), \
                    patch.object(subprocess, 'check_output', side_effect=replies) as ssh:
                if error:
                    with self.assertRaises(ValueError):
                        api['deploy']('192.0.2.1', b'elf', 'demo')
                else:
                    api['deploy']('192.0.2.1', b'elf', 'demo')
                commands = [call.args[0][-1] for call in ssh.call_args_list]
                self.assertIn('rmdir', commands[-1])
                self.assertEqual(any('--demo' in cmd for cmd in commands), not error)
                self.assertTrue(all(cmd.startswith('on -f hu-omap ') for cmd in commands))
