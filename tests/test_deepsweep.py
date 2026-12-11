from pathlib import Path

import pytest

from deepsweep import managers
from deepsweep.cli import main
from deepsweep.record import Entry, Record, human


@pytest.fixture(autouse=True)
def no_active_venv(monkeypatch):
    """Keep tests independent of whatever virtualenv the tests are run from."""
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)


def make_fake_npm_package(name, nbytes=1000):
    folder = Path("node_modules") / name
    folder.mkdir(parents=True)
    (folder / "package.json").write_text('{"version": "1.2.3"}')
    (folder / "index.js").write_bytes(b"x" * nbytes)
    return folder


def record_with_npm(*names):
    rec = Record(Path("deepsweep.txt"))
    rec.add("npm", [(n, "1.2.3", 1000) for n in names])
    rec.save()
    return rec


def test_human():
    assert human(0) == "0 B"
    assert human(1536) == "1.5 KB"
    assert human(5 * 1024 ** 2) == "5.0 MB"


def test_record_roundtrip_and_totals(tmp_path):
    path = tmp_path / "deepsweep.txt"
    rec = Record(path)
    rec.add("pip", [("requests", "2.32.3", 500), ("urllib3", "2.2.0", 300)])
    rec.mark_removed([rec.entries[1]], 300)
    rec.save()

    loaded = Record.load(path)
    assert [e.package for e in loaded.entries] == ["requests", "urllib3"]
    assert loaded.installed_size == 500
    assert loaded.freed_size == 300
    assert "total size of installed dependencies" in path.read_text()


def test_adding_same_package_replaces_old_line():
    rec = Record(Path("x.txt"))
    rec.add("pip", [("requests", "1.0", 10)])
    rec.add("pip", [("requests", "2.0", 20)])
    assert len(rec.entries) == 1 and rec.entries[0].version == "2.0"


def test_garbage_lines_are_ignored(tmp_path):
    path = tmp_path / "deepsweep.txt"
    path.write_text("not | a | valid line\n")
    assert Record.load(path).entries == []


def test_dir_size(tmp_path):
    (tmp_path / "a").write_bytes(b"12345")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b").write_bytes(b"123")
    assert managers.dir_size(tmp_path) == 8


