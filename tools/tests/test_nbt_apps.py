"""Offline app build boundaries and package integrity, no SDK or HU required."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
import nbt_apps as apps

verify = runpy.run_path(str(TOOLS / 'nbt-apps/verify.py'))['verify']


class Apps(unittest.TestCase):
    def test_inventory_rejects_changes_without_fetch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            receipt = root / 'apps.json'
            receipt.write_text(json.dumps({'sdk.tar': 'before'}))
            with patch.multiple(apps, READY=receipt, DATA=root), patch.object(
                    apps, 'inputs', return_value={'sdk.tar': 'after'}), patch.object(apps, 'run') as run:
                with self.assertRaises(ValueError):
                    apps.check()
                run.assert_not_called()

    def test_test_container_never_receives_signing_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'tools').mkdir()
            cli = root / 'tools/nbt-app'
            shutil.copy2(TOOLS / 'nbt-app', cli)
            fake = root / 'docker'
            fake.write_text('#!/bin/sh\necho "$@" >> "$TRACE"\n')
            fake.chmod(0o755)
            trace = root / 'trace'
            env = dict(os.environ, PATH=tmp + ':' + os.environ['PATH'], TRACE=str(trace))
            subprocess.run([cli, 'test'], check=True, env=env, capture_output=True)
            commands = trace.read_text().splitlines()
            self.assertEqual(len(commands), 2)
            for cmd in commands:
                self.assertIn('--pull never --network none', cmd)
                self.assertNotIn('signing.pem', cmd)
            self.assertIn('make native', commands[-1])
            self.assertNotEqual(subprocess.run([cli, 'package', '1.0.0', '1'],
                                               env=env, capture_output=True).returncode, 0)
            self.assertEqual(trace.read_text().splitlines(), commands)

    @unittest.skipUnless(shutil.which('openssl') and shutil.which('zstd'), 'OpenSSL and zstd required')
    def test_signed_fixture_and_changed_payload(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            key, public, exe, package = [root / n for n in ('key', 'public', 'exe', 'test.nbt')]
            subprocess.run(['openssl', 'genrsa', '-out', key, '3072'], check=True, capture_output=True)
            subprocess.run(['openssl', 'pkey', '-in', key, '-pubout', '-out', public], check=True)
            exe.write_bytes(b'local test only')
            stored = subprocess.check_output(['zstd', '-c'], input=exe.read_bytes())
            manifest = ('app=pulse\nplatform=qnx6.5-armv7le\ncompat=nbt_6.5_armv7\n'
                        'bridge=1.5\nbridge-uses=show,controller\nversion=0.1.0\nsequence=1\n'
                        f'size={exe.stat().st_size}\nsha256={hashlib.sha256(exe.read_bytes()).hexdigest()}\n'
                        f'stored_size={len(stored)}\nstored_sha256={hashlib.sha256(stored).hexdigest()}\n').encode()
            signed = struct.pack('>8sIIQ', b'NBTMGR2\n', len(manifest), 384, len(stored)) + manifest
            sig = subprocess.check_output(['openssl', 'dgst', '-sha256', '-sign', key], input=signed)
            package.write_bytes(signed + sig + stored)
            verify(package, exe, public, '0.1.0', '1')
            package.write_bytes(signed + sig + bytes(len(stored)))
            with self.assertRaises(ValueError):
                verify(package, exe, public, '0.1.0', '1')
