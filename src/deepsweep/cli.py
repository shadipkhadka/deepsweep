"""Command line interface for deepsweep."""
import argparse
import subprocess
import sys
from pathlib import Path

from . import __version__, managers, lifecycle
from .record import RECORD_NAME, Record, human

PIP_READ_ERRORS = (subprocess.CalledProcessError, OSError, ValueError)


def _record():
    return Record.load(Path(RECORD_NAME))


def _take_baseline(rec):
    """Remember what is already installed so deepsweep never removes it."""
    items = []
    py = managers.venv_python()
    if py:
        try:
            pip_items = [("pip", n, v) for n, v in sorted(managers.pip_snapshot(py).items())]
            items += pip_items
            print(f"Baseline: {len(pip_items)} pip package(s) already in {py}")
        except PIP_READ_ERRORS:
            print("Could not read the pip packages in the virtual environment; pip baseline skipped.")
    else:
        print("No virtual environment found, so no pip baseline was taken "
              "(fine for npm-only projects).")
    npm_items = [("npm", n, managers.npm_version(folder))
                 for n, folder in sorted(managers.npm_snapshot().items())]
    if npm_items:
        items += npm_items
        print(f"Baseline: {len(npm_items)} npm package(s) already in node_modules")
    rec.baseline = items


def _untracked(rec):
    """Packages in the environment that deepsweep neither baselined nor recorded."""
    known = {(m, n) for m, n, _v in rec.baseline} | {e.key for e in rec.entries}
    found = []
    py = managers.venv_python()
    if py:
        try:
            found += [("pip", n) for n in managers.pip_snapshot(py)
                      if n not in managers.PROTECTED_PIP]
        except PIP_READ_ERRORS:
            pass
    found += [("npm", n) for n in managers.npm_snapshot()]
    return sorted(k for k in found if k not in known)


def cmd_init(args):
    path = Path(RECORD_NAME)
    existed = path.exists()
    rec = Record.load(path)
    print(f"{RECORD_NAME} already exists." if existed else f"Created {RECORD_NAME}")

    if args.venv and not Path(".venv").exists():
        subprocess.run([sys.executable, "-m", "venv", ".venv"], check=True)
        print("Created .venv  (activate it, then use `deepsweep add pip ...`)")

    if rec.entries or rec.baseline:
        print("Baseline and records already exist; leaving them unchanged.")
    else:
        _take_baseline(rec)
    rec.save()
    return 0


def cmd_add(args):
    if args.manager == "pip":
        py = managers.venv_python()
        if py is None:
            print("No virtual environment found. Create one first so removal is safe:\n"
                  "  python -m venv .venv      (or: deepsweep init --venv)")
            return 1
        result = managers.pip_add(py, args.packages)
    else:
        if not managers.npm_available():
            print("npm was not found on your PATH.")
            return 1
        result = managers.npm_add(args.packages)

    if result is None:
        print("Install failed, nothing recorded.")
        return 1
    items, upgraded = result

    rec = _record()
    if items:
        rec.add(args.manager, items)
        rec.save()
        for name, version, size in items:
            print(f"  + {name} {version}  ({human(size)})")
        print(f"Recorded {len(items)} package(s) in {RECORD_NAME}. "
              f"Total installed: {human(rec.installed_size)}")
    else:
        print("Nothing new was installed. Packages that were already present are not tracked.")
    if upgraded:
        print(f"Note: {len(upgraded)} existing package(s) were upgraded and are NOT tracked, "
              f"so deepsweep will not remove them: {', '.join(upgraded)}")
    return 0


def cmd_status(_args):
    rec = _record()
    if not rec.entries and not rec.baseline:
        print("Nothing recorded yet. Use `deepsweep add pip <package>` or `deepsweep add npm <package>`.")
        return 0
    for e in rec.entries:
        print(f"  {e.status:<9} {e.manager:<4} {e.package} {e.version}  ({human(e.size)})")
    print(f"Total installed: {human(rec.installed_size)}")
    print(f"Total freed so far: {human(rec.freed_size)}")
    if rec.baseline:
        print(f"Baseline: {len(rec.baseline)} package(s) were already installed at init and are protected.")
        untracked = _untracked(rec)
        if untracked:
            shown = ", ".join(f"{m}:{n}" for m, n in untracked[:10])
            more = f" (+{len(untracked) - 10} more)" if len(untracked) > 10 else ""
            print(f"Untracked: {len(untracked)} package(s) installed outside deepsweep, "
                  f"so they will not be removed: {shown}{more}")
    return 0


