import pytest
from app.evidence import canonical_url, normalize_zap, priority, redact


def zap(alerts=None, host='http://localhost:3000'):
    if alerts is None:
        alerts = [{'pluginid':'10038', 'name':'CSP missing', 'riskcode':'2', 'confidence':'3', 'desc':'<p>Missing header</p>', 'solution':'Set CSP', 'instances':[{'uri':host+'/login', 'evidence':'Authorization: Bearer secret\nCookie: session=secret'}]}]
    return {'@version':'2.16.0', 'site':[{'@name':host, 'alerts':alerts}]}


@pytest.mark.parametrize('url', ['file:///etc/passwd', 'http://user:pass@localhost', 'http://localhost:bad', 'http://localhost/../admin', 'http://localhost/%61dmin', 'http://localhost/secret?token=abc', 'http://localhost/#x', 'http://localhost\\@evil.test', 'http://localhost/\nadmin'])
def test_scope_urls_reject_ambiguous_forms(url):
    with pytest.raises(ValueError):
        canonical_url(url, scope=True)


def test_normalization_redaction_and_priority():
    snapshot = normalize_zap(zap())
    observation = snapshot['observations'][0]
    assert observation['confidence'] == .75
    assert observation['severity'] == 'medium'
    assert observation['description'] == 'Missing header'
    assert 'secret' not in observation['evidence']
    assert priority('medium', 3, .75) == 53
    assert priority('critical', 5, 1) == 100
    assert 'cvss' not in observation


def test_redaction_quoted_secrets():
    text = redact('password="multiple secret words" token=abc\nAuthorization: Bearer secret\nuser@example.com')
    assert 'multiple' not in text and 'abc' not in text and 'Bearer secret' not in text and 'user@example.com' not in text


@pytest.mark.parametrize('report', [None, {}, {'site':[]}, {'site':[None]}, zap([{'pluginid':'1', 'name':'invalid', 'riskcode':'9'}]), zap([{'pluginid':'1', 'name':'invalid', 'riskcode':'1', 'instances':[None]}])])
def test_malformed_report(report):
    with pytest.raises((ValueError, TypeError)):
        normalize_zap(report)


def test_cross_origin_report_rejected():
    data = zap()
    data['site'][0]['alerts'][0]['instances'][0]['uri'] = 'https://other.example/path'
    with pytest.raises(ValueError):
        normalize_zap(data)


def test_query_removed_and_duplicate_instances_collapsed():
    data = zap()
    instances = data['site'][0]['alerts'][0]['instances']
    instances.append({'uri':'http://localhost:3000/login?token=secret', 'evidence':'second observation'})
    assert len(normalize_zap(data)['observations']) == 1


def test_confidence_is_not_clamped_before_normalization():
    for code in range(5):
        data=zap()
        data['site'][0]['alerts'][0]['confidence']=str(code)
        assert normalize_zap(data)['observations'][0]['confidence'] == code / 4
