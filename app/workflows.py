"""Bounded, local-first research workflow runner.

Only existing project entities may be used. No authentication probing, broad
username enumeration, or arbitrary URL inputs. Runs are persisted; execution is
in-process and intentionally single-worker (a separate queue is a later phase).
Graph writes require a separately authenticated approval request with a version check.
"""
from __future__ import annotations

import asyncio
from collections import defaultdict, deque
from datetime import datetime, timezone
import time
import uuid
from contextvars import ContextVar

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from . import providers, research_chains
from .contact_intel import inspect_email, inspect_phone
from .models import Project, Node, Edge, TransformRun, AuditEvent, WorkflowRun
from .schemas import NodeData, EdgeData
from .social_intel import inspect_username
from . import job_queue, job_authorization

WORKER_LEASE = ContextVar("atlas_worker_lease", default=None)

class LeaseLost(RuntimeError):
    pass


class AuthorizationLost(RuntimeError):
    pass


def _authorized(db, run):
    if job_authorization.editor_permitted(db, run.project_id, run.actor_user_id):
        return
    if run.status in ('queued', 'running'):
        run.status = 'cancelled'
        run.cancel_requested = True
        run.updated_at = datetime.now(timezone.utc)
        job_authorization.audit_stopped(db, run.project_id, 'workflow')
        db.commit()
    raise AuthorizationLost('Research initiator no longer has editor permission')

TEMPLATES = {
    'domain-footprint': {'label': 'Domain footprint', 'type': 'Domain',
                         'steps': ('rdap', 'dns_ns', 'dns_mx', 'ct'),
                         'description': 'Public registration, nameserver, mail and certificate records.'},
    'domain-infrastructure-chain': {'label': 'Domain → IP → ASN / Threat', 'type': 'Domain',
                                   'steps': ('dns_a', 'dns_aaaa', 'ip_routing', 'ip_otx', 'ip_abuseipdb'),
                                   'description': ('Resolve up to 2 public IPs per domain, then review routing, '
                                                   'OTX mentions, and AbuseIPDB reports. Read-only; OTX and '
                                                   'AbuseIPDB require server-side free keys. No attribution.')},
    'username-profiles': {'label': 'Public developer profiles', 'type': 'Username',
                          'steps': ('github', 'gitlab'),
                          'description': 'Exact public username observations; no identity attribution.'},
    'email-infrastructure': {'label': 'Email infrastructure', 'type': 'Email',
                             'steps': ('email',),
                             'description': 'Email structure and public MX records, not mailbox existence.'},
    'phone-metadata': {'label': 'Phone numbering metadata', 'type': 'Phone',
                       'steps': ('phone',),
                       'description': 'Offline numbering-plan information; not subscriber or location discovery.'},
}
MAX_ENTITIES = 4
MAX_FINDINGS = 80
MAX_ATTEMPTS = 3
PROVIDER_REQUESTS_PER_MINUTE = 10
# In-process state: useful for a local single-operator instance, not a distributed queue.
TASKS: dict[str, asyncio.Task] = {}
CANCEL_EVENTS: dict[str, asyncio.Event] = {}
PROVIDER_LOCKS: dict[str, asyncio.Semaphore] = defaultdict(lambda: asyncio.Semaphore(1))
PROVIDER_TIMES: dict[str, deque] = defaultdict(deque)
RUN_LIMIT = asyncio.Semaphore(2)


def utcstamp():
    return datetime.now(timezone.utc).isoformat()


def catalog():
    return [{"id": key, "label": data['label'], "entityType": data['type'],
             "steps": list(data['steps']), "description": data['description']} for key, data in TEMPLATES.items()]