def test_npm_snapshot_handles_scoped_packages(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    make_fake_npm_package("left-pad")
    make_fake_npm_package("@types/node")
    assert set(managers.npm_snapshot()) == {"left-pad", "@types/node"}


def test_npm_spec_name():
    assert managers.npm_spec_name("express@4.18.2") == "express"
    assert managers.npm_spec_name("@types/node@20") == "@types/node"
    assert managers.npm_spec_name("@types/node") == "@types/node"


def test_dry_run_deletes_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    folder = make_fake_npm_package("left-pad")
    record_with_npm("left-pad")
    assert main(["remove", "--dry-run"]) == 0
    assert folder.exists()
    assert "Dry run" in capsys.readouterr().out


def test_saying_no_deletes_nothing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    folder = make_fake_npm_package("left-pad")
    record_with_npm("left-pad")
    monkeypatch.setattr("builtins.input", lambda _prompt: "n")
    main(["remove"])
    assert folder.exists()
    assert Record.load(Path("deepsweep.txt")).freed_size == 0


def test_saying_yes_removes_and_records_space(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    make_fake_npm_package("left-pad", 1000)
    make_fake_npm_package("@types/node", 2000)
    record_with_npm("left-pad", "@types/node")
    monkeypatch.setattr("builtins.input", lambda _prompt: "y")
    assert main(["remove"]) == 0

    assert not Path("node_modules/left-pad").exists()
    assert not Path("node_modules/@types").exists()  # emptied scope folder cleaned up
    rec = Record.load(Path("deepsweep.txt"))
    assert rec.installed == []
    assert rec.freed_size > 3000  # file bytes plus the package.json files
    assert all(e.status == "removed" for e in rec.entries)
    assert len(rec.history) == 1


def test_remove_with_nothing_recorded(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["remove", "--yes"]) == 0
    assert "Nothing to remove" in capsys.readouterr().out


def test_init_creates_record(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main(["init"]) == 0
    assert Path("deepsweep.txt").exists()


def test_pip_refuses_without_virtualenv(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)
    assert main(["add", "pip", "requests"]) == 1
    assert "virtual environment" in capsys.readouterr().out


def test_is_safe_name():
    assert managers.is_safe_name("npm", "left-pad")
    assert managers.is_safe_name("npm", "@types/node")
    assert managers.is_safe_name("pip", "charset-normalizer")
    for bad in ("..", "../outside", "/etc", "a/b", "@scope/../x", ""):
        assert not managers.is_safe_name("npm", bad)
    for bad in ("-r", "--help", "a b", "../x", ""):
        assert not managers.is_safe_name("pip", bad)
    assert not managers.is_safe_name("brew", "wget")  # not supported yet


def test_remove_ignores_path_traversal_in_record(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    make_fake_npm_package("left-pad")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "precious.txt").write_text("do not delete")
    record_with_npm("../outside")
    assert main(["remove", "--yes"]) == 0
    assert (outside / "precious.txt").exists()
    assert "suspicious" in capsys.readouterr().out


def test_record_roundtrip_keeps_baseline(tmp_path):
    path = tmp_path / "deepsweep.txt"
    rec = Record(path)
    rec.baseline = [("pip", "pip", "24.0"), ("npm", "left-pad", "1.3.0")]
    rec.add("pip", [("requests", "2.0", 100)])
    rec.save()
    loaded = Record.load(path)
    assert loaded.baseline == rec.baseline
    assert [e.package for e in loaded.entries] == ["requests"]
    assert ("npm", "left-pad") in loaded.baseline_keys


def test_init_takes_npm_baseline(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    make_fake_npm_package("left-pad")
    assert main(["init"]) == 0
    rec = Record.load(Path("deepsweep.txt"))
    assert rec.baseline == [("npm", "left-pad", "1.2.3")]
    assert "no pip baseline" in capsys.readouterr().out


def test_second_init_keeps_existing_baseline(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    make_fake_npm_package("left-pad")
    main(["init"])
    make_fake_npm_package("later")
    main(["init"])
    assert [b[1] for b in Record.load(Path("deepsweep.txt")).baseline] == ["left-pad"]


def test_remove_never_touches_baseline_packages(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    folder = make_fake_npm_package("left-pad")
    rec = record_with_npm("left-pad")
    rec.baseline = [("npm", "left-pad", "1.2.3")]
    rec.save()
    assert main(["remove", "--yes"]) == 0
    assert folder.exists()
    assert "baseline" in capsys.readouterr().out


def test_status_lists_untracked_packages(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    make_fake_npm_package("left-pad")
    main(["init"])
    make_fake_npm_package("sneaky")  # installed outside deepsweep
    capsys.readouterr()
    main(["status"])
    out = capsys.readouterr().out
    assert "Untracked: 1" in out and "npm:sneaky" in out


class _Ok:
    returncode = 0


def test_npm_add_records_only_new_packages(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    make_fake_npm_package("old")

    def fake_run(cmd, *args, **kwargs):
        make_fake_npm_package("fresh")
        return _Ok()

    monkeypatch.setattr(managers.subprocess, "run", fake_run)
    monkeypatch.setattr(managers.shutil, "which", lambda name: "npm")
    items, upgraded = managers.npm_add(["old", "fresh"])
    assert [i[0] for i in items] == ["fresh"] and upgraded == []


def test_pip_add_ignores_upgrades_of_existing_packages(monkeypatch):
    snapshots = iter([{"pip": "1", "six": "1.0"},
                      {"pip": "2", "six": "2.0", "requests": "3"}])
    monkeypatch.setattr(managers, "pip_snapshot", lambda py: next(snapshots))
    monkeypatch.setattr(managers, "pip_size", lambda py, name: 10)
    monkeypatch.setattr(managers.subprocess, "run", lambda *a, **k: _Ok())
    items, upgraded = managers.pip_add("python", ["requests"])
    assert items == [("requests", "3", 10)]   # pip itself is protected, six is not ours
    assert upgraded == ["six"]
