import os
import re
import shutil
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from venv import EnvBuilder

from . import __version__


def git(*args):
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True,
                          timeout=90, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"}).stdout


MIRROR = "https://github.com/M4ryJ4ne/A1d_Tuient.git"


def installed_revision():
    marker = Path(sys.prefix) / "a1d-revision"
    if marker.is_file():
        revision = marker.read_text(encoding="ascii", errors="replace").strip()
        if re.fullmatch(r"[a-f0-9]{40}", revision):
            return revision
    return None


def active_launcher(base):
    launcher = base / "bin/a1d"
    return launcher.is_symlink() and launcher.resolve().parent.parent == Path(sys.prefix).resolve()


@dataclass(frozen=True)
class Release:
    version: str
    revision: str
    checkout: Path
    installed: str | None

    @property
    def status(self):
        current = tuple(map(int, __version__.split(".")))
        remote = tuple(map(int, self.version.split(".")))
        if remote < current:
            return "ahead"
        if remote == current:
            if not self.installed:
                return "unknown"
            if self.installed == self.revision:
                return "current"
        return "update"


@contextmanager
def available():
    with TemporaryDirectory() as temporary:
        checkout = Path(temporary) / "source"
        git("clone", "--depth", "1", "--branch", "main", "--single-branch",
            "--", MIRROR, str(checkout))
        revision = git("-C", str(checkout), "rev-parse", "HEAD").strip()
        version_file = git("-C", str(checkout), "show", "HEAD:a1d_tuient/__init__.py")
        match = re.fullmatch(r'__version__ = "(\d+\.\d+\.\d+)"\s*', version_file)
        if not match:
            raise ValueError("Invalid mirror version")
        yield Release(match[1], revision, checkout, installed_revision())


@contextmanager
def installation_lock(base):
    import fcntl

    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (base / "install.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def activate(base, checkout, expected, revision=None):
    launcher = base / "bin/a1d"
    launcher.parent.mkdir(exist_ok=True)
    environment = Path(mkdtemp(prefix="version-", dir=base))
    try:
        EnvBuilder(with_pip=True).create(environment)
        subprocess.run([str(environment / "bin/python"), "-m", "pip", "install", "--no-deps",
                        str(checkout)], cwd=environment, check=True, capture_output=True, timeout=300)
        command = environment / "bin/a1d"
        result = subprocess.check_output([command, "--version"], text=True, cwd=environment, timeout=15)
        if result.strip() != f"a1d {expected}":
            raise ValueError("Unexpected installed version")
        if revision:
            (environment / "a1d-revision").write_text(revision + "\n", encoding="utf-8")
        with TemporaryDirectory(dir=base) as temporary:
            replacement = Path(temporary) / "a1d"
            replacement.symlink_to(command)
            os.replace(replacement, launcher)
    finally:
        if launcher.resolve().parent.parent != environment:
            shutil.rmtree(environment, ignore_errors=True)


def install_release(base, release):
    if release.status not in {"update", "unknown"}:
        raise ValueError("No update available")
    with installation_lock(base):
        if not active_launcher(base):
            raise ValueError("The active installation changed")
        if git("-C", str(release.checkout), "rev-parse", "HEAD").strip() != release.revision:
            raise ValueError("The update checkout changed")
        activate(base, release.checkout, release.version, release.revision)


def install_checkout(base, checkout):
    with installation_lock(base):
        launcher = base / "bin/a1d"
        if launcher.is_symlink():
            reported = subprocess.run([launcher, "--version"], capture_output=True, text=True,
                                      timeout=15)
            match = re.fullmatch(r"a1d (\d+\.\d+\.\d+)\s*", reported.stdout)
            active = tuple(map(int, match[1].split("."))) if match else ()
            if reported.returncode == 0 and active > tuple(map(int, __version__.split("."))):
                return
        revision = None
        try:
            if not git("-C", str(checkout), "status", "--porcelain", "--", "a1d_tuient", "pyproject.toml"):
                revision = git("-C", str(checkout), "rev-parse", "HEAD").strip()
        except (OSError, subprocess.SubprocessError):
            pass
        activate(base, checkout, __version__, revision)


if __name__ == "__main__":
    try:
        install_checkout(Path(sys.argv[1]), Path.cwd())
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        print(f"Installation failed: {error}", file=sys.stderr)
        raise SystemExit(1) from None