def workflow_dict(run: WorkflowRun, *, details: bool = False):
    data = {'id': run.id, 'projectId': run.project_id, 'template': run.template,
            'status': run.status, 'inputs': run.inputs,
            'totalSteps': (len(run.steps) if run.status not in ('queued', 'running')
                           and run.template == 'domain-infrastructure-chain'
                           else len(run.inputs) * (2 + 3 * research_chains.MAX_PUBLIC_ADDRESSES)
                           if run.template == 'domain-infrastructure-chain'
                           else len(run.inputs) * len(TEMPLATES[run.template]['steps'])),
            'stepCount': len(run.steps), 'findingCount': len(run.findings),
            'approvedCount': run.approved_count, 'maxRetries': run.max_retries,
            'cancelRequested': run.cancel_requested,
            'createdAt': run.created_at.isoformat() if run.created_at else None,
            'updatedAt': run.updated_at.isoformat() if run.updated_at else None}
    if details:
        data.update(steps=run.steps, findings=run.findings, errors=run.errors)
    return data


def ensure_inputs(project: Project, template: str, entity_ids: list[str]):
    if template not in TEMPLATES:
        raise HTTPException(422, 'Unknown workflow template')
    if not 1 <= len(entity_ids) <= MAX_ENTITIES or len(entity_ids) != len(set(entity_ids)):
        raise HTTPException(422, 'Choose 1–4 distinct entities')
    lookup = {n.id: n for n in project.nodes}
    result = []
    for entity_id in entity_ids:
        node = lookup.get(entity_id)
        if not node:
            raise HTTPException(422, 'Entity not found in this project')
        if node.type != TEMPLATES[template]['type']:
            raise HTTPException(422, f"{template} requires {TEMPLATES[template]['type']} entities")
        if template == 'domain-infrastructure-chain':
            providers.domain_name(node.label)  # Reject URLs, private hostnames and malformed input.
        result.append({'id': node.id, 'label': node.label, 'type': node.type})
    return result


def _dns_findings(domain: str, record: str, response: dict):
    if response.get('Status') != 0:
        return []
    out = []
    for entry in (response.get('Answer') or [])[:20]:
        kind = int(entry.get('type', 0))
        data = str(entry.get('data') or '').strip()
        if record == 'NS' and kind == 2:
            try:
                label = providers.domain_name(data)
            except HTTPException:
                continue
            out.append(providers.finding('Domain', label, 'DNS NS record',
                         f'https://dns.google/resolve?name={domain}&type=NS',
                         f'Public DNS NS record for {domain}',
                         'Nameserver observation, not proof of ownership.'))
        if record == 'MX' and kind == 15:
            parts = data.split()
            if len(parts) != 2 or not parts[0].isdigit():
                continue
            try:
                label = providers.domain_name(parts[1])
            except HTTPException:
                continue
            out.append(providers.finding('Domain', label, 'DNS MX record',
                         f'https://dns.google/resolve?name={domain}&type=MX',
                         f'Public DNS MX record for {domain} (priority {parts[0]})',
                         'Mail infrastructure for the domain, not proof of individual mailbox existence.'))
    return out[:16]


async def execute_step(step: str, label: str) -> dict:
    if step in ('dns_a', 'dns_aaaa', 'ip_routing', 'ip_otx', 'ip_abuseipdb'):
        return await research_chains.execute(step, label)
    if step == 'rdap':
        return await providers.rdap(label)
    if step == 'ct':
        return await providers.certificate_transparency(label)
    if step.startswith('dns_'):
        record = step.split('_', 1)[1].upper()
        result = await providers.dns_lookup(label, record)
        return {'provider': f'DNS {record}', 'findings': _dns_findings(label, record, result)}
    if step in ('github', 'gitlab'):
        return await inspect_username(label, step)
    if step == 'email':
        return await inspect_email(label)
    if step == 'phone':
        return inspect_phone(label)
    raise HTTPException(422, 'Unsupported transform')


def _write_state(factory, run_id: str, **changes):
    with factory() as db:
        run = db.get(WorkflowRun, run_id)
        if not run:
            return None
        _authorized(db, run)
        lease = WORKER_LEASE.get()
        if lease is not None and not job_queue.owned(db, target_id=run_id, kind='workflow', token=lease):
            raise LeaseLost('Background job lease no longer held')
        for name, value in changes.items():
            setattr(run, name, value)
        run.updated_at = datetime.now(timezone.utc)
        db.commit()
        return bool(run.cancel_requested)


