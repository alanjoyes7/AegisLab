"""Exercise an isolated synthetic workflow; uses a temporary DB and no network."""
import os
from pathlib import Path
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / 'apps/api'))
# Must be set before application imports; never touches the user's configured DB.
os.environ['DATABASE_URL'] = 'sqlite://'
os.environ['REDIS_REQUIRED'] = 'false'
os.environ['API_TOKEN'] = 'offline-test-only-not-a-real-credential'
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app.core import Base, get_db  # noqa: E402

with tempfile.TemporaryDirectory(prefix='aegislab-offline-') as directory:
    engine = create_engine(f'sqlite:///{directory}/test.db', connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)

    def test_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = test_db
    with TestClient(app, headers={'X-AegisLab-Token': os.environ['API_TOKEN']}) as client:
        project = client.post('/api/v1/projects', json={'name': 'Synthetic offline acceptance test'})
        assert project.status_code == 201, project.text
        prefix = f'/api/v1/projects/{project.json()["id"]}'
        before = client.post(prefix + '/assessments/fixture', json={'state': 'vulnerable'})
        assert before.status_code == 201, before.text
        findings = client.get(prefix + '/findings').json()
        assert len(findings) == 1 and findings[0]['synthetic']
        changed = client.post(f'/api/v1/findings/{findings[0]["id"]}/remediations', json={'status': 'in_progress', 'owner': 'Lab operator', 'note': 'Review CSP configuration'})
        assert changed.status_code == 200, changed.text
        after = client.post(prefix + '/assessments/fixture', json={'state': 'patched'})
        assert after.status_code == 201, after.text
        comparison = client.post(prefix + '/comparisons', json={'previous_id': before.json()['id'], 'current_id': after.json()['id']})
        assert comparison.status_code == 201, comparison.text
        assert comparison.json()['result']['verification_outcome'] == 'inconclusive'
        report = client.get(prefix + '/report').json()
        assert report['findings'][0]['status'] == 'in_progress'
        assert len(report['assessments']) == 2 and len(report['audit']) == 5
        print('PASS: create project → fixture import → triage → rescan fixture → comparison → report; no network traffic, no verified-fix claim.')
    app.dependency_overrides.clear()
    engine.dispose()
