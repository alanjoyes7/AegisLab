"""Local persistent evidence workflow. No endpoint executes a scanner."""
import json
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from .core import get_db
from .models import Project
from .assessment_models import Asset, Assessment, Finding, AuditEvent, Comparison, now
from .evidence import LOCAL_HOSTS, canonical_url, digest, normalize_zap, plain, priority, redact, scope_preview

router = APIRouter(prefix="/api/v1")
DB = Annotated[Session, Depends(get_db)]


def record(db, model, identifier):
    row = db.get(model, identifier)
    if row is None:
        raise HTTPException(404, f'{model.__name__} not found')
    return row


def columns(row, omit=()):
    return {c.name: getattr(row, c.name) for c in row.__table__.columns if c.name not in omit}


def audit(db, project_id, action, detail):
    db.add(AuditEvent(project_id=project_id, action=action, detail=redact(detail)))


def commit(db):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Conflicting update; reload the project before retrying') from None


class AssetInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(min_length=1, max_length=100)
    url: str = Field(max_length=2048)
    criticality: int = Field(default=3, ge=1, le=5)
    approved: bool = False
    exclusions: list[str] = Field(default_factory=list, max_length=100)

    @model_validator(mode='after')
    def validate_scope(self):
        self.url = canonical_url(self.url, scope=True)
        if self.approved and urlsplit(self.url).hostname not in LOCAL_HOSTS:
            raise ValueError('Only local lab assets may be approved. External URLs are evidence-only.')
        if any(not p.startswith('/') or '%' in p or '?' in p or '#' in p or '\\' in p or any(s in ('.', '..') for s in p.split('/')) or len(p) > 2048 for p in self.exclusions):
            raise ValueError('Exclusions must be absolute paths without encoding, traversal, query or fragment')
        self.name = self.name.strip()
        if not self.name:
            raise ValueError('Asset name cannot be blank')
        return self


@router.get('/projects/{project_id}/assets')
def assets(project_id: UUID, db: DB):
    record(db, Project, project_id)
    return [columns(a) for a in db.scalars(select(Asset).where(Asset.project_id == project_id))]


@router.post('/projects/{project_id}/assets', status_code=201)
def add_asset(project_id: UUID, body: AssetInput, db: DB):
    record(db, Project, project_id)
    asset = Asset(project_id=project_id, **body.model_dump())
    db.add(asset)
    audit(db, project_id, 'asset_created', body.url)
    commit(db)
    return columns(asset)


@router.put('/projects/{project_id}/assets/{asset_id}')
def update_asset(project_id: UUID, asset_id: UUID, body: AssetInput, db: DB):
    asset = record(db, Asset, asset_id)
    if asset.project_id != project_id:
        raise HTTPException(404, 'Asset not found in project')
    # Keep a finding's identity and origin immutable; register a new asset instead.
    if body.url != asset.url:
        raise HTTPException(409, 'Asset URL is immutable; register a new asset for another URL')
    for key, value in body.model_dump().items():
        setattr(asset, key, value)
    audit(db, project_id, 'asset_updated', body.url)
    commit(db)
    return columns(asset)


class PreviewInput(BaseModel):
    target: str = Field(max_length=2048)


@router.post('/projects/{project_id}/scans/preview')
def preview(project_id: UUID, body: PreviewInput, db: DB):
    record(db, Project, project_id)
    try:
        return scope_preview(body.target, db.scalars(select(Asset).where(Asset.project_id == project_id)).all())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


