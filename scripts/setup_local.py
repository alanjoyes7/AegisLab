"""Prepare local configuration without overwriting existing credentials or data."""
import argparse
import os
from pathlib import Path
import secrets

ROOT = Path(__file__).resolve().parents[1]


def prepare(root: Path, mode: str):
    path = root / '.env'
    if path.exists():
        raise SystemExit('Existing .env preserved. Edit it explicitly to change modes; no files were replaced.')
    local = root / '.local'
    local.mkdir(mode=0o700, exist_ok=True)
    password = secrets.token_hex(24)
    database = f'sqlite:///{(local / "aegislab.db").as_posix()}' if mode == 'sqlite' else f'postgresql+psycopg://aegislab:{password}@localhost:5432/aegislab'
    content = f'POSTGRES_PASSWORD={password}\nDATABASE_URL={database}\nREDIS_URL=redis://localhost:6379/0\nREDIS_REQUIRED={str(mode == "docker").lower()}\nLOCAL_LAB_ONLY=true\nAPI_TOKEN={secrets.token_urlsafe(32)}\n'
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as handle:
        handle.write(content)
    print(f'Created protected .env for {mode} mode. Credentials are not printed. Keep this file private.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=['sqlite', 'docker'], default='sqlite')
    args = parser.parse_args()
    prepare(ROOT, args.mode)
