"""Verify the Manager v0.43 NBTMGR2 envelope and the exact native payload."""
import hashlib
from pathlib import Path
import struct
import subprocess
import sys
import tempfile


def verify(package, binary, public, version, sequence):
    data = package.read_bytes()
    magic, length, siglen, size = struct.unpack_from('>8sIIQ', data)
    end = 24 + length
    if (magic != b'NBTMGR2\n' or length > 2048 or siglen != 384 or
            len(data) != end + siglen + size):
        raise ValueError('Bad package header')
    with tempfile.TemporaryDirectory() as folder:
        sig = Path(folder) / 'signature'
        sig.write_bytes(data[end:end + siglen])
        subprocess.run(['openssl', 'dgst', '-sha256', '-verify', public, '-signature', sig],
                       input=data[:end], check=True)
    fields = dict(line.split('=', 1) for line in data[24:end].decode('ascii').splitlines())
    compressed = data[end + siglen:]
    original = binary.read_bytes()
    expected = dict(app='pulse', platform='qnx6.5-armv7le', compat='nbt_6.5_armv7',
                    bridge='1.5', version=version, sequence=sequence, size=str(len(original)),
                    sha256=hashlib.sha256(original).hexdigest(),
                    stored_sha256=hashlib.sha256(compressed).hexdigest(), stored_size=str(size))
    if (set(fields.get('bridge-uses', '').split(',')) != {'show', 'controller'}
            or fields.get('bridge-optional')):
        raise ValueError('Unexpected permissions')
    if not expected.items() <= fields.items():
        raise ValueError('Unexpected manifest or changed payload')
    if subprocess.check_output(['zstd', '-dc'], input=compressed) != original:
        raise ValueError('Wrong executable')


if __name__ == '__main__':
    verify(*(Path(arg) for arg in sys.argv[1:4]), *sys.argv[4:])
