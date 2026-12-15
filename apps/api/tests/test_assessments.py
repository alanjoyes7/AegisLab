import copy
from app.core import settings
from app.evidence import digest
from test_evidence import zap


def project(client, name='Test lab'):
    response=client.post('/api/v1/projects',json={'name':name})
    assert response.status_code == 201, response.text
    return '/api/v1/projects/'+response.json()['id']


def test_auth_is_required_and_fails_closed(client, monkeypatch):
    assert client.get('/api/v1/projects',headers={'X-AegisLab-Token':''}).status_code == 401
    assert client.get('/api/v1/projects',headers={'X-AegisLab-Token':'wrong'}).status_code == 401
    monkeypatch.setattr(settings,'api_token','')
    assert client.get('/api/v1/projects').status_code == 503
    assert client.get('/health').status_code == 200


def test_scope_asset_registration_and_boundaries(client):
    prefix=project(client)
    asset={'name':'Lab','url':'http://localhost:3000/app','approved':True,'exclusions':['/app/logout']}
    created=client.post(prefix+'/assets',json=asset)
    assert created.status_code == 201
    for target, allowed in [('http://localhost:3000/app/page',True),('http://localhost:3000/application',False),('http://localhost:3000/app/logout',False),('http://localhost:3001/app',False),('https://google.com',False)]:
        response=client.post(prefix+'/scans/preview',json={'target':target})
        assert response.json()['allowed'] is allowed
        assert not response.json()['executed']
    assert client.post(prefix+'/assets',json={**asset,'url':'https://example.com'}).status_code == 422
    assert client.post(prefix+'/assets',json=asset).status_code == 409
    assert len(client.get(prefix+'/audit').json()) == 2


def test_real_import_persists_redacted_snapshot_and_history(client):
    prefix=project(client)
    first=client.post(prefix+'/assessments/import',json=zap())
    assert first.status_code == 201, first.text
    detail=client.get('/api/v1/assessments/'+first.json()['id']).json()
    assert detail['content_hash'] == digest(detail['snapshot'])
    assert 'secret' not in str(detail)
    findings=client.get(prefix+'/findings').json()
    assert len(findings)==1
    assert findings[0]['contextual_priority']==53
    assert not findings[0]['synthetic']
    assert not client.get(prefix+'/assets').json()[0]['approved']
    changed=client.post('/api/v1/findings/'+findings[0]['id']+'/remediations',json={'status':'in_progress','owner':'Lab team','note':'token=secret'})
    assert changed.status_code==200 and 'secret' not in changed.json()['note']
    again=client.post(prefix+'/assessments/import',json=zap())
    assert again.status_code==201
    revised=client.get(prefix+'/findings').json()[0]
    assert revised['id']==findings[0]['id'] and revised['first_seen']==findings[0]['first_seen']
    assert revised['status']=='in_progress' and revised['owner']=='Lab team'
    assert len(client.get(prefix+'/assessments').json())==2
    assert client.get('/api/v1/assessments/'+first.json()['id']).json()['snapshot']==detail['snapshot']


def test_import_is_atomic_on_bad_later_site(client):
    prefix=project(client)
    data=zap()
    data['site'].append({'@name':'javascript:alert(1)','alerts':[]})
    assert client.post(prefix+'/assessments/import',json=data).status_code==422
    assert client.get(prefix+'/assessments').json()==[]
    assert client.get(prefix+'/findings').json()==[]
    assert client.get(prefix+'/assets').json()==[]


def test_input_size_and_content_type(client):
    prefix=project(client)
    assert client.post(prefix+'/assessments/import',content='{}').status_code==415
    assert client.post(prefix+'/assessments/import',content='x'*(5*1024*1024+1),headers={'content-type':'application/json'}).status_code==413
    assert client.post(prefix+'/assessments/import',content='{bad',headers={'content-type':'application/json'}).status_code==422


