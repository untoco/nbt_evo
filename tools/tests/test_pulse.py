"""Run Pulse's remote shell commands in a disposable tree."""
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock
from test_pulse_layer import FAKE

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
        if script.endswith(' --self-test') and getattr(self,'fake_qnx',False):
            return b'Pulse self-test OK'
        if script == api['TARGET']:
            return self.version
        if script.endswith('LayerManagerControl get surfaces'):
            return b'1 Surface(s):\n- Surface 256 (0x100)\n'
        if script.endswith('LayerManagerControl get screen 0'):
            return b'resolution: x=1280, y=480'
        self.assertIn('/', script)
        cmd = script.replace('/var/opt',str(self.app.parent)).replace('/ramdisk/mm',str(self.ram.parent))
        cmd = cmd.replace('/opt/sys/bin/LayerManagerControl',str(self.root/'control'))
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

    def old_app(self):
        self.app.mkdir(mode=0o700)
        old = (TOOLS.parent / 'releases/pulse/0.4.6/pulse').read_bytes()
        (self.app/'pulse').write_bytes(old)
        (self.app/'pulse').chmod(0o700)
        return old

    def test_upgrade(self):
        old = self.old_app()
        api['deploy'](self.remote, 'deploy', BINARY, self.logs, show=True)
        self.assertEqual(next(self.app.parent.glob('.pulse-backup-*/pulse')).read_bytes(),old)
        self.assertEqual((self.app/'pulse').read_bytes(),BINARY)
        self.assertIn(b'--show',(self.ram/'events').read_bytes())
        self.deploy('stop')

    def test_read_opt_in(self):
        self.old_app()
        api['deploy'](self.remote,'deploy',BINARY,self.logs,read=True)
        self.assertIn(b'Listening --read',(self.ram/'events').read_bytes())
        self.deploy('stop')

    def test_drive_options(self):
        opts = api['drive_options']
        codes = 'CC2:01,02,03,04,05,06,07,08'
        self.assertEqual(opts(None,'AB',codes),'--fes=ab --map='+codes.lower())
        for bad in [codes+';', codes[:-1]+'1', codes[:-1], codes.replace('CC2','221'), '']:
            with self.assertRaises(ValueError):
                opts(None,None,bad)
        with self.assertRaises(ValueError):
            opts('01','02',None)
        with self.assertRaises(ValueError):
            opts(None,'FF;exit',None)

    def test_background_default(self):
        self.old_app()
        self.deploy('deploy')
        self.assertIn(b'Listening --listen',(self.ram/'events').read_bytes())
        self.deploy('stop')
        self.deploy('start')
        self.assertIn(b'Listening --listen',(self.ram/'events').read_bytes())
        self.deploy('stop')

    def test_keys_opt_in(self):
        self.old_app()
        api['deploy'](self.remote,'deploy',BINARY,self.logs,keys=True)
        self.assertIn(b'Listening --keys',(self.ram/'events').read_bytes())
        self.deploy('stop')

    def test_graphics_guards(self):
        for mode in api['PROBES']:
            for flags in ({}, dict(parked=True, read=True), dict(parked=True, observe=True)):
                with self.assertRaises(ValueError):
                    api['deploy'](self.remote, mode, BINARY, self.logs, **flags)
            self.assertIn(('--'+mode).encode(), api['package']())
        self.assertFalse(self.app.exists())

    def test_graphics_menu(self):
        self.old_app()
        api['deploy'](self.remote, 'deploy', BINARY, self.logs, functions=True)
        with patch('builtins.input', side_effect=['5','1','OK','4','']):
            api['graphics_menu'](self.remote, BINARY, self.logs)
        self.assertIn('Listening --line05', (self.ram/'events').read_text())
        self.assertFalse((self.ram/'layer.sh').exists())
        api['deploy'](self.remote,'clear05',BINARY,self.logs,parked=True)
        self.assertIn('Listening --clear05', (self.ram/'events').read_text())

    def test_observe(self):
        self.old_app()
        old = (TOOLS.parent / 'releases/pulse/0.4.9/pulse').read_bytes()
        (self.app/'pulse').write_bytes(old)
        api['deploy'](self.remote, 'deploy', BINARY, self.logs, observe=True)
        self.assertIn('Listening --observe', (self.ram/'events').read_text())
        self.assertFalse((self.ram/'layer.sh').exists())
        self.assertEqual(next(self.app.parent.glob('.pulse-backup-*/pulse')).read_bytes(),old)
        self.deploy('observe')
        self.assertIn('Listening --observe', (self.ram/'events').read_text())
        for flag in ('functions', 'sizes', 'keys', 'show', 'parked'):
            with self.assertRaises(ValueError):
                api['deploy'](self.remote, 'deploy', BINARY, self.logs, observe=True, **{flag: True})

    def test_observe_summary(self):
        line = 'cluster event ms=40 fn=204 op=6 handle=0102 visible=0\ncluster swap 06->05 requests=0 results=1'
        raw = f'cluster observe ms=20000 terminal=1 matched=1\n{line}\nexit=0\n'.encode()
        with patch('builtins.print') as output:
            api['collect'](Mock(return_value=raw), self.logs)
        self.assertIn(line, output.call_args_list[0].args[0])

    def test_function_ranges(self):
        raw = b'cluster functions op=c bytes=5\ncluster range=c03-c0a\ncluster functions ranges=2\nexit=0\n'
        with patch('builtins.print') as output:
            api['collect'](Mock(return_value=raw), self.logs)
        self.assertIn('cluster range=c03-c0a', output.call_args_list[0].args[0])

    def test_error_summary(self):
        line = 'cluster error fn=c04 op=f code=ff count=48'
        rx = 'rx total=48 parsed=48 E5=0 Vehicle=0 selected=0'
        raw = (line + '\ncluster sizes=0 errors=48 malformed=0 conflict=0\n' + rx + '\nexit=14\n').encode()
        with patch('builtins.print') as output:
            api['collect'](Mock(return_value=raw), self.logs)
        self.assertIn(line, output.call_args_list[0].args[0])
        self.assertIn(rx, output.call_args_list[0].args[0])

    def test_cli_survey(self):
        main = api['main']
        with patch.dict(main.__globals__, connection=Mock(return_value=self.remote),
                        package=Mock(return_value=BINARY), ROOT=self.root):
            def run(action, *flags):
                with patch.object(sys, 'argv', ['pulse', action, '192.0.2.1', *flags]):
                    main()

            run('stop')
            self.old_app()
            run('deploy', '--functions')
            self.assertIn('Listening --functions', (self.ram/'events').read_text())
            self.assertFalse((self.ram/'layer.sh').exists())
            run('functions')
            with self.assertRaises(SystemExit):
                run('deploy', '--functions', '--sizes')
            run('deploy', '--sizes')
            self.assertIn('Listening --sizes', (self.ram/'events').read_text())
            with self.assertRaises(SystemExit) as error:
                run('grid')
            self.assertEqual(error.exception.code, 1)
            run('grid', '--parked-no-route')
            self.assertIn('Listening --grid', (self.ram/'events').read_text())

    def test_survey(self):
        with self.assertRaises(ValueError):
            self.deploy('grid')
        with self.assertRaises(ValueError):
            api['deploy'](self.remote,'deploy',BINARY,self.logs,sizes=True,show=True)
        api['deploy'](self.remote,'deploy',BINARY,self.logs,sizes=True)
        self.assertIn('Listening --sizes',(self.ram/'events').read_text())
        self.assertFalse((self.ram/'layer.sh').exists())
        self.deploy('sizes')
        api['deploy'](self.remote,'grid',BINARY,self.logs,parked=True)
        self.assertIn('Listening --grid',(self.ram/'events').read_text())

    def test_manual_rollback(self):
        old = self.old_app()
        (self.app/'pulse').write_bytes(BINARY)
        self.fake_qnx = True
        self.deploy('rollback')
        self.assertEqual((self.app/'pulse').read_bytes(),old)
        self.assertFalse(self.ram.exists())

    def test_renderer_crash_restores_layer(self):
        control = self.root/'control'
        control.write_text(FAKE)
        control.chmod(0o700)
        crash = BINARY.split(b'for i in')[0] + b"""
echo $$ > owner
echo '256(0x100),' > order
: > window
for i in 1 2 3 4 5; do
    if grep -q 1300 order; then kill -9 $$; fi
    sleep 1
done
exit 9
"""
        api['deploy'](self.remote,'deploy',crash,self.logs,show=True)
        for _ in range(10):
            if (self.ram/'done').exists():
                break
            import time
            time.sleep(0.5)
        self.assertIn('layer restored',(self.ram/'events').read_text())
        self.assertEqual((self.ram/'order').read_text().strip(),'256(0x100),')
        self.assertNotEqual((self.ram/'done').read_text().strip(),'0')

    def test_rollback_on_final_readback_error(self):
        old = self.old_app()
        def bad_read(script,data=b''):
            result = self.remote(script,data)
            if result == BINARY and 'cd /var/opt/pulse-drive;' in script:
                return b'bad'
            return result
        with self.assertRaises(ValueError):
            api['deploy'](bad_read,'deploy',BINARY,self.logs)
        self.assertEqual((self.app/'pulse').read_bytes(),old)

    def test_detached_surface(self):
        stale = (b'surface 1300 (0x514)\r\n- created by pid: 123\r\n'
                 b'- original size: x=1280, y=480\r\n'
                 b'- native surface: 4294967295\r\n- on layer:    \r\n')

        def probe(script):
            if script.endswith('get surfaces'):
                return b'2 Surface(s):\n- Surface 256 (0x100)\n- Surface 1300 (0x514)\n'
            if script.endswith('get surface 1300'):
                return info
            self.assertIn('test ! -e /proc/123 && test ! -e /dev/screen/123', script)
            return state

        info, state = stale, b'detached\r\n'
        self.assertEqual(api['check_surfaces'](probe, True), '123')
        for info, state in [(stale, b'busy'), (stale, b''),
                            (stale.replace(b'4294967295', b'55'), b'detached'),
                            (stale.replace(b'on layer:', b'on layer: 1'), b'detached'),
                            (stale.replace(b'123', b'1;cmd'), b'detached')]:
            with self.assertRaisesRegex(ValueError, '1300'):
                api['check_surfaces'](probe, True)

    def test_busy_surface(self):
        def busy(script,data=b''):
            if script.endswith('get surfaces'):
                return b'2 Surface(s):\n- Surface 256 (0x100)\n- Surface 1300 (0x514)\n'
            return self.remote(script,data)
        with self.assertRaisesRegex(ValueError,'1300'):
            api['deploy'](busy,'deploy',BINARY,self.logs)
        self.assertFalse(self.ram.exists())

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