def import_snapshot(db, project_id, snapshot, synthetic=False):
    # Serialize imports for a project on PostgreSQL. No findings or audit events
    # become visible until the entire normalized snapshot commits successfully.
    project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
    if project is None:
        raise HTTPException(404, 'Project not found')
    previous = db.scalar(select(Assessment).where(Assessment.project_id == project_id))
    if previous is not None and previous.synthetic != synthetic:
        raise HTTPException(409, 'Keep synthetic fixtures and real evidence in separate projects')
    snapshot = {**snapshot, 'synthetic': synthetic}
    assessment = Assessment(project_id=project_id, source=snapshot['source'], synthetic=synthetic,
        status='fixture_replayed' if synthetic else 'imported', content_hash=digest(snapshot), snapshot=snapshot,
        observation_count=len(snapshot['observations']))
    db.add(assessment)
    db.flush()
    asset_map = {}
    for url in snapshot['sites']:
        canonical = canonical_url(url)
        asset = db.scalar(select(Asset).where(Asset.project_id == project_id, Asset.url == canonical))
        if asset is None:
            asset = Asset(project_id=project_id, url=canonical, name=urlsplit(url).hostname, approved=False)
            db.add(asset)
            db.flush()
        asset_map[url] = asset
    for observation in snapshot['observations']:
        finding = db.scalar(select(Finding).where(Finding.project_id == project_id, Finding.fingerprint == observation['fingerprint']))
        if finding is None:
            finding = Finding(project_id=project_id, asset_id=asset_map[observation['asset']].id)
            db.add(finding)
        for key, value in observation.items():
            if key != 'asset':
                setattr(finding, key, value)
        finding.assessment_id = assessment.id
        finding.last_seen = now()
    audit(db, project_id, 'fixture_replayed' if synthetic else 'report_imported', f'{assessment.observation_count} normalized observations; snapshot SHA-256 {assessment.content_hash}')
    commit(db)
    return columns(assessment, ('snapshot',))


@router.post('/projects/{project_id}/assessments/import', status_code=201)
async def import_zap(project_id: UUID, request: Request, db: DB):
    if request.headers.get('content-type', '').split(';')[0].strip() != 'application/json':
        raise HTTPException(415, 'Send the ZAP report as application/json')
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 5 * 1024 * 1024:
            raise HTTPException(413, 'Report limit is 5 MB')
    try:
        report = json.loads(raw)
        snapshot = normalize_zap(report)
    except (ValueError, TypeError, KeyError, RecursionError):
        raise HTTPException(422, 'Invalid ZAP report: use a Traditional JSON report with valid sites, alerts and same-origin instances') from None
    return import_snapshot(db, project_id, snapshot)


class FixtureInput(BaseModel):
    state: Literal['vulnerable', 'patched'] = 'vulnerable'


@router.post('/projects/{project_id}/assessments/fixture', status_code=201)
def fixture(project_id: UUID, body: FixtureInput, db: DB):
    alerts = [] if body.state == 'patched' else [{'pluginid': '10038', 'name': 'Content Security Policy header missing', 'riskcode': '2', 'confidence': '3', 'desc': 'Synthetic missing-header observation. No request was sent.', 'solution': 'Define a Content-Security-Policy header.', 'instances': [{'uri': 'http://localhost:3000/', 'evidence': '[SYNTHETIC] HTTP/1.1 200 OK; CSP absent'}]}]
    snapshot = normalize_zap({'@version': 'fixture-v1', 'site': [{'@name': 'http://localhost:3000', 'alerts': alerts}]})
    snapshot['source'] = 'AegisLab synthetic fixture v1'
    return import_snapshot(db, project_id, snapshot, synthetic=True)


@router.get('/projects/{project_id}/assessments')
def history(project_id: UUID, db: DB):
    record(db, Project, project_id)
    return [columns(s, ('snapshot',)) for s in db.scalars(select(Assessment).where(Assessment.project_id == project_id).order_by(Assessment.created_at.desc()))]


@router.get('/assessments/{assessment_id}')
def assessment_detail(assessment_id: UUID, db: DB):
    return columns(record(db, Assessment, assessment_id))


def finding_view(db, finding):
    asset = record(db, Asset, finding.asset_id)
    assessment = record(db, Assessment, finding.assessment_id)
    return {**columns(finding), 'asset': asset.url, 'criticality': asset.criticality,
        'source': assessment.source, 'synthetic': assessment.synthetic,
        'contextual_priority': priority(finding.severity, asset.criticality, finding.confidence),
        'priority_formula': 'v1: min(100, round(severity baseline + 3 × criticality + 5 × confidence)); not CVSS'}


@router.get('/projects/{project_id}/findings')
def findings(project_id: UUID, db: DB):
    record(db, Project, project_id)
    rows = [finding_view(db, f) for f in db.scalars(select(Finding).where(Finding.project_id == project_id))]
    return sorted(rows, key=lambda r: r['contextual_priority'], reverse=True)