def test_fixture_import_cannot_mix_with_real_evidence(client):
    prefix=project(client)
    assert client.post(prefix+'/assessments/fixture',json={'state':'vulnerable'}).status_code==201
    assert client.post(prefix+'/assessments/import',json=zap()).status_code==409
    assert client.get(prefix+'/findings').json()[0]['synthetic']
    real=project(client,'Real evidence')
    assert client.post(real+'/assessments/import',json=zap()).status_code==201
    assert client.post(real+'/assessments/fixture',json={}).status_code==409


def test_comparison_does_not_claim_fix_from_missing_alert(client):
    prefix=project(client)
    first=client.post(prefix+'/assessments/import',json=zap()).json()
    second=client.post(prefix+'/assessments/import',json=zap([])).json()
    compared=client.post(prefix+'/comparisons',json={'previous_id':first['id'],'current_id':second['id']})
    assert compared.status_code==201, compared.text
    result=compared.json()['result']
    assert result['verification_outcome']=='inconclusive' and len(result['not_observed'])==1
    assert result['same_source_version'] and result['same_sites']
    assert client.get(prefix+'/findings').json()[0]['status']=='new'
    assert len(client.get(prefix+'/comparisons').json())==1
    assert client.post(prefix+'/comparisons',json={'previous_id':second['id'],'current_id':first['id']}).status_code==422
    assert client.post(prefix+'/comparisons',json={'previous_id':first['id'],'current_id':first['id']}).status_code==422


def test_project_isolation(client):
    a=project(client,'A')
    b=project(client,'B')
    first=client.post(a+'/assessments/import',json=zap()).json()
    second=client.post(b+'/assessments/import',json=zap()).json()
    assert client.post(a+'/comparisons',json={'previous_id':first['id'],'current_id':second['id']}).status_code==404
    assert client.get(a+'/findings').json()[0]['id'] != client.get(b+'/findings').json()[0]['id']
    asset=client.get(a+'/assets').json()[0]
    assert client.put(b+'/assets/'+asset['id'],json={'name':'x','url':asset['url']}).status_code==404


def test_remediation_rationale_and_verified_status_protection(client):
    prefix=project(client)
    client.post(prefix+'/assessments/import',json=zap())
    fid=client.get(prefix+'/findings').json()[0]['id']
    endpoint='/api/v1/findings/'+fid+'/remediations'
    for status in ['fixed','regressed','accepted_risk','confirmed','false_positive']:
        assert client.post(endpoint,json={'status':status}).status_code==422
    assert client.post(endpoint,json={'status':'accepted_risk','note':'Documented exception'}).status_code==200


def test_priority_tracks_registered_criticality(client):
    prefix=project(client)
    client.post(prefix+'/assessments/import',json=zap())
    asset=client.get(prefix+'/assets').json()[0]
    body={'name':asset['name'],'url':asset['url'],'criticality':5}
    assert client.put(prefix+'/assets/'+asset['id'],json=body).status_code==200
    assert client.get(prefix+'/findings').json()[0]['contextual_priority']==59
    assert client.put(prefix+'/assets/'+asset['id'],json={**body,'url':'http://localhost:3001'}).status_code==409
    client.post(prefix+'/assessments/import',json=zap())
    assert client.get(prefix+'/findings').json()[0]['contextual_priority']==59


def test_report_export_and_changed_scanner_limitations(client):
    prefix=project(client)
    first=client.post(prefix+'/assessments/import',json=zap()).json()
    data=copy.deepcopy(zap())
    data['@version']='different'
    second=client.post(prefix+'/assessments/import',json=data).json()
    comparison=client.post(prefix+'/comparisons',json={'previous_id':first['id'],'current_id':second['id']}).json()
    assert not comparison['result']['same_source_version']
    assert len(comparison['result']['still_present'])==1
    response=client.get(prefix+'/report')
    assert response.status_code==200
    assert 'attachment' in response.headers['content-disposition']
    assert response.json()['schema']=='aegislab.api-report.v1'
    assert response.json()['limitations']
