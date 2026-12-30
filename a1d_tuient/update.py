import os
import re
import shutil
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from venv import EnvBuilder

from . import __version__


def git(*args):
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True,
                          timeout=90).stdout


MIRROR = "https://github.com/M4ryJ4ne/A1d_Tuient.git"


@contextmanager
def available():
    with TemporaryDirectory() as temporary:
        checkout = Path(temporary) / "source"
        git("clone", "--depth", "1", "--", MIRROR, str(checkout))
        revision = git("-C", str(checkout), "rev-parse", "HEAD").strip()
        version_file = git("-C", str(checkout), "show", "HEAD:a1d_tuient/__init__.py")
        match = re.fullmatch(r'__version__ = "(\d+\.\d+\.\d+)"\s*', version_file)
        if not match:
            raise ValueError("Invalid mirror version")
        version = match[1]
        current = tuple(map(int, __version__.split(".")))
        remote = tuple(map(int, version.split(".")))
        marker = Path(sys.prefix) / "a1d-revision"
        installed = marker.read_text(encoding="utf-8").strip() if marker.is_file() else None
        if remote < current or remote == current and installed in {None, revision}:
            yield None
        else:
            yield version, revision, checkout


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
                        str(checkout)], check=True, capture_output=True, timeout=300)
        command = environment / "bin/a1d"
        result = subprocess.check_output([command, "--version"], text=True, timeout=15)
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
    version, revision, checkout = release
    with installation_lock(base):
        launcher = base / "bin/a1d"
        if not launcher.is_symlink() or launcher.resolve().parent.parent != Path(sys.prefix).resolve():
            raise ValueError("The active installation changed")
        if git("-C", str(checkout), "rev-parse", "HEAD").strip() != revision:
            raise ValueError("The update checkout changed")
        activate(base, checkout, version, revision)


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
            if not git("-C", str(checkout), "status", "--porcelain"):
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
