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


def normalize_source(raw):
    match = re.fullmatch(r"(?:https://github\.com/|git@github\.com:)([\w.-]+/[\w.-]+)", raw,
                         flags=re.ASCII)
    if not match:
        raise ValueError
    return "https://github.com/" + match[1]


def source(base):
    return normalize_source((base / "source").read_text(encoding="utf-8").strip())


def available(url):
    current = tuple(map(int, __version__.split(".")))
    releases = []
    for line in git("ls-remote", "--tags", "--refs", url).splitlines():
        match = re.fullmatch(r"[0-9a-f]{40,64}\s+refs/tags/(v?(\d+)\.(\d+)\.(\d+))", line)
        if match:
            tag, major, minor, patch = match.groups()
            version = tuple(map(int, (major, minor, patch)))
            if version > current:
                releases.append((version, tag))
    return max(releases, default=None)


@contextmanager
def installation_lock(base):
    import fcntl

    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (base / "install.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def activate(base, checkout, expected):
    launcher = base / "bin/a1d"
    launcher.parent.mkdir(exist_ok=True)
    environment = Path(mkdtemp(prefix="version-", dir=base))
    try:
        EnvBuilder(with_pip=True).create(environment)
        subprocess.run([str(environment / "bin/python"), "-m", "pip", "install", "--no-deps",
                        str(checkout)], check=True, timeout=300)
        command = environment / "bin/a1d"
        result = subprocess.check_output([command, "--version"], text=True, timeout=15)
        if result.strip() != f"a1d {expected}":
            raise ValueError("Unexpected installed version")
        with TemporaryDirectory(dir=base) as temporary:
            replacement = Path(temporary) / "a1d"
            replacement.symlink_to(command)
            os.replace(replacement, launcher)
    finally:
        if launcher.resolve().parent.parent != environment:
            shutil.rmtree(environment, ignore_errors=True)


def install_release(base, url, release):
    version, tag = release
    expected = ".".join(map(str, version))
    with installation_lock(base):
        launcher = base / "bin/a1d"
        if not launcher.is_symlink() or launcher.resolve().parent.parent != Path(sys.prefix).resolve():
            raise ValueError("The active installation changed")
        with TemporaryDirectory(dir=base) as temporary:
            checkout = Path(temporary) / "source"
            git("clone", "--depth", "1", "--branch", tag, "--", url, str(checkout))
            activate(base, checkout, expected)


def install_checkout(base, checkout):
    with installation_lock(base):
        try:
            url = normalize_source(git("-C", str(checkout), "remote", "get-url", "origin").strip())
        except (OSError, subprocess.SubprocessError, ValueError):
            url = None
        launcher = base / "bin/a1d"
        if launcher.is_symlink():
            reported = subprocess.run([launcher, "--version"], capture_output=True, text=True,
                                      timeout=15)
            match = re.fullmatch(r"a1d (\d+\.\d+\.\d+)\s*", reported.stdout)
            active = tuple(map(int, match[1].split("."))) if match else ()
            if reported.returncode == 0 and active > tuple(map(int, __version__.split("."))):
                return
        activate(base, checkout, __version__)
        if url:
            with TemporaryDirectory(dir=base) as temporary:
                replacement = Path(temporary) / "source"
                replacement.write_text(url + "\n", encoding="utf-8")
                os.replace(replacement, base / "source")
        else:
            (base / "source").unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        install_checkout(Path(sys.argv[1]), Path.cwd())
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        print(f"Installation failed: {error}", file=sys.stderr)
        raise SystemExit(1) from None
