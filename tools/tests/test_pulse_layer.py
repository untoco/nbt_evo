"""Simulate LayerManager and the lifetime of a QNX app without any SSH."""
from pathlib import Path
import subprocess
import tempfile
import unittest

GUARD = Path(__file__).resolve().parents[1] / 'pulse-layer.sh'
FAKE = """#!/bin/sh
echo "$*" >> calls
case "$*" in
    'get layer 2147483648')
        echo "- surface render order: $(cat order) "
        echo "- on screen: 0" ;;
    'get surface 256') echo '- visibility:         1' ;;
    'get surface 1300')
        echo "- created by pid:       $(cat owner)"
        echo "- native surface:     2114280"
        echo "- on layer:     " ;;
    'set layer 2147483648 render order 0x514,0x100')
        echo '1300(0x514), 256(0x100),' > order
        if test -f fail; then exit 1; fi ;;
    'set layer 2147483648 render order 0x100') echo '256(0x100),' > order ;;
    'set surface 1300 '*) ;;
    *) exit 2 ;;
esac
"""


class Layer(unittest.TestCase):
    def simulate(self, owner='123', order='256(0x100),', signal=': > ended', fail=False, native='2114280',
                 detached='', window=None):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'control').write_text(FAKE.replace('2114280',native))
            (root/'control').chmod(0o700)
            (root/'owner').write_text(owner)
            (root/'order').write_text(order)
            (root/'window').touch()
            if fail:
                (root/'fail').touch()
            guard = root/'guard'
            guard.write_text(GUARD.read_text().replace('/dev/screen/', './screen/').replace('/proc/', './proc/'))
            if window:
                folder = root/'screen/123/win-1'
                folder.mkdir(parents=True)
                (folder/'win-1').write_text(window)
            command = f'. "$1"; detached={detached}; ctl=./control; sleep() {{ {signal}; }}; pulse_guard 123'
            result = subprocess.run(['sh','-c',command,'test',str(guard)], cwd=root,
                                    text=True,capture_output=True,timeout=4,check=True)
            self.assertEqual(result.stderr,'')
            self.calls = (root/'calls').read_text()
            self.order = (root/'order').read_text().strip()
            self.assertNotIn('set surface 256', self.calls)
            return result.stdout

    def test_app_exit_or_stop(self):
        for signal in (': > ended', ': > stop', 'rm -f window; : > ended'):
            out = self.simulate(signal=signal)
            self.assertIn('layer Pulse + iDrive',out)
            self.assertIn('layer restored',out)
            self.assertEqual(self.order,'256(0x100),')

    def test_missing_native_window(self):
        self.simulate(native='4294967295')
        self.assertNotIn('set ',self.calls)

    def test_retained_creator(self):
        posted = 'id string = 1300\nmetrics.total.posts.count = 181\n'
        out = self.simulate(owner='456', detached='456', window=posted)
        self.assertIn('layer restored',out)
        for owner, window in [('457',posted), ('456',None),
                              ('456',posted.replace('1300','13001')),
                              ('456',posted.replace('181','0'))]:
            self.simulate(owner=owner, detached='456', window=window)
            self.assertNotIn('set ',self.calls)

    def test_partial_apply(self):
        self.assertIn('layer restored',self.simulate(fail=True))
        self.assertEqual(self.order,'256(0x100),')

    def test_other_app_takes_layer(self):
        self.simulate(signal="echo '1282(0x502),' > order; : > ended")
        self.assertEqual(self.order,'1282(0x502),')
        self.assertNotIn('render order 0x100',self.calls)

    def test_wrong_owner_or_order(self):
        for owner,order in [('1234','256(0x100),'),('123','256(0x100), 257(0x101),'),
                            ('123',''),('123','1282(0x502),')]:
            self.simulate(owner,order)
            self.assertNotIn('set ',self.calls)
