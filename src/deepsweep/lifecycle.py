"""Version-pinned recovery and OSV security checks."""
import json
import re
import subprocess
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import URLError
from . import managers
from .record import Record, RECORD_NAME, human

_VERSION = re.compile(r'[0-9][a-zA-Z0-9.+!_-]*')
OSV_URL = 'https://api.osv.dev/v1/query'


def valid(entry):
    return (managers.is_safe_name(entry.manager, entry.package)
            and bool(_VERSION.fullmatch(entry.version))
            and not (entry.manager == 'pip' and managers._norm(entry.package) in managers.PROTECTED_PIP))


def local_python():
    # Never restore into an unrelated activated virtual environment.
    root = Path.cwd().resolve()
    for folder in ('.venv', 'venv'):
        base = root / folder
        if base.is_symlink() or not (base / 'pyvenv.cfg').is_file():
            continue
        for executable in ('bin/python', 'Scripts/python.exe'):
            p = base / executable
            if p.is_file():
                return str(p)
    return None


def cmd_restore(args):
    rec = Record.load(RECORD_NAME)
    entries = [e for e in rec.entries if e.status == 'removed']
    if not entries:
        print('No removed packages to restore.'); return 0
    if any(not valid(e) or e.key in rec.baseline_keys for e in entries):
        print('Invalid or protected recovery entry; refusing restoration.'); return 1
    for e in entries:
        print(f'  {e.manager}: {e.package} {e.version}')
    if args.dry_run:
        print('Dry run: nothing installed.'); return 0
    groups = {m: [e for e in entries if e.manager == m] for m in ('pip', 'npm')}
    py = local_python() if groups['pip'] else None
    if groups['pip'] and not py:
        print('Create a local .venv or venv before restoring.'); return 1
    if groups['npm'] and not managers.npm_available():
        print('npm is not available.'); return 1
    if not args.yes and input('Restore these exact recorded versions? [y/N] ').strip().lower() not in ('y','yes'):
        print('Cancelled.'); return 0
    failed = False
    for manager, items in groups.items():
        if not items: continue
        try:
            if manager == 'pip':
                before = managers.pip_snapshot(py)
                cmd = [py, '-m', 'pip', 'install', '--no-deps', '--']
                cmd += [f'{e.package}=={e.version}' for e in items]
            else:
                before = {n: managers.npm_version(p) for n,p in managers.npm_snapshot().items()}
                cmd = ['npm','install','--no-save','--package-lock=false','--ignore-scripts','--']
                cmd += [f'{e.package}@{e.version}' for e in items]
            if any(e.package in before and before[e.package] != e.version for e in items):
                print(f'{manager}: existing version conflict; skipped.'); failed = True; continue
            result = subprocess.run(cmd)
            after = (managers.pip_snapshot(py) if manager == 'pip' else
                     {n: managers.npm_version(p) for n,p in managers.npm_snapshot().items()})
            for e in items:
                if after.get(e.package) == e.version:
                    e.status = 'installed'
                    e.size = managers.pip_size(py,e.package) if manager == 'pip' else managers.npm_size(e.package)
                    print(f'Restored {e.package} {e.version}')
                else:
                    print(f'Not restored: {e.package}'); failed = True
            failed |= result.returncode != 0
            rec.save()
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            print(f'{manager} restore failed: {exc}'); failed = True
    return int(failed)


def query_osv(manager, name, version):
    payload = {'package': {'name': name, 'ecosystem': {'pip':'PyPI','npm':'npm'}[manager]}, 'version':version}
    request = Request(OSV_URL, data=json.dumps(payload).encode(), headers={'Content-Type':'application/json'}, method='POST')
    with urlopen(request, timeout=10) as response:
        result = json.load(response)
    if not isinstance(result, dict) or 'error' in result or not isinstance(result.get('vulns', []), list):
        raise ValueError('Unexpected OSV response')
    return result.get('vulns', [])


def cmd_audit(args):
    rec = Record.load(RECORD_NAME)
    entries = rec.entries if args.all else rec.installed
    findings, errors, checked = [], [], 0
    if entries:
        print('Audit sends recorded package names and versions to OSV (api.osv.dev).', file=__import__("sys").stderr)
    for e in entries:
        if not valid(e):
            errors.append(f'{e.manager}:{e.package}: invalid or unsupported record'); continue
        try:
            vulns = query_osv(e.manager,e.package,e.version)
            checked += 1
            for v in vulns:
                findings.append({'manager':e.manager,'package':e.package,'version':e.version,'id':v['id'],'summary':v.get('summary',''),'url':'https://osv.dev/vulnerability/'+v['id']})
        except (OSError, ValueError, KeyError, URLError) as exc:
            errors.append(f'{e.manager}:{e.package}: {exc}')
            # Stop on service failure rather than repeating network timeouts.
            break
    report = {'checked':checked,'requested':len(entries),'findings':findings,'errors':errors,'complete':checked==len(entries) and not errors}
    if args.json:
        print(json.dumps(report,indent=2))
    else:
        for f in findings: print(f"[VULNERABLE] {f['package']} {f['version']}: {f['id']} {f['url']}")
        for error in errors: print('[UNCHECKED] '+error)
        print(f'Checked {checked}/{len(entries)} records; {len(findings)} advisories.')
        if report['complete'] and not findings: print('No known OSV advisories found (not a guarantee of safety).')
        if not report['complete']: print('Audit incomplete; unchecked packages are not cleared.')
    return 2 if not report['complete'] else int(bool(findings))