def _read_run(factory, run_id: str):
    with factory() as db:
        run = db.get(WorkflowRun, run_id)
        if not run:
            return None
        _authorized(db, run)
        return workflow_dict(run, details=True)


async def _execute_run(run_id: str, factory, stop: asyncio.Event):
    """Persist each stage; chain downstream checks only from validated public DNS."""
    try:
        async with RUN_LIMIT:
            data = _read_run(factory, run_id)
            if not data:
                return
            if data['cancelRequested']:
                _write_state(factory, run_id, status='cancelled')
                return
            _write_state(factory, run_id, status='running')
            template = TEMPLATES[data['template']]
            chained = data['template'] == 'domain-infrastructure-chain'
            steps, findings, errors = [], [], []
            seen: set[tuple] = set()
            for entry in data['inputs']:
                # Never resolve an attacker-supplied IP directly: the only permitted
                # downstream targets are globally routable addresses returned by DNS.
                addresses: list[str] = []
                for step in template['steps']:
                    targets = addresses if chained and step in research_chains.IP_STEPS else [entry['label']]
                    if not targets:
                        steps.append({'entityId': entry['id'], 'subject': entry['label'],
                                      'provider': step, 'status': 'skipped_no_public_ip',
                                      'attempts': 0, 'findings': 0})
                        _write_state(factory, run_id, steps=list(steps), findings=list(findings), errors=list(errors))
                        continue
                    for target in targets:
                        # Revalidate before each outbound provider request, not just at enqueue.
                        with factory() as check_db:
                            check_run = check_db.get(WorkflowRun, run_id)
                            if check_run is None:
                                return
                            _authorized(check_db, check_run)
                        if stop.is_set():
                            _write_state(factory, run_id, status='cancelled', steps=steps,
                                         findings=findings, errors=errors)
                            return
                        record = {'entityId': entry['id'], 'subject': target,
                                  'provider': step, 'status': 'running', 'attempts': 0,
                                  'findings': 0}
                        steps.append(record)
                        provider_key = 'dns' if step.startswith('dns_') else step
                        async with PROVIDER_LOCKS[provider_key]:
                            queue = PROVIDER_TIMES[provider_key]
                            now = time.monotonic()
                            while queue and queue[0] < now - 60:
                                queue.popleft()
                            for attempt in range(1, data['maxRetries'] + 2):
                                if stop.is_set():
                                    break
                                now = time.monotonic()
                                while queue and queue[0] < now - 60:
                                    queue.popleft()
                                if len(queue) >= PROVIDER_REQUESTS_PER_MINUTE:
                                    record['status'] = 'rate_limited'
                                    errors.append({'step': step, 'entityId': entry['id'],
                                                   'message': 'Local provider request budget exhausted'})
                                    break
                                record['attempts'] = attempt
                                queue.append(now)
                                try:
                                    result = await execute_step(step, target)
                                    count = 0
                                    for raw in (result.get('findings') or [])[:30]:
                                        if len(findings) >= MAX_FINDINGS:
                                            break
                                        node = NodeData(type=raw.get('type', 'Document'),
                                                        label=raw.get('label', ''), id=str(uuid.uuid4()))
                                        if chained and step.startswith('dns_'):
                                            addr = research_chains.public_ip(node.label)
                                            if node.type != 'IP Address' or addr is None:
                                                continue
                                            if addr not in addresses:
                                                if len(addresses) >= research_chains.MAX_PUBLIC_ADDRESSES:
                                                    continue
                                                addresses.append(addr)
                                        parent_key = 'ip:' + target if chained and step in research_chains.IP_STEPS else ''
                                        relation = str(raw.get('relation') or 'observed')[:130]
                                        source_url = str(raw.get('sourceUrl') or '')[:1000]
                                        fingerprint = (entry['id'], parent_key, node.type,
                                                       node.label.casefold(), relation, source_url)
                                        if fingerprint in seen:
                                            continue
                                        seen.add(fingerprint)
                                        confidence = str(raw.get('confidence') or 'Unverified')
                                        if confidence not in ('Documented', 'Probable', 'Unverified'):
                                            confidence = 'Unverified'
                                        findings.append({'entityId': entry['id'], 'type': node.type,
                                                         'label': node.label, 'relation': relation,
                                                         'sourceUrl': source_url,
                                                         'citation': str(raw.get('citation') or '')[:600],
                                                         'notes': str(raw.get('notes') or '')[:4000],
                                                         'externalId': str(raw.get('externalId') or '')[:80],
                                                         'provider': str(result.get('provider') or step)[:60],
                                                         'observedAt': utcstamp(),
                                                         'confidence': confidence,
                                                         'parentKey': parent_key})
                                        count += 1
                                    record['status'] = 'completed'
                                    record['findings'] = count
                                    break
                                except HTTPException as exc:
                                    transient = exc.status_code in (429, 502, 503, 504)
                                    if transient and attempt <= data['maxRetries'] and not stop.is_set():
                                        await asyncio.sleep(0.2 * (2 ** (attempt - 1)))
                                        continue
                                    record['status'] = 'failed'
                                    errors.append({'step': step, 'entityId': entry['id'],
                                                   'message': f'Provider returned HTTP {exc.status_code}'})
                                    break
                                except Exception:
                                    record['status'] = 'failed'
                                    errors.append({'step': step, 'entityId': entry['id'],
                                                   'message': 'Provider error; no finding inferred'})
                                    break
                        _write_state(factory, run_id, steps=list(steps), findings=list(findings),
                                     errors=list(errors))
            status = ('cancelled' if stop.is_set() else 'awaiting_review' if findings
                      else 'failed' if errors else 'completed')
            _write_state(factory, run_id, status=status, steps=steps, findings=findings, errors=errors)
    except (LeaseLost, AuthorizationLost):
        return  # A reclaimed worker must not modify a run it no longer owns.
    except asyncio.CancelledError:
        try:
            _write_state(factory, run_id, status='cancelled')
        except (LeaseLost, AuthorizationLost):
            pass
    finally:
        TASKS.pop(run_id, None)
        CANCEL_EVENTS.pop(run_id, None)


