# deepsweep

Record every dependency you install in a project, see how much space they take,
and remove them (after asking permission) when the project is finished.

Everything is stored in one plain text file, `deepsweep.txt`, inside the project.

## Install

```bash
pipx install .          # or: pip install -e .
```

Once published, the package name on PyPI will be `deepsweep-cli`; the command is `deepsweep`.
See [ROADMAP.md](ROADMAP.md) for what is done and what is planned.

## Use

Run these inside your project folder:

```bash
deepsweep init --venv           # create deepsweep.txt (and a .venv for Python projects)
source .venv/bin/activate     # Windows: .venv\Scripts\activate

deepsweep add pip requests      # installs, records it AND the packages it pulled in, with sizes
deepsweep add npm express

deepsweep status                # what is recorded, total size, total space freed so far

deepsweep remove --dry-run      # show what would be removed, delete nothing
deepsweep remove                # asks "[y/N]" before deleting anything
deepsweep remove --yes          # skip the question (scripts)
```

`deepsweep finish` is an alias for `deepsweep remove`.

## What `deepsweep.txt` looks like

```
# project: myapp
# total size of installed dependencies: 2.9 MB
# total space freed so far: 0 B
# time | manager | package | version | size_bytes | status
2026-12-10 14:32 | pip | requests | 2.34.2 | 478367 | installed
2026-12-10 14:32 | pip | urllib3 | 2.8.0 | 927365 | installed
2026-12-10 14:35 | npm | left-pad | 1.3.0 | 9752 | installed

# cleanup history

# baseline (already installed when `deepsweep init` ran; never removed)
pip | pip | 24.0
```

After a cleanup the entries are marked `removed` and a line is added to the history
with the number of bytes freed.

## Safety

- **Baseline:** `deepsweep init` records what is already installed. Those packages, and any package that
  existed before a `deepsweep add`, are never removed.
- It always asks before deleting (unless you pass `--yes`). `--dry-run` deletes nothing.
- **pip:** only works inside a virtual environment, never the system Python. Only packages
  recorded in `deepsweep.txt` are uninstalled. `pip`, `setuptools` and `wheel` are never touched.
  Before removing, exact versions are saved to `requirements.txt` (or
  `requirements.deepsweep.txt` if you already have one) so you can rebuild.
- **npm:** only the recorded folders inside `node_modules` are deleted. `package.json` and the
  lockfile are left alone, so `npm install` rebuilds everything.

## Limits

- Only installs made through `deepsweep add` are recorded. A plain `pip install` or `npm install <pkg>`
  is not tracked, but `deepsweep status` lists such "untracked" packages so you can see them.
- Sizes are the files a package owns on disk, measured when it is installed and again before removal.

## Development

```bash
pip install -e . pytest
pytest
```

MIT licensed.

## Restore and security audit (v0.3.0)

```bash
deepsweep restore --dry-run  # preview exact recorded versions
deepsweep restore            # confirm and reinstall removed records
deepsweep audit              # query OSV for installed recorded versions
deepsweep audit --all --json  # include removed records; JSON output
```

Restore requires a project-local `.venv` or `venv` for pip. It pins each
recorded version, refuses existing version conflicts, and updates records only
when the installed version matches. npm recovery disables lifecycle scripts and
preserves the manifest and lockfile; some packages need a separate rebuild.
This is version recovery, not a byte-for-byte environment snapshot. Registries
must still provide the recorded versions. npm may resolve additional transitive
packages; pip recovery does not install missing unrecorded dependencies.

Audit sends package names, ecosystem and recorded versions to api.osv.dev over
HTTPS. It does not scan source files or detect all malicious packages. Recorded
versions can differ from live installations. Exit codes: 0 = complete with no
known findings, 1 = known findings, 2 = incomplete scan. An offline scan is
never treated as clean. Live OSV access was unavailable in the build environment;
network behavior is covered by mocked tests.
