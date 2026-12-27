"""Run Pulse's remote shell commands in a disposable tree."""
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(TOOLS))
api = runpy.run_path(str(TOOLS/'pulse'))
BINARY = b"""#!/bin/sh
if test "$1" = --self-test; then echo 'Pulse self-test OK'; exit 0; fi
test "$GRAPHICS_ROOT" = /lib/graphics/omap5430 || exit 7
echo "Listening $1"
for i in 1 2 3 4 5 6 7 8 9 10; do
  if test -f stop; then break; fi
  sleep 0.1
done
echo 'end rc=0'
"""


class Pulse(unittest.TestCase):
    def setUp(self):
        scope = tempfile.TemporaryDirectory()
        self.addCleanup(scope.cleanup)
        self.root = Path(scope.name)
        self.app = self.root/'var/opt/pulse-drive'
        self.app.parent.mkdir(parents=True)
        self.ram = self.root/'ramdisk/mm/pulse-drive'
        self.ram.parent.mkdir(parents=True)
        self.logs = self.root/'logs'
        self.version = b'NBTevo_X20511I'
        self.corrupt = False

    def remote(self, script, data=b''):
        if 'trap "" HUP' in script:
            self.assertIn('exec </dev/null >events 2>&1; (', script)
        self.assertNotIn('touch stop',script)
        self.assertNotIn('rmdir ',script)
        if script == api['TARGET']:
            return self.version
        if 'LayerManagerControl' in script:
            return b'resolution: x=1280, y=480'
        self.assertIn('/', script)
        cmd = script.replace('/var/opt',str(self.app.parent)).replace('/ramdisk/mm',str(self.ram.parent))
        cmd = cmd.replace('ls -ld .','echo drwx------ 1 root')
        result = subprocess.check_output(['sh','-ec','umask 077; '+cmd],input=data,stderr=subprocess.PIPE)
        if self.corrupt and script.endswith('cat pulse'):
            return b'bad'
        return result

    def deploy(self, action, dsc=None):
        api['deploy'](self.remote,action,BINARY,self.logs,dsc)

    def test_release(self):
        blob = api['package']()
        self.assertIn(b'Pulse self-test OK',blob)
        self.assertNotIn(b'--bench',blob)
        self.assertIn(b'--listen',blob)

    def test_lifecycle(self):
        self.deploy('check')
        self.assertFalse(self.app.exists())
        self.deploy('deploy')
        self.assertEqual((self.app/'pulse').read_bytes(),BINARY)
        self.deploy('log')
        self.deploy('stop')
        self.deploy('deploy','01AB')
        self.assertIn(b'--dsc=01ab',(self.ram/'events').read_bytes())
        self.deploy('stop')
        self.deploy('show')
        self.assertIn(b'--show',(self.ram/'events').read_bytes())
        self.deploy('stop')
        self.deploy('remove')
        self.assertFalse(self.app.exists())
        self.assertEqual(next(self.app.parent.glob('.pulse-backup-*/pulse')).read_bytes(),BINARY)
        self.assertTrue(list(self.logs.glob('*.log')))

    def test_foreign_install(self):
        self.app.mkdir(mode=0o700)
        (self.app/'other').write_text('keep')
        for action in ('remove','deploy','start'):
            with self.assertRaises(ValueError):
                self.deploy(action)
        self.assertTrue((self.app/'other').exists())

    def test_corruption(self):
        self.corrupt=True
        with self.assertRaises(ValueError):
            self.deploy('deploy')
        self.assertFalse(self.app.exists())
        self.assertFalse(self.ram.exists())

    def test_foreign_session_file(self):
        self.ram.mkdir(mode=0o700)
        for name in ('done','events','other'):
            (self.ram/name).touch()
        with self.assertRaises(ValueError):
            self.deploy('deploy')
        self.assertTrue((self.ram/'other').exists())

    def test_existing_session(self):
        self.ram.mkdir(mode=0o700)
        with self.assertRaises(ValueError):
            self.deploy('deploy')
        self.assertFalse(self.app.exists())

    def test_wrong_version(self):
        self.version=b'other'
        with self.assertRaises(ValueError):
            self.deploy('deploy')
        self.assertFalse(self.app.exists())