def schedule_run(run_id: str, factory):
    stop = asyncio.Event()
    CANCEL_EVENTS[run_id] = stop
    task = asyncio.create_task(_execute_run(run_id, factory, stop))
    TASKS[run_id] = task


def cancel_run(run: WorkflowRun):
    if run.status not in ('queued', 'running'):
        raise HTTPException(409, 'Workflow is no longer active')
    run.cancel_requested = True
    if not (job_queue.external_mode() and run.status == 'running'):
        run.status = 'cancelled'
    stop = CANCEL_EVENTS.get(run.id)
    if stop:
        stop.set()
        task = TASKS.get(run.id)
        if task:
            task.cancel()
    else:
        run.status = 'cancelled'
    return True


def approve_run(run: WorkflowRun, project: Project, indices: list[int], version: int, db):
    if run.status != 'awaiting_review':
        raise HTTPException(409, 'This workflow is not awaiting review')
    if project.version != version:
        raise HTTPException(409, 'Project changed since review started. Reload before approving findings.')
    if (len(indices) != len(set(indices)) or len(indices) > MAX_FINDINGS
            or any(x < 0 or x >= len(run.findings) for x in indices)):
        raise HTTPException(422, 'Invalid finding selection')
    selected = [run.findings[i] for i in indices]
    # For chained research an analyst must explicitly approve the DNS parent
    # before any IP->ASN/threat connection. Never create a disconnected or
    # misleading domain->threat direct edge as a shortcut.
    selected_ips = {
        (f['entityId'], f['label']) for f in selected
        if not f.get('parentKey') and f['type'] == 'IP Address'
        and f['relation'].startswith('public DNS ')
    }
    for finding in selected:
        parent_key = finding.get('parentKey', '')
        if parent_key:
            if not parent_key.startswith('ip:') or (
                    finding['entityId'], parent_key[3:]) not in selected_ips:
                raise HTTPException(422, 'Select the source DNS IP finding before its dependent findings')
    # Process explicit parents first even if submitted indices are out of order.
    selected.sort(key=lambda f: bool(f.get('parentKey')))
    sources = {n.id: n for n in project.nodes}
    existing = {(e.source, e.target, e.label, e.url) for e in project.edges}
    resolved_ips: dict[tuple[str, str], Node] = {}
    new_nodes = 0
    imported = 0
    for f in selected:
        root = sources.get(f['entityId'])
        if not root:
            raise HTTPException(409, 'Source entity was removed from the investigation')
        parent_key = f.get('parentKey', '')
        parent = resolved_ips.get((root.id, parent_key[3:])) if parent_key else root
        if parent is None:
            raise HTTPException(422, 'Dependent IP finding is missing from selection')
        ext = f.get('externalId') or ''
        node = next((n for n in project.nodes if ext and n.external_id == ext
                     and n.type == f['type']), None)
        if node is None:
            node = next((n for n in project.nodes if n.type == f['type']
                         and n.label.casefold() == f['label'].casefold()), None)
        if node is None:
            if len(project.nodes) >= 2000:
                raise HTTPException(422, 'Graph node limit reached')
            node = Node(project_id=project.id, id=str(uuid.uuid4()),
                        ordinal=len(project.nodes), type=f['type'], label=f['label'],
                        x=min(parent.x + 175 + (new_nodes % 4) * 30, 49999),
                        y=min(parent.y + (new_nodes % 5 - 2) * 70, 49999),
                        description='', citation=f.get('citation', ''), url=f.get('sourceUrl', ''),
                        external_id=ext)
            project.nodes.append(node)
            new_nodes += 1
        if not parent_key and (root.id, f['label']) in selected_ips:
            resolved_ips[(root.id, f['label'])] = node
        if node.id == parent.id:
            continue
        key = (parent.id, node.id, f['relation'], f.get('sourceUrl', ''))
        if key in existing:
            continue
        if len(project.edges) >= 8000:
            raise HTTPException(422, 'Graph edge limit reached')
        confidence = f.get('confidence') or 'Documented'  # Preserve legacy workflow semantics.
        if confidence not in ('Documented', 'Probable', 'Unverified'):
            confidence = 'Unverified'
        project.edges.append(Edge(project_id=project.id, id=str(uuid.uuid4()),
                                  ordinal=len(project.edges), source=parent.id, target=node.id,
                                  label=f['relation'], confidence=confidence,
                                  citation=f.get('citation', ''), url=f.get('sourceUrl', ''),
                                  notes=(f"Workflow {run.id}. " + f.get('notes', ''))[:4000],
                                  provider=f.get('provider', 'Workflow'),
                                  observed_at=f.get('observedAt', '')))
        existing.add(key)
        imported += 1
    if indices:
        project.version += 1
        project.updated_at = datetime.now(timezone.utc)
        if len(project.runs) >= 80:
            project.runs.pop(0)
        project.runs.append(TransformRun(project_id=project.id, ordinal=len(project.runs),
                                         provider='Workflow', subject=run.template[:130],
                                         count=imported, at=utcstamp()))
        db.add(AuditEvent(project_id=project.id, operation='workflow_approved',
                          details=f'run={run.id} imports={imported}'))
    else:
        db.add(AuditEvent(project_id=project.id, operation='workflow_dismissed',
                          details=f'run={run.id}'))
    run.status = 'approved' if indices else 'dismissed'
    run.approved_count = imported
    run.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {'status': run.status, 'imported': imported, 'projectVersion': project.version}