def cmd_remove(args):
    rec = _record()
    baseline = rec.baseline_keys
    active = []
    for e in rec.installed:
        if not managers.is_safe_name(e.manager, e.package):
            print(f"Skipping suspicious entry in {RECORD_NAME}: {e.manager} {e.package!r}")
        elif e.manager == "pip" and managers._norm(e.package) in managers.PROTECTED_PIP:
            print(f"Skipping protected package: {e.package}")
        elif e.key in baseline:
            print(f"Skipping {e.package}: it was already installed before `deepsweep init` (baseline).")
        else:
            active.append(e)
    if not active:
        print("No installed dependencies are recorded. Nothing to remove.")
        return 0

    pip_entries = [e for e in active if e.manager == "pip"]
    npm_entries = [e for e in active if e.manager == "npm"]

    py = None
    if pip_entries:
        py = managers.venv_python()
        if py is None:
            print("No virtual environment found, so pip packages cannot be removed safely.")
            return 1
        print(f"Using Python environment: {py}")

    # Measure what is on disk right now (more accurate than the recorded size).
    sizes = {}
    for e in active:
        sizes[e.key] = (managers.pip_size(py, e.package) if e.manager == "pip"
                        else managers.npm_size(e.package))
    total = sum(sizes.values())

    print("These dependencies will be removed:")
    for e in active:
        print(f"  {e.manager:<4} {e.package} {e.version}  ({human(sizes[e.key])})")
    print(f"Total space to free: {human(total)}")

    if args.dry_run:
        print("Dry run: nothing was deleted.")
        return 0
    if not args.yes:
        answer = input(f"Remove {len(active)} package(s) and free about {human(total)}? [y/N] ")
        if answer.strip().lower() not in ("y", "yes"):
            print("Cancelled. Nothing was deleted.")
            return 0

    removed = []
    if pip_entries:
        saved = managers.pip_freeze_to_file(py)
        print(f"Saved exact versions to {saved} so you can rebuild later.")
        if managers.pip_remove(py, [e.package for e in pip_entries]):
            removed += pip_entries
        else:
            print("pip could not uninstall everything; pip entries stay marked as installed.")
    if npm_entries:
        managers.npm_remove([e.package for e in npm_entries])
        removed += npm_entries
        print("npm packages deleted from node_modules (package.json is unchanged; "
              "run `npm install` to rebuild).")

    freed = sum(sizes[e.key] for e in removed)
    rec.mark_removed(removed, freed)
    rec.save()
    print(f"Freed {human(freed)}. Total freed in this project: {human(rec.freed_size)}")
    return 0


def build_parser():
    p = argparse.ArgumentParser(
        prog="deepsweep",
        description="Record the dependencies you install, see their size, "
                    "and remove them (with permission) when the project is done.")
    p.add_argument("--version", action="version", version=f"deepsweep {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    i = sub.add_parser("init", help=f"create {RECORD_NAME} and a baseline of what is already installed")
    i.add_argument("--venv", action="store_true", help="also create a .venv")
    i.set_defaults(func=cmd_init)

    a = sub.add_parser("add", help="install packages and record them")
    a.add_argument("manager", choices=["pip", "npm"])
    a.add_argument("packages", nargs="+")
    a.set_defaults(func=cmd_add)

    sub.add_parser("status", help="show recorded dependencies, total size and untracked packages"
                   ).set_defaults(func=cmd_status)

    r = sub.add_parser("remove", aliases=["finish"],
                       help="remove the recorded dependencies (asks first)")
    r.add_argument("--dry-run", action="store_true", help="show what would be removed, delete nothing")
    r.add_argument("--yes", "-y", action="store_true", help="skip the confirmation prompt")
    r.set_defaults(func=cmd_remove)
    restore = sub.add_parser("restore", help="restore removed packages at recorded versions")
    restore.add_argument("--dry-run", action="store_true")
    restore.add_argument("--yes", "-y", action="store_true")
    restore.set_defaults(func=lifecycle.cmd_restore)
    audit = sub.add_parser("audit", help="check recorded versions against OSV")
    audit.add_argument("--all", action="store_true", help="include removed records")
    audit.add_argument("--json", action="store_true")
    audit.set_defaults(func=lifecycle.cmd_audit)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
