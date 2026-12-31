"""Trusted package definitions shipped with the updater."""
from dataclasses import dataclass


@dataclass(frozen=True)
class App:
    name: str
    package: str
    repository: str
    architecture: str = 'amd64'
    category: str = ''
    description: str = ''
    icon: str = ''


CONTROL = App('DevControl', 'devlite-update', 'magatonca/devlite')
APPS = (
    App('DevLite Downloader', 'devlite-downloader', 'magatonca/devlite-downloader',
        category='Downloads', description='Gerencie downloads e acompanhe a fila de arquivos.',
        icon='folder-download'),
    App('DevLite Player', 'devlite-player', 'magatonca/devlite-player',
        category='Multimídia', description='Reprodutor multimídia leve para Linux e DevLite OS.',
        icon='multimedia-player'),
)


@dataclass(frozen=True)
class Status:
    installed: str | None
    available: str | None
    message: str
    action: str | None = None
