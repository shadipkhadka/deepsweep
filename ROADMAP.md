# deepsweep roadmap

Status key: [x] done, [ ] to do.

## Phase 1 · Week 1 · CLI foundation
Project initialization, baseline snapshots and dependency records.
- [x] `deepsweep init` creates the project record (`deepsweep.txt`), optionally with a `.venv`
- [x] Dependency records: name, version, size on disk, status, timestamp
- [x] Baseline snapshot: `init` records what is already installed (pip in the venv, npm in `node_modules`)

## Phase 2 · Week 2 · Dependency tracking
Support Python pip, virtual environments and disk usage calculation.
- [x] `deepsweep add pip <pkg>` records the package and every dependency it pulled in
- [x] Virtual environment detection (active venv, `.venv/`, `venv/`); refuses to touch the system Python
- [x] Disk usage per package and a running total in the record header
- [x] `deepsweep status` lists untracked packages (installed outside deepsweep)
- [ ] `deepsweep add pip -r requirements.txt` to import an existing project

## Phase 3 · Week 3 · Safe cleanup
Deletion previews, confirmation prompts and protected dependencies.
- [x] Preview with `deepsweep remove --dry-run`
- [x] Confirmation prompt before anything is deleted (`--yes` to skip)
- [x] Protected packages: `pip`, `setuptools`, `wheel` are never removed
- [x] Space-freed history saved in the record
- [ ] User-configurable protect list (e.g. a `protect` section in `deepsweep.txt`)
- [x] Baseline packages are protected automatically; `add` only records packages that are genuinely new

## Phase 4 · Week 4-5 · Cross-platform package support
Add npm, Homebrew and a shared dependency registry.
- [x] npm: `deepsweep add npm <pkg>` records new folders in `node_modules`; removal leaves `package.json` alone
- [ ] Homebrew (`deepsweep add brew <formula>`, record dependencies and sizes, `brew uninstall`)
- [ ] Shared registry (e.g. `~/.deepsweep/registry.json`) so `deepsweep scan` can list every tracked project and its size
- [ ] Windows and Linux testing

## Phase 5 · Week 6 · Public release
Documentation, security testing, GitHub, PyPI and installation instructions.
- [x] README, MIT license, `.gitignore`, automated tests
- [x] Security fix: package names in `deepsweep.txt` are validated, so an edited record cannot make `remove` delete folders outside `node_modules` or pass options to pip
- [ ] More security testing: symlinks inside `node_modules`, huge or malformed record files, running static analysis (`bandit`) and `pip-audit`
- [ ] Put "Your Name" in `LICENSE`, add a CHANGELOG
- [ ] Push to GitHub, add CI (run the tests on macOS, Linux, Windows)
- [ ] Publish to PyPI as **deepsweep-cli** (the name `deepsweep` is already taken on PyPI; the command stays `deepsweep`)
- [ ] Installation instructions tested on a clean machine

## v0.3.0 · Recovery and security
- [x] Version-pinned restore with confirmation and verification
- [x] OSV audit with JSON output and incomplete-scan exit status
- [x] Mocked recovery and audit tests
- [ ] Live OSV and package-registry integration testing
- [ ] Automatic shell tracking, global ownership registry, dependency graph
- [ ] Environment snapshots/diff, integrity receipts, storage analyzer/dashboard
- [ ] Homebrew and other package managers, static usage analysis
