"""Trusted package definitions shipped with the updater."""
from dataclasses import dataclass


@dataclass(frozen=True)
class App:
    name: str
    package: str
    repository: str
    architecture: str = 'amd64'


CONTROL = App('DevControl', 'devlite-update', 'magatonca/devlite')
APPS = (
    App('DevLite Downloader', 'devlite-downloader', 'magatonca/devlite-downloader'),
)


@dataclass(frozen=True)
class Status:
    installed: str | None
    available: str | None
    message: str
    action: str | None = None
