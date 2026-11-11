"""Project-scoped scenario drafts with optimistic revision checks."""
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .conflict_scenarios import PreviewRequest, StrictModel, scenario_preview
from .database import get_db
from .models import Project, ScenarioDraft, utcnow

router = APIRouter(tags=['Scenario drafts'])


class DraftUpdate(StrictModel):
    expectedRevision: int = Field(ge=1)
    plan: PreviewRequest


def _draft_view(row: ScenarioDraft) -> dict:
    return {'id': row.id, 'title': row.plan['title'], 'revision': row.revision,
            'projectVersion': row.plan['expectedProjectVersion'], 'updatedAt': row.updated_at.isoformat()}


def _get_draft(db: Session, project_id: str, draft_id: str) -> ScenarioDraft:
    row = db.scalar(select(ScenarioDraft).where(ScenarioDraft.project_id == project_id, ScenarioDraft.id == draft_id))
    if row is None:
        raise HTTPException(404, 'Scenario draft not found')
    return row


@router.get('/api/projects/{project_id}/scenarios/drafts')
def list_scenario_drafts(project_id: str, db: Session = Depends(get_db)):
    if db.get(Project, project_id) is None:
        raise HTTPException(404, 'Investigation not found')
    rows = db.scalars(select(ScenarioDraft).where(ScenarioDraft.project_id == project_id)
                     .order_by(ScenarioDraft.updated_at.desc(), ScenarioDraft.id.desc()).limit(101)).all()
    return {'drafts': [_draft_view(row) for row in rows[:100]], 'truncated': len(rows) > 100}


@router.get('/api/projects/{project_id}/scenarios/drafts/{draft_id}')
def get_scenario_draft(project_id: str, draft_id: str, db: Session = Depends(get_db)):
    row = _get_draft(db, project_id, draft_id)
    return {**_draft_view(row), 'plan': row.plan}


@router.post('/api/projects/{project_id}/scenarios/drafts', status_code=201)
def create_scenario_draft(project_id: str, plan: PreviewRequest, db: Session = Depends(get_db)):
    scenario_preview(project_id, plan, db)
    row = ScenarioDraft(id=uuid4().hex, project_id=project_id, plan=plan.model_dump(mode='json'))
    db.add(row)
    db.commit()
    return _draft_view(row)


@router.put('/api/projects/{project_id}/scenarios/drafts/{draft_id}')
def update_scenario_draft(project_id: str, draft_id: str, change: DraftUpdate, db: Session = Depends(get_db)):
    row = _get_draft(db, project_id, draft_id)
    if row.revision != change.expectedRevision:
        raise HTTPException(409, 'Scenario draft changed. Reopen the saved draft or save a copy.')
    scenario_preview(project_id, change.plan, db)
    result = db.execute(update(ScenarioDraft).where(
        ScenarioDraft.project_id == project_id, ScenarioDraft.id == draft_id,
        ScenarioDraft.revision == change.expectedRevision,
    ).values(revision=change.expectedRevision + 1, plan=change.plan.model_dump(mode='json'), updated_at=utcnow()))
    if result.rowcount != 1:
        raise HTTPException(409, 'Scenario draft changed. Reopen the saved draft or save a copy.')
    db.commit()
    return _draft_view(row)
