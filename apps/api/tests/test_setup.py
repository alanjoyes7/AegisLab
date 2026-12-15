import importlib.util
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('setup_local', ROOT / 'scripts' / 'setup_local.py')
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


def test_setup_uses_local_sqlite_and_preserves_config(tmp_path, capsys):
    setup.prepare(tmp_path, 'sqlite')
    config = (tmp_path / '.env').read_text()
    values = dict(line.split('=', 1) for line in config.splitlines())
    assert values['DATABASE_URL'].startswith('sqlite:///')
    assert values['REDIS_REQUIRED'] == 'false'
    assert len(values['API_TOKEN']) >= 24
    assert values['API_TOKEN'] not in capsys.readouterr().out
    with pytest.raises(SystemExit, match='preserved'):
        setup.prepare(tmp_path, 'docker')
    assert (tmp_path / '.env').read_text() == config


def test_docker_setup_generates_independent_credentials(tmp_path):
    a = tmp_path / 'a'
    b = tmp_path / 'b'
    a.mkdir()
    b.mkdir()
    setup.prepare(a, 'docker')
    setup.prepare(b, 'docker')
    first = (a / '.env').read_text()
    second = (b / '.env').read_text()
    assert first != second
    assert 'REDIS_REQUIRED=true' in first
    assert 'postgresql+psycopg://' in first
