"""Named graph annotations scoped to a saved view."""

from uuid import uuid4
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from .database import get_db
from .graph_views import require_view
from .models import Node, SavedGraphHub, SavedGraphView

router = APIRouter(prefix='/api/projects/{project_id}/graph-views/{view_id}/hubs', tags=['Graph hubs'])
MAX_HUBS = 40


class HubAppearance(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=60)
    labelSize: int = Field(default=18, ge=12, le=32)


class HubCreate(HubAppearance):
    nodeIds: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(min_length=1, max_length=200)


class HubUpdate(HubAppearance):
    expectedRevision: int = Field(ge=1)


def serialize(row: SavedGraphHub) -> dict:
    return {'id': row.id, 'name': row.name, 'nodeIds': row.node_ids,
            'labelSize': row.label_size, 'revision': row.revision}


@router.get('')
def list_hubs(project_id: str, view_id: str, db: Session = Depends(get_db)):
    require_view(db, project_id, view_id)
    rows = db.scalars(select(SavedGraphHub).where(SavedGraphHub.view_id == view_id).order_by(SavedGraphHub.id)).all()
    return [serialize(row) for row in rows]


@router.post('', status_code=201)
def create_hub(project_id: str, view_id: str, payload: HubCreate, db: Session = Depends(get_db)):
    view = db.scalar(select(SavedGraphView).where(SavedGraphView.id == view_id,
                     SavedGraphView.project_id == project_id).with_for_update())
    if view is None:
        raise HTTPException(404, 'Saved graph view not found')
    node_ids = sorted(set(payload.nodeIds))
    found = set(db.scalars(select(Node.id).where(Node.project_id == project_id, Node.id.in_(node_ids))).all())
    if len(node_ids) != len(payload.nodeIds) or found != set(node_ids):
        raise HTTPException(422, 'Choose distinct saved entities from this investigation')
    count = db.scalar(select(func.count()).select_from(SavedGraphHub).where(SavedGraphHub.view_id == view_id))
    if count >= MAX_HUBS:
        raise HTTPException(409, f'A saved view can contain up to {MAX_HUBS} hubs')
    hub = SavedGraphHub(id=uuid4().hex, view_id=view_id, name=payload.name, node_ids=node_ids,
                        label_size=payload.labelSize, revision=1)
    db.add(hub)
    db.commit()
    return serialize(hub)


def require_hub(db: Session, view_id: str, hub_id: str) -> SavedGraphHub:
    hub = db.scalar(select(SavedGraphHub).where(SavedGraphHub.view_id == view_id, SavedGraphHub.id == hub_id))
    if hub is None:
        raise HTTPException(404, 'Graph hub not found')
    return hub


@router.put('/{hub_id}')
def update_hub(project_id: str, view_id: str, hub_id: str, payload: HubUpdate, db: Session = Depends(get_db)):
    require_view(db, project_id, view_id)
    hub = require_hub(db, view_id, hub_id)
    result = db.execute(update(SavedGraphHub).where(
        SavedGraphHub.view_id == view_id, SavedGraphHub.id == hub_id,
        SavedGraphHub.revision == payload.expectedRevision,
    ).values(name=payload.name, label_size=payload.labelSize, revision=payload.expectedRevision + 1))
    if result.rowcount != 1:
        raise HTTPException(409, 'Hub changed. Reopen the hub controls before saving.')
    db.commit()
    return serialize(hub)


@router.delete('/{hub_id}')
def delete_hub(project_id: str, view_id: str, hub_id: str, expectedRevision: Annotated[int, Query(ge=1)],
               db: Session = Depends(get_db)):
    require_view(db, project_id, view_id)
    require_hub(db, view_id, hub_id)
    result = db.execute(delete(SavedGraphHub).where(
        SavedGraphHub.view_id == view_id, SavedGraphHub.id == hub_id,
        SavedGraphHub.revision == expectedRevision,
    ))
    if result.rowcount != 1:
        raise HTTPException(409, 'Hub changed. Reopen the hub controls before removing it.')
    db.commit()
    return {'removed': True}
