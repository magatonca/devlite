#!/usr/bin/python3 -I
"""GitHub release client and narrowly scoped privileged installer."""
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request

if __package__:
    from .apps import APPS, CONTROL, Status
else:
    # The Polkit helper runs with python -I, without the script directory.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from apps import APPS, CONTROL, Status

RELEASE = f'https://github.com/{CONTROL.repository}/releases/download'
KEYRING = Path('/usr/share/keyrings/devlite-update.gpg')
ADMIN_KEYRING = Path('/etc/devlite-update.gpg')
STATE = Path('/var/lib/devlite-update')
HELPER = '/usr/lib/devlite-update/updater.py'
MAX_PACKAGE = 32 * 1024**2
ENV = {'PATH': '/usr/sbin:/usr/bin:/sbin:/bin', 'LC_ALL': 'C.UTF-8', 'DEBIAN_FRONTEND': 'noninteractive'}


def version(tag):
    if not isinstance(tag, str) or not re.fullmatch(r'v(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}', tag):
        raise ValueError('Versão inválida.')
    return tag[1:]


def package_name(tag, app=CONTROL):
    return f'{app.package}_{version(tag)}_{app.architecture}.deb'


class ReleaseRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urlsplit(newurl)
        if (target.scheme != 'https' or target.netloc not in {
                'github.com', 'api.github.com', 'release-assets.githubusercontent.com',
                'objects.githubusercontent.com'}):
            raise ValueError('Redirecionamento fora dos servidores de Releases.')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, limit, progress=None):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), ReleaseRedirect())
    request = urllib.request.Request(url, headers={'User-Agent': 'DevLite-Update'})
    with opener.open(request, timeout=12) as response:
        size = response.headers.get('Content-Length', '')
        expected = int(size) if size.isdecimal() and len(size) <= 10 else 0
        if expected > limit:
            raise ValueError('Arquivo excede o tamanho permitido.')
        data = bytearray()
        while chunk := response.read(min(256 * 1024, limit + 1 - len(data))):
            data.extend(chunk)
            if len(data) > limit:
                raise ValueError('Arquivo excede o tamanho permitido.')
            if progress and expected:
                progress(min(len(data) / expected, 1))
    return data


def package_state(app=CONTROL):
    result = subprocess.run(['/usr/bin/dpkg-query', '-W', '-f=${db:Status-Status} ${Version}',
                             app.package], env=ENV, capture_output=True, text=True, timeout=10)
    if result.returncode == 1 and 'no packages found matching' in result.stderr:
        return '', ''
    result.check_returncode()
    status, _, current = result.stdout.partition(' ')
    return status, current.strip()


def installed():
    status, current = package_state()
    return current if status not in ('', 'not-installed', 'config-files') else '1.0.0'


def app_version(app):
    arch = subprocess.check_output(['/usr/bin/dpkg', '--print-architecture'],
                                   env=ENV, text=True, timeout=10).strip()
    if arch != app.architecture:
        raise ValueError('Arquitetura incompatível.')
    status, current = package_state(app)
    if status in ('', 'not-installed', 'config-files'):
        return None
    if status != 'installed' or not current:
        raise ValueError('Instalação incompleta. Verifique dpkg --audit.')
    return current


def release(app):
    data = json.loads(fetch(f'https://api.github.com/repos/{app.repository}/releases/latest',
                            256 * 1024))
    if data['draft'] or data['prerelease']:
        raise ValueError('Nenhuma publicação estável.')
    tag = data['tag_name']
    version(tag)
    names = {asset['name'] for asset in data['assets']}
    required = {package_name(tag, app), 'SHA256SUMS', 'SHA256SUMS.sig'}
    return tag, required <= names, data.get('body')


def latest():
    tag, complete, notes = release(CONTROL)
    if not complete:
        raise ValueError('Publicação incompleta.')
    if not newer(version(tag), installed()):
        return None, 'O DevControl já está atualizado.'
    return tag, str(notes or 'Sem notas publicadas.')[:4000]


def consult_app(app):
    current = app_version(app)
    try:
        tag, complete, _ = release(app)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        return Status(current, None, f'Consulta indisponível. {error}')
    target = version(tag)
    if current and not newer(target, current):
        message = 'Versão local superior' if newer(current, target) else 'Atualizado'
        return Status(current, target, message)
    if not complete:
        return Status(current, target, 'Pacote ou assinatura ausente. Instalação bloqueada.')
    if current:
        return Status(current, target, 'Atualização disponível', 'Atualizar')
    return Status(None, target, 'Disponível para instalação', 'Instalar')


def newer(a, b):
    result = subprocess.run(['/usr/bin/dpkg', '--compare-versions', a, 'gt', b],
                            env=ENV, timeout=10)
    if result.returncode not in (0, 1):
        result.check_returncode()
    return result.returncode == 0