@router.get('/findings/{finding_id}')
def finding_detail(finding_id: UUID, db: DB):
    return finding_view(db, record(db, Finding, finding_id))


class RemediationInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    status: Literal['new', 'confirmed', 'in_progress', 'accepted_risk', 'false_positive', 'inconclusive']
    owner: str = Field(default='', max_length=100)
    note: str = Field(default='', max_length=4000)

    @model_validator(mode='after')
    def rationale(self):
        if self.status in ('confirmed', 'accepted_risk', 'false_positive') and not self.note.strip():
            raise ValueError('Record the validation evidence or rationale for this decision')
        return self


@router.post('/findings/{finding_id}/remediations')
def remediate(finding_id: UUID, body: RemediationInput, db: DB):
    finding = record(db, Finding, finding_id)
    finding.status, finding.owner, finding.note = body.status, plain(body.owner), redact(body.note)
    audit(db, finding.project_id, 'remediation_updated', f'{finding.id}: {body.status}')
    commit(db)
    return finding_view(db, finding)


class CompareInput(BaseModel):
    previous_id: UUID
    current_id: UUID


@router.post('/projects/{project_id}/comparisons', status_code=201)
def compare(project_id: UUID, body: CompareInput, db: DB):
    previous = record(db, Assessment, body.previous_id)
    current = record(db, Assessment, body.current_id)
    if previous.project_id != project_id or current.project_id != project_id:
        raise HTTPException(404, 'Both assessments must belong to this project')
    if previous.id == current.id or previous.created_at >= current.created_at:
        raise HTTPException(422, 'Choose two distinct assessments in chronological order')
    before = {f['fingerprint']: f for f in previous.snapshot['observations']}
    after = {f['fingerprint']: f for f in current.snapshot['observations']}
    result = {'same_source_version': previous.source == current.source, 'same_sites': previous.snapshot['sites'] == current.snapshot['sites'],
        'still_present': [after[k] for k in sorted(before.keys() & after.keys())],
        'new_observations': [after[k] for k in sorted(after.keys() - before.keys())],
        'not_observed': [before[k] for k in sorted(before.keys() - after.keys())],
        'verification_outcome': 'inconclusive', 'synthetic': current.synthetic,
        'limitation': 'ZAP report absence does not establish equivalent coverage or a verified fix. No lifecycle states were closed.'}
    comparison = Comparison(project_id=project_id, previous_id=previous.id, current_id=current.id, result=result)
    db.add(comparison)
    audit(db, project_id, 'assessments_compared', f'{previous.id} → {current.id}; coverage unverified')
    commit(db)
    return columns(comparison)


@router.get('/projects/{project_id}/comparisons')
def comparisons(project_id: UUID, db: DB):
    record(db, Project, project_id)
    return [columns(c) for c in db.scalars(select(Comparison).where(Comparison.project_id == project_id).order_by(Comparison.created_at.desc()))]


@router.get('/projects/{project_id}/audit')
def events(project_id: UUID, db: DB):
    record(db, Project, project_id)
    return [columns(a) for a in db.scalars(select(AuditEvent).where(AuditEvent.project_id == project_id).order_by(AuditEvent.created_at.desc()))]


@router.get('/projects/{project_id}/report')
def report(project_id: UUID, db: DB):
    from fastapi.encoders import jsonable_encoder
    content = {'schema': 'aegislab.api-report.v1', 'project': columns(record(db, Project, project_id)), 'generated_at': now(),
        'assets': assets(project_id, db), 'assessments': history(project_id, db), 'findings': findings(project_id, db),
        'comparisons': comparisons(project_id, db), 'audit': events(project_id, db),
        'limitations': ['No live scanner execution.', 'Evidence snapshots are redacted, not original raw reports.', 'Pattern redaction requires review before sharing.', 'No verified closure from alert absence.', 'Shared-asset relationships do not establish exploitability.']}
    return JSONResponse(jsonable_encoder(content), headers={'Content-Disposition': 'attachment; filename="aegislab-report.json"', 'Cache-Control': 'no-store'})
