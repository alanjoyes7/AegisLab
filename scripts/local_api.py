"""Apply migrations and start the loopback-only API using the repository .env."""
import os
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
config = root / '.env'
if not config.exists():
    raise SystemExit('Run python scripts/setup_local.py first.')
try:
    from dotenv import dotenv_values
except ImportError:
    raise SystemExit('Install apps/api/requirements.txt into your virtual environment first.') from None
os.umask(0o077)
env = os.environ.copy()
# Explicit shell environment overrides the file, matching Pydantic settings.
for key, value in dotenv_values(config).items():
    if value is not None:
        env.setdefault(key, value)
if len(env.get('API_TOKEN', '')) < 24:
    raise SystemExit('Configure a random API_TOKEN of at least 24 characters in .env.')
subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', 'head'], cwd=root / 'apps/api', env=env, check=True)
subprocess.run([sys.executable, '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8090'], cwd=root / 'apps/api', env=env, check=True)