def download(tag, folder, progress=None, app=CONTROL):
    name = package_name(tag, app)
    assets = [('SHA256SUMS', 4096), ('SHA256SUMS.sig', 16384), (name, MAX_PACKAGE)]
    base = f'https://github.com/{app.repository}/releases/download/{tag}'
    for index, (asset, size) in enumerate(assets):
        def report(fraction):
            if progress:
                progress((index + fraction) / len(assets), f'Baixando {asset}…')

        report(0)
        (folder / asset).write_bytes(fetch(f'{base}/{asset}', size, report))
        report(1)


def verify(tag, folder, keyring=None, app=CONTROL):
    if keyring is None:
        keyring = ADMIN_KEYRING if os.path.lexists(ADMIN_KEYRING) else KEYRING
    name = package_name(tag, app)
    mode = keyring.lstat()
    if not stat.S_ISREG(mode.st_mode) or mode.st_uid != 0 or mode.st_mode & 0o022:
        raise ValueError('O chaveiro precisa ser um arquivo administrativo protegido.')
    sums = folder / 'SHA256SUMS'
    signature = folder / 'SHA256SUMS.sig'
    package = folder / name
    for path, limit in [(sums, 4096), (signature, 16384), (package, MAX_PACKAGE)]:
        info = path.lstat()
        if os.geteuid() == 0 and (info.st_uid != 0 or info.st_mode & 0o022):
            raise ValueError('Artefato administrativo desprotegido.')
        if not stat.S_ISREG(info.st_mode) or path.stat().st_size > limit:
            raise ValueError('Arquivo de atualização inválido.')
    # An explicit, absolute keyring is the only trust source for gpgv.
    subprocess.run(['/usr/bin/gpgv', '--keyring', str(keyring), str(signature), str(sums)],
                   env=ENV, check=True, capture_output=True, timeout=15)
    match = re.fullmatch(r'([0-9a-f]{64}) [ *]' + re.escape(name) + r'\n', sums.read_text('ascii'))
    if not match:
        raise ValueError('Manifesto SHA-256 incompatível.')
    if digest(package) != match[1]:
        raise ValueError('SHA-256 divergente.')
    for field, expected in [('Package', app.package), ('Version', version(tag)), ('Architecture', app.architecture)]:
        actual = subprocess.check_output(['/usr/bin/dpkg-deb', '-f', str(package), field],
                                         env=ENV, text=True, timeout=10).strip()
        if actual != expected:
            raise ValueError(f'Metadado DEB incorreto: {field}.')
    return package


def history():
    try:
        with (STATE / 'history.jsonl').open() as stream:
            from collections import deque
            records = deque(stream, maxlen=20)
    except FileNotFoundError:
        return 'Nenhuma atualização registrada pelo DevControl.'
    return '\n'.join(f"{item['date']} · {item.get('package', 'DevControl')} · {item['action']} {item['tag']} · {item['result']}"
                      for item in map(json.loads, reversed(records)))


def install_verified(package, target, previous, previous_version, *, downgrade=False, progress=None, app=CONTROL):
    try:
        plan = subprocess.check_output(
            ['/usr/bin/apt-get', '-s', '--no-remove', '--allow-downgrades', 'install', str(package)],
            env=ENV, text=True, timeout=30, stderr=subprocess.STDOUT)
    except subprocess.CalledProcessError as error:
        raise ValueError(f'Verifique dependências e conflitos. {error.output[-800:]}') from error
    for line in plan.splitlines():
        fields = line.split()
        if fields and fields[0] in ('Inst', 'Conf', 'Remv', 'Purg'):
            if len(fields) < 2 or fields[0] not in ('Inst', 'Conf') or fields[1] not in (app.package, app.package + ':' + app.architecture):
                raise ValueError('Dependências do DEB exigem mudanças em outros pacotes. Atualização interrompida.')
    if app != CONTROL and app_version(app) != previous_version:
        raise ValueError('O estado do aplicativo mudou. Consulte novamente.')
    command = ['/usr/bin/dpkg', '--force-confold']
    try:
        if progress:
            progress('dpkg')
        options = [] if downgrade else ['--refuse-downgrade']
        subprocess.run([*command, *options, '--install', str(package)], env=ENV, check=True)
        if package_state(app) != ('installed', target):
            raise ValueError('O dpkg não confirmou a configuração da versão solicitada.')
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        if package_state(app) == ('installed', previous_version):
            raise
        if previous_version is None:
            status, actual = package_state(app)
            if status in ('half-installed', 'unpacked', 'half-configured') and actual == target:
                subprocess.run([*command, '--remove', app.package], env=ENV, check=True)
            if app_version(app) is None:
                raise ValueError('Instalação falhou. Aplicativo não instalado.') from error
        if previous is None:
            raise ValueError('A recuperação falhou. Verifique dpkg --audit.') from error
        try:
            subprocess.run([*command, '--install', str(previous)], env=ENV, check=True)
            if package_state(app) != ('installed', previous_version):
                raise ValueError('O dpkg não confirmou a versão restaurada.')
        except (OSError, ValueError, subprocess.SubprocessError) as recovery:
            raise ValueError(f'Falha de instalação e de recuperação. Verifique dpkg --audit. {recovery}') from error
        raise ValueError(f'A instalação falhou. A versão {previous_version} foi restaurada.') from error


