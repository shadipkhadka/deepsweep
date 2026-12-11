"""Reading and writing the deepsweep.txt record file."""
from datetime import datetime
from pathlib import Path

RECORD_NAME = "deepsweep.txt"
SEP = " | "
HISTORY_MARKER = "# cleanup history"
BASELINE_MARKER = "# baseline (already installed when `deepsweep init` ran; never removed)"


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def human(n):
    """Format a byte count, e.g. 1536 -> '1.5 KB'."""
    n = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} B" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


class Entry:
    def __init__(self, time, manager, package, version, size, status="installed"):
        self.time = time
        self.manager = manager
        self.package = package
        self.version = version
        self.size = int(size)
        self.status = status

    @property
    def key(self):
        return (self.manager, self.package)

    def to_line(self):
        return SEP.join([self.time, self.manager, self.package, self.version,
                         str(self.size), self.status])


class Record:
    """The txt file: one line per dependency, a cleanup history, and a baseline."""

    def __init__(self, path):
        self.path = Path(path)
        self.project = self.path.absolute().parent.name
        self.created = now()
        self.entries = []
        self.history = []   # (time, bytes_freed, packages_removed)
        self.baseline = []  # (manager, package, version) present before deepsweep init

    # ---- loading / saving -------------------------------------------------
    @classmethod
    def load(cls, path):
        rec = cls(path)
        if not rec.path.exists():
            return rec
        mode = "entries"
        for raw in rec.path.read_text().splitlines():
            line = raw.strip()
            if not line:
                continue
            if line == HISTORY_MARKER:
                mode = "history"
                continue
            if line == BASELINE_MARKER:
                mode = "baseline"
                continue
            if line.startswith("#"):
                if line.startswith("# project:"):
                    rec.project = line.split(":", 1)[1].strip()
                elif line.startswith("# created:"):
                    rec.created = line.split(":", 1)[1].strip()
                continue
            parts = line.split(SEP)
            try:
                if mode == "history":
                    rec.history.append((parts[0], int(parts[1].split()[0]),
                                        int(parts[2].split()[0])))
                elif mode == "baseline":
                    rec.baseline.append((parts[0], parts[1], parts[2]))
                else:
                    rec.entries.append(Entry(*parts))
            except (ValueError, IndexError, TypeError):
                continue  # ignore lines that were edited into nonsense
        return rec

    def save(self):
        lines = [
            "# deepsweep record - managed by the deepsweep command",
            f"# project: {self.project}",
            f"# created: {self.created}",
            f"# total size of installed dependencies: {human(self.installed_size)}",
            f"# total space freed so far: {human(self.freed_size)}",
            f"# baseline packages recorded at init: {len(self.baseline)}",
            "#",
            "# time | manager | package | version | size_bytes | status",
        ]
        lines += [e.to_line() for e in self.entries]
        lines += ["", HISTORY_MARKER]
        lines += [SEP.join([t, f"{b} bytes ({human(b)})", f"{n} packages"])
                  for t, b, n in self.history]
        lines += ["", BASELINE_MARKER]
        lines += [SEP.join(item) for item in self.baseline]
        self.path.write_text("\n".join(lines) + "\n")

    # ---- queries ----------------------------------------------------------
    @property
    def installed(self):
        return [e for e in self.entries if e.status == "installed"]

    @property
    def installed_size(self):
        return sum(e.size for e in self.installed)

    @property
    def freed_size(self):
        return sum(b for _t, b, _n in self.history)

    @property
    def baseline_keys(self):
        return {(m, p) for m, p, _v in self.baseline}

    # ---- changes ----------------------------------------------------------
    def add(self, manager, items):
        """items: list of (name, version, size_bytes)."""
        for name, version, size in items:
            self.entries = [e for e in self.entries if e.key != (manager, name)]
            self.entries.append(Entry(now(), manager, name, version, size))

    def mark_removed(self, entries, bytes_freed):
        for e in entries:
            e.status = "removed"
        self.history.append((now(), int(bytes_freed), len(entries)))
