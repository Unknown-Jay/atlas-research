"""Isolated check of the existing monitoring engine integration contract.

The reconstructed source snapshot omits unrelated legacy modules, so a child
Python interpreter installs tiny dependency stubs for those *only*. It loads
Atlas's actual monitoring.py and executes the new dispatch/normalization paths.
"""
import subprocess
import sys
from pathlib import Path


def test_existing_monitor_dispatch_accepts_new_kinds_and_preserves_snapshot_logic():
    root = Path(__file__).resolve().parents[1]
    code = '''
import asyncio, sys, types
from pydantic import ValidationError
for part in ('providers','job_queue','job_authorization','monitor_operations'):
    sys.modules['app.' + part] = types.ModuleType('app.' + part)
sys.modules['app.monitor_operations'].failure_backoff_minutes = lambda interval, count: interval
from app import monitoring as mon
from app import infrastructure_monitoring as im
assert mon.KINDS['ct-issuance'][0] == 'Domain'
assert mon.KINDS['rpki-origin'][0] == 'IP Address'
assert mon.KINDS['dns-aaaa'][0] == 'Domain'
assert mon.MonitorCreate(entityId='entity', kind='rpki-origin', projectVersion=1).kind == 'rpki-origin'
assert mon.normalize_dns({'Status':0,'Answer':[{'type':28,'data':'2001:4860:4860::8888'},
                                           {'type':1,'data':'8.8.8.8'}]},'AAAA') == \
       {'records':['2001:4860:4860::8888']}
assert mon.compute_delta({'records':['1']}, {'records':['1','2']})['added'] == ['2']
assert mon.compute_delta({'routeOrigins':{'x':'valid'}},
                         {'routeOrigins':{'x':'invalid_asn'}})['modified']['routeOrigins']['current'] == {'x':'invalid_asn'}
async def fake(kind, label):
    assert (kind,label) == ('ct-issuance','example.org')
    return {'records':['123']}, 'https://crt.sh/?q=%25.example.org'
im.lookup = fake
result, url = asyncio.run(mon.check_public_record('ct-issuance','example.org'))
assert result == {'records':['123']} and url.startswith('https://crt.sh/')
'''
    result = subprocess.run([sys.executable, '-c', code], cwd=root,
                            text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            timeout=20)
    assert result.returncode == 0, result.stdout + '\n' + result.stderr


def test_existing_monitor_engine_preserves_ct_history_and_issues_one_alert():
    root = Path(__file__).resolve().parents[1]
    code = '''
import asyncio, sys, types
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import sessionmaker
for part in ('providers','job_queue','job_authorization','monitor_operations'):
    sys.modules['app.' + part] = types.ModuleType('app.' + part)
sys.modules['app.monitor_operations'].failure_backoff_minutes = lambda i, n: i
sys.modules['app.job_authorization'].editor_permitted = lambda *a: True
from app.database import Base
from app.models import Project, Node, ResearchMonitor, MonitorCheck, MonitorNotification
from app import monitoring as mon
engine = create_engine('sqlite:///:memory:')
Base.metadata.create_all(engine)
mon.SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
with mon.SessionLocal() as db:
    db.add(Project(id='p', title='test'))
    db.add(Node(id='n', project_id='p', ordinal=1, type='Domain', label='example.org'))
    db.add(ResearchMonitor(id='m', project_id='p', entity_id='n', subject_label='example.org',
          kind='ct-issuance', actor_user_id='u', interval_minutes=1440,
          enabled=True, status='idle', next_due_at=mon.now()))
    db.commit()
results = iter([{'records':['1']}, {'records':['2']}])
async def fake(kind, label):
    assert (kind, label) == ('ct-issuance', 'example.org')
    return next(results), 'https://crt.sh/?q=example.org'
mon.check_public_record = fake
first = asyncio.run(mon.run_check('m'))
second = asyncio.run(mon.run_check('m'))
assert first['status'] == 'baseline' and not first['changed']
assert second['status'] == 'changed' and second['changed']
with mon.SessionLocal() as db:
    m = db.get(ResearchMonitor, 'm')
    assert m.last_snapshot == {'records':['1','2']}
    checks = db.scalars(select(MonitorCheck).order_by(MonitorCheck.checked_at)).all()
    assert [c.status for c in checks] == ['baseline','changed']
    assert checks[1].change == {'added':['2'],'removed':[],'modified':{}}
    assert db.scalar(select(func.count()).select_from(MonitorNotification)) == 1
'''
    result = subprocess.run([sys.executable, '-c', code], cwd=root,
                            text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            timeout=30)
    assert result.returncode == 0, result.stdout + '\n' + result.stderr
