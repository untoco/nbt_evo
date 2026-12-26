"""Exercise both SDK launch modes under Xvfb, including the readiness pipe."""
import os
from pathlib import Path
import select
import subprocess
import tempfile

from PIL import Image


def launch(mode):
    with tempfile.TemporaryDirectory() as data, tempfile.TemporaryFile() as lease:
        reader, writer = os.pipe()
        with os.fdopen(reader, 'rb', buffering=0) as stream:
            env = dict(os.environ, NBT_LAUNCH=mode, NBT_DATA_DIR=data, NBT_BRIDGE_CAPS='show',
                       LIBGL_ALWAYS_SOFTWARE='1')
            proc = subprocess.Popen(['/out/pulse-host', '--ready-fd', str(writer),
                                     '--lease-fd', str(lease.fileno())],
                                    env=env, pass_fds=(writer, lease.fileno()))
            os.close(writer)
            try:
                for _ in range(3):
                    if not select.select([stream], [], [], 12)[0] or stream.read(1) != b'R':
                        raise RuntimeError(mode + ': no ready/heartbeat')
                proc.terminate()
                if proc.wait(timeout=5):
                    raise RuntimeError(mode + ': unclean shutdown')
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()


launch('check')
launch('user')
frame = Image.frombytes('RGBA', (1280, 480), Path('/tmp/pulse.rgba').read_bytes())
frame = frame.transpose(Image.Transpose.FLIP_TOP_BOTTOM if hasattr(Image, 'Transpose') else Image.FLIP_TOP_BOTTOM)
if len(set(frame.convert('RGB').getdata())) < 4:
    raise RuntimeError('No dashboard in framebuffer')
frame.save('/out/pulse.png')
print('Pulse host OK: ready, heartbeat, exit and 1280x480 frame')
