"""Exercise real PostgreSQL, Redis and persistent evidence after migrations."""
import sys
from pathlib import Path
from uuid import UUID, uuid4
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'apps' / 'api'))
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import delete  # noqa: E402
from app.main import app  # noqa: E402
from app.core import SessionLocal, settings  # noqa: E402
from app.models import Project  # noqa: E402
from app.assessment_models import AuditEvent, Asset, Assessment, Finding, Comparison  # noqa: E402

with TestClient(app, headers={'X-AegisLab-Token': settings.api_token}) as client:
    health = client.get('/health')
    assert health.status_code == 200, health.text
    assert health.json()['services'] == {'database': 'healthy', 'redis': 'healthy'}
    response = client.post('/api/v1/projects', json={'name': f'Integration test {uuid4()}'})
    assert response.status_code == 201, response.text
    project_id = UUID(response.json()['id'])
    prefix = f'/api/v1/projects/{project_id}'
    try:
        assert client.get(prefix).status_code == 200
        before = client.post(prefix + '/assessments/fixture', json={'state': 'vulnerable'})
        assert before.status_code == 201, before.text
        after = client.post(prefix + '/assessments/fixture', json={'state': 'patched'})
        assert after.status_code == 201, after.text
        result = client.post(prefix + '/comparisons', json={'previous_id': before.json()['id'], 'current_id': after.json()['id']})
        assert result.status_code == 201, result.text
        assert result.json()['result']['verification_outcome'] == 'inconclusive'
        report = client.get(prefix + '/report').json()
        assert len(report['findings']) == 1 and len(report['assessments']) == 2
        assert report['findings'][0]['status'] == 'new'
    finally:
        # Delete only the records created by this isolated test, in FK order.
        with SessionLocal() as db:
            for model in (Comparison, Finding, AuditEvent, Assessment, Asset):
                db.execute(delete(model).where(model.project_id == project_id))
            db.execute(delete(Project).where(Project.id == project_id))
            db.commit()
print('PASS: PostgreSQL migrations, persistent evidence workflow, Redis health, and isolated test-data cleanup')
