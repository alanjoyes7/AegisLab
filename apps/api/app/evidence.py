"""Pure normalization, redaction and scope checks. This module makes no requests."""
import hashlib
import html
import json
import re
from urllib.parse import urlsplit, urlunsplit

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "juice-shop", "webgoat", "dvwa"}
BASELINES = {"critical": 85, "high": 65, "medium": 40, "low": 15, "info": 0}


def redact(value):
    value = str(value)
    value = re.sub(r'(?im)((?:authorization|proxy-authorization|cookie|set-cookie)\s*[:=]\s*)[^\r\n]+', r'\1[REDACTED]', value)
    value = re.sub(r'''(?i)((?:password|passwd|token|api[_-]?key|secret|session(?:id)?)\s*["']?\s*[:=]\s*)(["'])(.*?)\2''', r'\1"[REDACTED]"', value)
    value = re.sub(r'''(?i)((?:password|passwd|token|api[_-]?key|secret|session(?:id)?)\s*["']?\s*[:=]\s*)[^\s"'&,;}<]+''', r'\1[REDACTED]', value)
    value = re.sub(r'\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b', '[REDACTED JWT]', value)
    return re.sub(r'[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}', '[REDACTED EMAIL]', value, flags=re.I)


def plain(value):
    return redact(html.unescape(re.sub(r'<[^>]*>', ' ', str(value or '')))).strip()[:20000]


def canonical_url(value, *, scope=False):
    if not isinstance(value, str) or len(value) > 2048 or re.search(r'[\x00-\x20\\]', value):
        raise ValueError('Invalid HTTP(S) URL')
    u = urlsplit(value)
    if u.scheme not in ('http', 'https') or not u.hostname or u.username or u.password:
        raise ValueError('Use an HTTP(S) URL without credentials')
    if scope and (u.query or u.fragment or '%' in u.path or any(p in ('.', '..') for p in u.path.split('/'))):
        raise ValueError('Scope URLs cannot contain encoded paths, traversal, queries or fragments')
    host = u.hostname.lower()
    if ':' in host:
        host = f'[{host}]'
    port = u.port  # rejects invalid ports
    netloc = host if port is None or (u.scheme, port) in [('http', 80), ('https', 443)] else f'{host}:{port}'
    return urlunsplit((u.scheme, netloc, u.path or '/', '', ''))


def origin(value):
    u = urlsplit(canonical_url(value))
    return f'{u.scheme}://{u.netloc}'


def boundary(path, base):
    return path == base or path.startswith(base.rstrip('/') + '/')


def scope_preview(target, assets):
    target = canonical_url(target, scope=True)
    u = urlsplit(target)
    if u.hostname not in LOCAL_HOSTS:
        return {'allowed': False, 'reason': 'External live testing is disabled; evidence imports are allowed.', 'executed': False}
    for asset in assets:
        base = urlsplit(asset.url)
        if asset.approved and origin(target) == origin(asset.url) and boundary(u.path, base.path or '/') and not any(boundary(u.path, p) for p in asset.exclusions):
            return {'allowed': True, 'reason': 'Matches stored local scope only. DNS and redirects have not been checked; live execution remains disabled.', 'executed': False}
    return {'allowed': False, 'reason': 'No approved origin, port and path match, or path excluded.', 'executed': False}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode()).hexdigest()


def normalize_zap(report):
    if not isinstance(report, dict) or not isinstance(report.get('site'), list) or not report['site']:
        raise ValueError('Expected a ZAP JSON report with a nonempty site array')
    source = 'OWASP ZAP ' + plain(report.get('@version', 'unknown'))[:60]
    observations = {}
    sites = set()
    instance_count = 0
    for site in report['site']:
        if not isinstance(site, dict) or not isinstance(site.get('alerts'), list):
            raise ValueError('Each site must have an alerts array')
        site_origin = origin(site.get('@name'))
        sites.add(site_origin)
        for alert in site['alerts']:
            if not isinstance(alert, dict) or not alert.get('pluginid') or not alert.get('name'):
                raise ValueError('Each alert must have pluginid and name')
            if str(alert.get('riskcode')) not in ('0', '1', '2', '3'):
                raise ValueError('ZAP riskcode must be 0–3')
            if str(alert.get('confidence', 0)) not in ('0', '1', '2', '3', '4'):
                raise ValueError('ZAP confidence must be 0–4')
            instances = alert.get('instances', [])
            if not isinstance(instances, list):
                raise ValueError('Alert instances must be an array')
            for instance in instances or [{'uri': site_origin}]:
                instance_count += 1
                if instance_count > 10000:
                    raise ValueError('Limit is 10,000 observation instances')
                if not isinstance(instance, dict):
                    raise ValueError('Each instance must be an object')
                endpoint = canonical_url(instance.get('uri', site_origin))
                if origin(endpoint) != site_origin:
                    raise ValueError('Alert endpoint must match its site origin')
                check = str(alert['pluginid'])
                if len(check) > 100:
                    raise ValueError('Check identifier too long')
                fingerprint = digest([site_origin, endpoint, check])
                observations[fingerprint] = dict(fingerprint=fingerprint, asset=site_origin, endpoint=endpoint, check_id=check,
                    title=plain(alert['name']), description=plain(alert.get('desc')), evidence=plain(instance.get('evidence') or alert.get('otherinfo') or 'No evidence supplied'),
                    solution=plain(alert.get('solution')), severity=['info', 'low', 'medium', 'high'][int(alert['riskcode'])], confidence=int(alert.get('confidence', 0))/4)
    return {'source': source, 'sites': sorted(sites), 'observations': list(observations.values())}


def priority(severity, criticality, confidence):
    # Match JavaScript's nonnegative round behavior rather than Python banker's round.
    return min(100, int(BASELINES[severity] + 3 * criticality + 5 * confidence + .5))
