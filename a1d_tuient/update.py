import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from venv import EnvBuilder

from . import __version__


def git(*args):
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True,
                          timeout=90).stdout


def source(base):
    raw = (base / "source").read_text(encoding="utf-8").strip()
    match = re.fullmatch(r"(?:https://github\.com/|git@github\.com:)([\w.-]+/[\w.-]+)", raw,
                         flags=re.ASCII)
    if not match:
        raise ValueError
    return "https://github.com/" + match[1]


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


def install_release(base, url, release):
    version, tag = release
    expected = ".".join(map(str, version))
    launcher = base / "bin/a1d"
    if not launcher.is_symlink() or launcher.resolve().parent.parent != Path(sys.prefix).resolve():
        raise ValueError
    environment = Path(mkdtemp(prefix="version-", dir=base))
    try:
        with TemporaryDirectory(dir=base) as temporary:
            checkout = Path(temporary) / "source"
            git("clone", "--depth", "1", "--branch", tag, "--", url, str(checkout))
            EnvBuilder(with_pip=True).create(environment)
            subprocess.run([str(environment / "bin/python"), "-m", "pip", "install", "--no-deps",
                            str(checkout)], check=True, capture_output=True, timeout=300)
            command = environment / "bin/a1d"
            result = subprocess.check_output([command, "--version"], text=True, timeout=15)
            if result.strip() != f"a1d {expected}":
                raise ValueError
            replacement = Path(temporary) / "a1d"
            replacement.symlink_to(command)
            os.replace(replacement, launcher)
    finally:
        if launcher.resolve().parent.parent != environment:
            shutil.rmtree(environment, ignore_errors=True)
