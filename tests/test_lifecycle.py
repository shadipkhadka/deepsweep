from pathlib import Path
from types import SimpleNamespace
from deepsweep import lifecycle, managers
from deepsweep.cli import main
from deepsweep.record import Record


def record(tmp_path, monkeypatch, status='removed'):
    monkeypatch.chdir(tmp_path)
    r = Record('deepsweep.txt')
    r.add('pip', [('requests','2.19.0',100)])
    r.entries[0].status = status
    r.save()
    return r


def test_restore_dry_run(tmp_path, monkeypatch):
    record(tmp_path, monkeypatch)
    monkeypatch.setattr(lifecycle.subprocess,'run',lambda *a,**k: (_ for _ in ()).throw(AssertionError('unexpected install')))
    assert main(['restore','--dry-run']) == 0
    assert Record.load('deepsweep.txt').entries[0].status == 'removed'


def test_restore_pins_and_verifies(tmp_path, monkeypatch):
    record(tmp_path, monkeypatch)
    monkeypatch.setattr(lifecycle,'local_python',lambda: '/project/.venv/bin/python')
    snapshots = iter([{}, {'requests':'2.19.0'}])
    monkeypatch.setattr(managers,'pip_snapshot',lambda py:next(snapshots))
    monkeypatch.setattr(managers,'pip_size',lambda *a:123)
    def run(cmd):
        assert cmd[-1] == 'requests==2.19.0'
        assert '--no-deps' in cmd
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(lifecycle.subprocess,'run',run)
    assert main(['restore','--yes']) == 0
    e=Record.load('deepsweep.txt').entries[0]
    assert (e.status,e.size)==('installed',123)


def test_audit_vulnerable(tmp_path, monkeypatch, capsys):
    record(tmp_path, monkeypatch,'installed')
    monkeypatch.setattr(lifecycle,'query_osv',lambda *a:[{'id':'TEST-123'}])
    assert main(['audit','--json']) == 1
    import json
    result=json.loads(capsys.readouterr().out)
    assert result['complete'] and result['findings'][0]['id']=='TEST-123'


def test_audit_offline(tmp_path, monkeypatch, capsys):
    record(tmp_path, monkeypatch,'installed')
    def offline(*a): raise OSError('offline')
    monkeypatch.setattr(lifecycle,'query_osv',offline)
    assert main(['audit'])==2
    assert 'Audit incomplete' in capsys.readouterr().out


def test_audit_clean(tmp_path, monkeypatch):
    record(tmp_path, monkeypatch,'installed')
    monkeypatch.setattr(lifecycle,'query_osv',lambda *a:[])
    assert main(['audit'])==0


def test_restore_invalid_version(tmp_path, monkeypatch):
    r=record(tmp_path, monkeypatch)
    r.entries[0].version='unknown';r.save()
    assert main(['restore','--dry-run'])==1
