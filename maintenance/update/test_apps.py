"""Application scenarios. No system package database is modified."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from maintenance.update import updater as u

APP = u.APPS[0]


class Applications(unittest.TestCase):
    def query(self, current=None, stable=True, signed=True, app=APP):
        names = [u.package_name('v1.0.0', app), 'SHA256SUMS']
        if signed:
            names.append('SHA256SUMS.sig')
        data = dict(tag_name='v1.0.0', prerelease=not stable, draft=False,
                    assets=[dict(name=name) for name in names])
        with (patch.object(u, 'package_state', return_value=('installed', current) if current else ('', '')),
              patch.object(u, 'fetch', return_value=json.dumps(data))):
            return u.consult_app(app)

    def test_player_states(self):
        player = u.APPS[1]
        self.assertEqual(self.query(app=player).action, 'Instalar')
        self.assertEqual(self.query('1.0.0', app=player).message, 'Atualizado')
        self.assertEqual(self.query('0.9.9', app=player).action, 'Atualizar')
        self.assertIsNone(self.query(signed=False, app=player).action)

    def test_01_absent(self):
        self.assertEqual(self.query().action, 'Instalar')

    def test_02_equal(self):
        self.assertIsNone(self.query('1.0.0').action)
        self.assertEqual(self.query('1.0.0').message, 'Atualizado')

    def test_03_newer(self):
        self.assertEqual(self.query('0.9.10').action, 'Atualizar')

    def test_04_local_newer(self):
        self.assertEqual(self.query('1:0.9.9').message, 'Versão local superior')

    def test_05_offline(self):
        with patch.object(u, 'app_version', return_value='1.0.0'), patch.object(u, 'fetch', side_effect=OSError):
            status = u.consult_app(APP)
            self.assertIsNone(status.action)
            self.assertEqual(status.installed, '1.0.0')

    def test_06_prerelease(self):
        self.assertIsNone(self.query(stable=False).available)

    def test_09_unsigned(self):
        self.assertIn('bloqueada', self.query(signed=False).message)

    def test_10_wrong_host(self):
        with patch.object(subprocess, 'check_output', return_value='arm64'):
            with self.assertRaisesRegex(ValueError, 'Arquitetura'):
                u.app_version(APP)

    def test_13_dependencies(self):
        with patch.object(subprocess, 'check_output', return_value='Inst extra'), patch.object(subprocess, 'run') as run:
            with self.assertRaisesRegex(ValueError, 'Dependências'):
                u.install_verified('fixture.deb', '1.0.0', None, None, app=APP)
            run.assert_not_called()

    def test_15_failure(self):
        failure = subprocess.CalledProcessError(1, 'dpkg')
        with (patch.object(subprocess, 'check_output', return_value=''),
              patch.object(subprocess, 'run', side_effect=[failure, None]) as run,
              patch.object(u, 'app_version', return_value='1.0.0'),
              patch.object(u, 'package_state', side_effect=[('unpacked', '2.0.0'), ('installed', '1.0.0')])):
            with self.assertRaisesRegex(ValueError, 'restaurada'):
                u.install_verified('new', '2.0.0', 'old', '1.0.0', app=APP)
            self.assertEqual(run.call_args.args[0][-1], 'old')

    def test_16_partial(self):
        failure = subprocess.CalledProcessError(1, 'dpkg')
        with (patch.object(subprocess, 'check_output', return_value='amd64'),
              patch.object(subprocess, 'run', side_effect=[failure, None]) as run,
              patch.object(u, 'package_state', side_effect=[('', '')] + [('unpacked', '1.0.0')]*2 + [('', '')])):
            with self.assertRaisesRegex(ValueError, 'não instalado'):
                u.install_verified('new', '1.0.0', None, None, app=APP)
            self.assertEqual(run.call_args.args[0][-2:], ['--remove', APP.package])

    def test_18_legacy(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(u, 'STATE', Path(folder)):
            record = dict(date='2026', action='instalação', tag='v1.0.0', result='ok')
            (u.STATE / 'history.jsonl').write_text(json.dumps(record)+'\n')
            self.assertIn('DevControl', u.history())

    def test_20_unknown(self):
        with patch.object(u, 'privileged') as admin:
            with self.assertRaises(ValueError):
                u.main(['helper', 'app', '../../evil', 'v1.0.0', 'a'*64])
            admin.assert_not_called()


class SignedPackages(unittest.TestCase):
    def setUp(self):
        import os
        temp = tempfile.TemporaryDirectory(dir='/tmp', prefix='du-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / 'var/lib/dpkg'
        self.db.mkdir(parents=True)
        # Mirror dependency records only. Do not copy any host maintainer scripts.
        records = Path('/var/lib/dpkg/status').read_text().split('\n\n')
        (self.db / 'status').write_text('\n\n'.join(
            record for record in records if not record.startswith(f'Package: {APP.package}\n')))
        home = self.root / 'gpg'
        home.mkdir(mode=0o700)
        self.gpg = ['gpg', '--homedir', str(home), '--batch']
        self.addCleanup(subprocess.run, ['gpgconf', '--homedir', str(home), '--kill', 'gpg-agent'])
        subprocess.run([*self.gpg, '--pinentry-mode', 'loopback', '--passphrase', '',
                        '--quick-generate-key', 'Fixture <app@invalid>', 'ed25519', 'sign', '1d'],
                       check=True, capture_output=True)
        key = self.root / 'key.gpg'
        key.write_bytes(subprocess.check_output([*self.gpg, '--export']))
        key.chmod(0o644)
        self.deb = os.getenv('DEVLITE_TEST_DOWNLOADER')
        self.original = subprocess.run
        self.original_umask = os.umask(0o022)
        self.addCleanup(os.umask, self.original_umask)
        self.fail_unpack = False
        self.enterContext(patch.object(u, 'STATE', self.root / 'state'))
        self.enterContext(patch.object(u, 'KEYRING', key))
        self.enterContext(patch.object(u, 'ADMIN_KEYRING', self.root / 'missing'))
        self.enterContext(patch.object(u.os, 'geteuid', return_value=0))
        real_lstat = Path.lstat

        def owned(path):
            info = real_lstat(path)
            if path.is_relative_to(self.root):
                fields = list(info)
                fields[4] = 0
                return os.stat_result(fields)
            return info

        self.enterContext(patch.object(Path, 'lstat', owned))
        self.enterContext(patch.object(subprocess, 'run', self.isolate))
        self.enterContext(patch.object(u, 'fetch', self.fetch))

    def isolate(self, args, **kwargs):
        if args[0] == '/usr/bin/dpkg' and ('--install' in args or '--remove' in args):
            args = [args[0], f'--root={self.root}', f'--log={self.root}/dpkg.log',
                    '--force-not-root', *args[1:]]
            kwargs['stderr'] = subprocess.PIPE
            if self.fail_unpack and '--install' in args:
                self.fail_unpack = False
                args[args.index('--install')] = '--unpack'
                self.original(args, **kwargs)
                raise subprocess.CalledProcessError(1, 'simulated interruption after unpack')
        elif args[0] == '/usr/bin/dpkg-query':
            args = [args[0], f'--admindir={self.db}', *args[1:]]
        elif args[0] == '/usr/bin/apt-get':
            self.assertIn('-s', args)
            args = [args[0], '-o', f'Dir::State::status={self.db}/status', *args[1:]]
        return self.original(args, **kwargs)

    def fetch(self, url, limit, progress):
        tag, name = url.split('/')[-2:]
        return (self.root / tag / name).read_bytes()

    def fixture(self, tag, package=APP.package, arch='amd64', version=None):
        folder = self.root / tag
        folder.mkdir()
        target = folder / u.package_name(tag, APP)
        if tag == 'v1.0.0' and self.deb:
            target.write_bytes(Path(self.deb).read_bytes())
            self.assertEqual(u.digest(target), '700874af98009ed8d97e93d819900dd73b421ccb2aab597d742a34ed7bcca201')
        else:
            stage = folder / 'stage'
            (stage / 'DEBIAN').mkdir(parents=True)
            (stage / 'DEBIAN/control').write_text(
                f'Package: {package}\nArchitecture: {arch}\nVersion: {version or tag[1:]}\n'
                'Maintainer: Test <app@invalid>\nDescription: Fixture\n')
            (stage / 'usr/bin').mkdir(parents=True)
            (stage / 'usr/bin/devlite-downloader').write_text(tag)
            subprocess.run(['dpkg-deb', '--root-owner-group', '-b', str(stage), str(target)], check=True)
        manifest = folder / 'SHA256SUMS'
        manifest.write_text(f'{u.digest(target)}  {target.name}\n')
        subprocess.run([*self.gpg, '--detach-sign', str(manifest)], check=True)
        return target

    def test_07_08_10_11_12_signed_artifacts(self):
        path = self.fixture('v2.0.0')
        path.write_bytes(b'invalid')
        with self.assertRaisesRegex(ValueError, 'SHA-256 divergente'):
            u.verify('v2.0.0', path.parent, app=APP)
        (path.parent / 'SHA256SUMS.sig').write_bytes(b'invalid')
        with self.assertRaises(subprocess.CalledProcessError):
            u.verify('v2.0.0', path.parent, app=APP)
        for i, (field, value) in enumerate([('arch', 'arm64'), ('package', 'another'), ('version', '9')]):
            tag = f'v3.0.{i}'
            path = self.fixture(tag, **{field: value})
            with self.assertRaisesRegex(ValueError, 'Metadado DEB'):
                u.verify(tag, path.parent, app=APP)

    def test_17_18_19_22_roundtrip(self):
        paths = [self.root / 'home/test' / suffix for suffix in (
            '.config/devlite-downloader/config.json', '.local/share/devlite-downloader/history.sqlite3',
            'Downloads/pessoal')]
        for path in paths:
            path.parent.mkdir(parents=True)
            path.write_bytes(b'user-data')
        first = self.fixture('v1.0.0')
        second = self.fixture('v1.1.0')
        self.fail_unpack = True
        with self.assertRaisesRegex(ValueError, 'não instalado'):
            u.privileged('install', 'v1.0.0', u.digest(first), app=APP)
        self.assertIsNone(u.app_version(APP))
        u.privileged('install', 'v1.0.0', u.digest(first), app=APP)
        self.assertEqual(u.app_version(APP), '1.0.0')
        with self.assertRaisesRegex(ValueError, 'mais recente'):
            u.privileged('install', 'v1.0.0', u.digest(first), app=APP)
        cache = u.STATE / 'apps' / APP.package / 'releases'
        self.assertFalse((u.STATE / 'releases/v1.0.0').exists())
        (cache / 'v1.0.0').rename(self.root / 'uncached')
        self.fail_unpack = True
        with self.assertRaisesRegex(ValueError, 'restaurada'):
            u.privileged('install', 'v1.1.0', u.digest(second), app=APP)
        self.assertEqual(u.app_version(APP), '1.0.0')
        u.privileged('install', 'v1.1.0', u.digest(second), app=APP)
        self.assertEqual(u.app_version(APP), '1.1.0')
        u.privileged('restore', app=APP)
        self.assertEqual(u.app_version(APP), '1.0.0')
        self.assertIn('recuperação v1.0.0', u.history())
        self.assertEqual(u.history().count('falhou'), 2)
        with (u.STATE / 'releases/lock').open('a') as lock:
            u.fcntl.flock(lock, u.fcntl.LOCK_EX)
            with self.assertRaises(BlockingIOError):
                u.privileged('restore', app=APP)
        with self.assertRaisesRegex(ValueError, 'publicação mudou'):
            u.privileged('install', 'v1.1.0', '0'*64, app=APP)
        cached = cache / 'v1.1.0' / second.name
        cached.chmod(0o666)
        with self.assertRaisesRegex(ValueError, 'desprotegido'):
            u.privileged('install', 'v1.1.0', u.digest(second), app=APP)
        for path in paths:
            self.assertEqual(path.read_bytes(), b'user-data')