def secure_directory(path, mode=0o700):
    path.mkdir(mode=mode, exist_ok=True)
    meta = path.lstat()
    if not stat.S_ISDIR(meta.st_mode) or meta.st_uid != 0 or meta.st_mode & 0o022:
        raise ValueError('Diretório de atualizações inseguro.')
    return path


def cached(cache, app, tag, expected=None, *, fetch_missing=False):
    destination = cache / tag
    # Only the locked helper writes here. Rename a private, verified tree atomically.
    if fetch_missing and not destination.exists():
        with tempfile.TemporaryDirectory(dir=cache, prefix='fetch-') as temporary:
            source = Path(temporary)
            download(tag, source, app=app)
            package = verify(tag, source, app=app)
            if expected and digest(package) != expected:
                raise ValueError('A publicação mudou desde a verificação na interface.')
            source.rename(destination)
    if not destination.exists():
        raise ValueError('Falta uma cópia verificada para recuperação.')
    secure_directory(destination)
    package = verify(tag, destination, app=app)
    if expected and digest(package) != expected:
        raise ValueError('A publicação mudou desde a verificação na interface.')
    return package


def privileged(action, tag=None, expected=None, progress=None, app=CONTROL):
    if app not in (CONTROL, *APPS) or action not in ('install', 'restore'):
        raise ValueError('Operação não cadastrada.')
    if os.geteuid() != 0:
        raise ValueError('É necessária autorização administrativa.')
    if action == 'install':
        version(tag)
        if not re.fullmatch(r'[0-9a-f]{64}', expected or ''):
            raise ValueError('SHA-256 da atualização não informado.')
    os.umask(0o022)
    secure_directory(STATE, 0o755)
    cache = secure_directory(STATE / 'releases')
    with (cache / 'lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if app == CONTROL:
            current = installed()
        else:
            cache = secure_directory(STATE / 'apps')
            cache = secure_directory(cache / app.package)
            cache = secure_directory(cache / 'releases')
            current = app_version(app)
            if action == 'restore' and not current:
                raise ValueError('Aplicativo não instalado.')
        if action == 'restore':
            candidates = [p.name for p in cache.iterdir() if p.is_dir() and
                          (p / 'installed').is_file() and
                          re.fullmatch(r'v[0-9]+(?:\.[0-9]+){2}', p.name) and newer(current, version(p.name))]
            if not candidates:
                raise ValueError('Nenhuma versão anterior armazenada. Consulte o roteiro de recuperação.')
            tag = max(candidates, key=lambda candidate: tuple(map(int, version(candidate).split('.'))))
        elif current and not newer(version(tag), current):
            raise ValueError('A atualização precisa ser mais recente que a versão instalada.')
        result = 'falhou'
        try:
            if progress:
                progress('prepare')
            package = cached(cache, app, tag, expected, fetch_missing=action == 'install')
            destination = cache / tag
            previous = None
            if current:
                previous_tag = 'v' + current
                version(previous_tag)
                marker = cache / previous_tag / 'installed'
                if marker.is_file():
                    previous = cached(cache, app, previous_tag)
                elif app != CONTROL:
                    # Previously installed outside the updater. Require a signed recovery copy.
                    previous = cached(cache, app, previous_tag, fetch_missing=True)
                    marker.touch()
                elif action == 'install':
                    raise ValueError('Falta uma cópia verificada da versão instalada para recuperação.')
            if progress:
                progress('verified')
            install_verified(package, version(tag), previous, current,
                             downgrade=action == 'restore', progress=progress,
                             app=app)
            (destination / 'installed').touch()
            result = 'concluída'
        finally:
            record = {'package': app.package,
                      'date': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),
                      'action': 'instalação' if action == 'install' else 'recuperação',
                      'tag': tag, 'result': result}
            with (STATE / 'history.jsonl').open('a') as stream:
                stream.write(json.dumps(record, ensure_ascii=False) + '\n')


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main(argv):
    def progress(stage):
        print(f'DEVLITE_PROGRESS {stage}', flush=True)

    if len(argv) == 3 and argv[1] == 'verify-local' and os.geteuid() != 0:
        print(verify(argv[2], Path.cwd()))
    elif len(argv) in (3, 5) and argv[1] == 'app':
        app = next((item for item in APPS if item.package == argv[2]), None)
        if app is None:
            raise ValueError('Aplicativo não cadastrado.')
        if len(argv) == 5:
            privileged('install', argv[3], argv[4], progress, app)
        else:
            privileged('restore', progress=progress, app=app)
    elif len(argv) == 4 and argv[1] == 'install':
        privileged('install', argv[2], argv[3], progress)
    elif argv[1:] == ['restore']:
        privileged('restore', progress=progress)
    else:
        raise ValueError('Operação de atualização inválida.')


if __name__ == '__main__':
    try:
        main(sys.argv)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error))
