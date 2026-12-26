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
    def test_full_docker_disk_stops_fetch_before_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            receipt = Path(tmp) / 'apps.json'
            receipt.touch()
            with patch.multiple(apps, READY=receipt, DATA=Path(tmp)), patch.object(
                    apps, 'image_info', return_value=True), patch.object(
                    apps.subprocess, 'check_output', return_value='overlay 100 95 0 100% /\n') as probe, patch.object(
                    apps, 'download') as download:
                with self.assertRaisesRegex(ValueError, 'no free space for _apt'):
                    apps.fetch()
                self.assertIn('--pull never --network none', ' '.join(probe.call_args.args[0]))
                download.assert_not_called()
                self.assertTrue(receipt.exists())
                probe.return_value = 'overlay 100 45 50 45% /\n'
                apps.check_docker_space()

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

    def test_apt_copy_incomplete_keeps_previous_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'apt').mkdir()
            previous = root / 'apt/previous'
            previous.touch()
            with patch.object(apps, 'DATA', root), patch.object(
                    apps.subprocess, 'check_output', return_value='cid') as create, patch.object(
                    apps, 'run') as run, patch.object(apps.subprocess, 'run') as cleanup:
                with self.assertRaisesRegex(ValueError, 'incomplete APT'):
                    apps.fetch_apt()
                self.assertNotIn('-v', create.call_args.args[0])
                self.assertEqual(run.call_args.args[0][:3], ['docker', 'cp', 'cid:/cache'])
                self.assertEqual(cleanup.call_args.args[0], ['docker', 'rm', '-f', 'cid'])
                self.assertTrue(previous.exists())

    def test_test_container_never_receives_signing_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'tools').mkdir()
            cli = root / 'tools/nbt-app'
            shutil.copy2(TOOLS / 'nbt-app', cli)
            shutil.copytree(TOOLS.parent / 'apps/pulse', root / 'apps/pulse')
            fake = root / 'docker'
            fake.write_text('#!/bin/sh\necho "$@" >> "$TRACE"\ncat\n')
            fake.chmod(0o755)
            trace = root / 'trace'
            env = dict(os.environ, PATH=tmp + ':' + os.environ['PATH'], TRACE=str(trace))
            subprocess.run([cli, 'test'], check=True, env=env, capture_output=True)
            commands = [line for line in trace.read_text().split('run --rm') if line]
            self.assertEqual(len(commands), 2)
            for cmd in commands:
                self.assertIn('--pull never --network none', cmd)
                self.assertNotIn('signing.pem', cmd)
                self.assertNotIn(' -v ', cmd)
            self.assertIn('make native', commands[-1])
            self.assertNotEqual(subprocess.run([cli, 'package', '1.0.0', '1'],
                                               env=env, capture_output=True).returncode, 0)
            self.assertEqual(trace.read_text().count('run --rm'), 2)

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
