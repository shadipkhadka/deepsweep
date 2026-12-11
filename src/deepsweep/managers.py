"""Talking to pip and npm: install, measure, and remove packages."""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

# Never record or uninstall these: removing them would break the environment itself.
PROTECTED_PIP = {"pip", "setuptools", "wheel"}


_NPM_NAME = re.compile(r"^(@[a-z0-9][a-z0-9._~-]*/)?[a-z0-9][a-z0-9._~-]*$", re.I)
_PIP_NAME = re.compile(r"^[a-z0-9][a-z0-9._-]*$", re.I)


def is_safe_name(manager, name):
    """True only for plausible package names.

    deepsweep.txt is a plain text file, so anyone could edit it. Without this check a
    line like `npm | ../../Documents` would make `remove` delete folders outside
    node_modules, and a pip name starting with "-" would be read by pip as an option.
    """
    if manager == "npm":
        return bool(_NPM_NAME.match(name))
    if manager == "pip":
        return bool(_PIP_NAME.match(name))
    return False


def dir_size(path):
    """Total size in bytes of every file under path (symlinks are not followed)."""
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.lstat(os.path.join(root, name)).st_size
            except OSError:
                pass
    return total


# ---------------------------------------------------------------- pip ------
def venv_python(project="."):
    """Python of the active virtualenv, or of a .venv/venv folder in the project.

    Returns None when there is no virtual environment, so we never touch the
    system-wide Python.
    """
    candidates = []
    active = os.environ.get("VIRTUAL_ENV")
    if active:
        candidates += [Path(active) / "bin" / "python",
                       Path(active) / "Scripts" / "python.exe"]
    for folder in (".venv", "venv"):
        base = Path(project) / folder
        candidates += [base / "bin" / "python", base / "Scripts" / "python.exe"]
    for c in candidates:
        if c.exists():
            return str(c.absolute())  # absolute(), not resolve(): keep the venv's own path
    return None


def _norm(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def pip_snapshot(py):
    out = subprocess.run([py, "-m", "pip", "list", "--format=json"],
                         capture_output=True, text=True, check=True).stdout
    return {_norm(p["name"]): p["version"] for p in json.loads(out)}


def pip_size(py, name):
    """Size of all files an installed package owns, from `pip show -f`."""
    out = subprocess.run([py, "-m", "pip", "show", "-f", name],
                         capture_output=True, text=True).stdout
    location, in_files, total = None, False, 0
    for line in out.splitlines():
        if line.startswith("Location:"):
            location = Path(line.split(":", 1)[1].strip())
        elif line.startswith("Files:"):
            in_files = True
        elif in_files and line.startswith("  ") and location:
            try:
                total += os.lstat(location / line.strip()).st_size
            except OSError:
                pass
    return total


def pip_add(py, specs):
    """Install specs. Returns ([(name, version, size)], upgraded) or None on failure.

    Only packages that did not exist before are recorded, so only those can be removed
    later. Packages that already existed and were upgraded are returned in `upgraded`
    but NOT recorded: deepsweep never removes something it did not bring in.
    """
    before = pip_snapshot(py)
    if subprocess.run([py, "-m", "pip", "install", *specs]).returncode != 0:
        return None
    after = pip_snapshot(py)
    new = [n for n in after if n not in before and n not in PROTECTED_PIP]
    upgraded = [n for n in after
                if n in before and before[n] != after[n] and n not in PROTECTED_PIP]
    return [(n, after[n], pip_size(py, n)) for n in sorted(new)], sorted(upgraded)


def pip_freeze_to_file(py):
    """Save exact versions so the project can be rebuilt. Never overwrites an
    existing requirements.txt. Returns the file name written."""
    frozen = subprocess.run([py, "-m", "pip", "freeze"],
                            capture_output=True, text=True).stdout
    target = Path("requirements.txt")
    if target.exists():
        target = Path("requirements.deepsweep.txt")
    target.write_text(frozen)
    return target.name


def pip_remove(py, names):
    cmd = [py, "-m", "pip", "uninstall", "-y", *names]
    return subprocess.run(cmd).returncode == 0


# ---------------------------------------------------------------- npm ------
def npm_available():
    return shutil.which("npm") is not None


def npm_snapshot():
    """{package name: folder} for everything directly inside node_modules."""
    nm = Path("node_modules")
    found = {}
    if not nm.is_dir():
        return found
    for entry in nm.iterdir():
        if entry.name.startswith(".") or not entry.is_dir():
            continue
        if entry.name.startswith("@"):  # scoped packages: @scope/name
            for sub in entry.iterdir():
                if sub.is_dir():
                    found[f"{entry.name}/{sub.name}"] = sub
        else:
            found[entry.name] = entry
    return found


def npm_version(folder):
    try:
        return json.loads((Path(folder) / "package.json").read_text())["version"]
    except (OSError, KeyError, ValueError):
        return "unknown"


def npm_spec_name(spec):
    at = spec.rfind("@")  # keep the leading @ of scoped names
    return spec[:at] if at > 0 else spec


def npm_add(specs):
    """Install specs. Returns ([(name, version, size)], []) or None on failure.
    Only folders that are new in node_modules are recorded."""
    before = set(npm_snapshot())
    if subprocess.run([shutil.which("npm") or "npm", "install", *specs]).returncode != 0:
        return None
    after = npm_snapshot()
    new = set(after) - before
    return [(n, npm_version(after[n]), dir_size(after[n])) for n in sorted(new)], []


def npm_size(name):
    folder = Path("node_modules") / name
    return dir_size(folder) if folder.is_dir() else 0


def npm_remove(names):
    """Delete the package folders. package.json and the lockfile are left alone,
    so `npm install` rebuilds everything later."""
    for name in names:
        folder = Path("node_modules") / name
        if folder.is_dir():
            shutil.rmtree(folder)
        if name.startswith("@"):  # drop an emptied @scope folder
            scope = folder.parent
            if scope.is_dir() and not any(scope.iterdir()):
                scope.rmdir()
    return True
