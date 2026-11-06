"""Phase 2 compatible external JSON graph schema with validation."""
from typing import Literal
from pydantic import BaseModel, Field, ConfigDict, model_validator

TYPES = Literal["Domain", "Website", "IP Address", "Phone", "Organization", "Person", "Place", "Event", "Email", "Username", "Document", "Dataset"]
CONFIDENCE = Literal["Documented", "Probable", "Unverified"]


class CreateEvidenceCheckpoint(BaseModel):
    projectVersion: int = Field(ge=1)
    note: str = Field(default='', max_length=240)


class NodeData(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(min_length=1, max_length=100)
    type: TYPES = "Document"
    label: str = Field(min_length=1, max_length=130)
    x: float = Field(default=0, ge=-50000, le=50000)
    y: float = Field(default=0, ge=-50000, le=50000)
    description: str = Field(default="", max_length=4000)
    citation: str = Field(default="", max_length=600)
    url: str = Field(default="", max_length=1000)
    externalId: str = Field(default="", max_length=80)


class EdgeData(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(min_length=1, max_length=100)
    source: str = Field(min_length=1, max_length=100)
    target: str = Field(min_length=1, max_length=100)
    label: str = Field(min_length=1, max_length=130)
    confidence: CONFIDENCE = "Unverified"
    citation: str = Field(default="", max_length=600)
    url: str = Field(default="", max_length=1000)
    notes: str = Field(default="", max_length=4000)
    provider: str = Field(default="", max_length=60)
    observedAt: str = Field(default="", max_length=40)


class RunData(BaseModel):
    provider: str = Field(max_length=40)
    subject: str = Field(max_length=130)
    count: int = Field(ge=0, le=8000)
    at: str = Field(max_length=40)


class GraphData(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: str = Field(default="Untitled research", min_length=1, max_length=150)
    isDemo: bool = False
    nodes: list[NodeData] = Field(default_factory=list, max_length=2000)
    edges: list[EdgeData] = Field(default_factory=list, max_length=8000)
    history: list[RunData] = Field(default_factory=list, max_length=80)
    version: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def validate_graph(self):
        ids = [n.id for n in self.nodes]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate entity IDs")
        eids = [e.id for e in self.edges]
        if len(eids) != len(set(eids)):
            raise ValueError("Duplicate relationship IDs")
        node_set = set(ids)
        if any(e.source not in node_set or e.target not in node_set for e in self.edges):
            raise ValueError("A relationship refers to an unknown entity")
        return self


class CreateProject(BaseModel):
    title: str = Field(default="Untitled research", min_length=1, max_length=150)
    isDemo: bool = False


class DomainQuery(BaseModel):
    domain: str = Field(min_length=3, max_length=253)


class WikidataQuery(BaseModel):
    query: str = Field(min_length=2, max_length=130)


class AssistantQuery(BaseModel):
    question: str = Field(min_length=5, max_length=800)


class EmailInspectQuery(BaseModel):
    email: str = Field(min_length=3, max_length=254)


class PhoneInspectQuery(BaseModel):
    number: str = Field(min_length=5, max_length=40)
    region: str | None = Field(default=None, max_length=2)


class UsernameInspectQuery(BaseModel):
    username: str = Field(min_length=1, max_length=70)
    platform: Literal["github", "gitlab"]


class GraphPathQuery(BaseModel):
    sourceId: str = Field(min_length=1, max_length=100)
    targetId: str = Field(min_length=1, max_length=100)
    documentedOnly: bool = False
    maxHops: int = Field(default=12, ge=1, le=12)


class GraphPathsExploreQuery(BaseModel):
    sourceId: str = Field(min_length=1, max_length=100)
    targetId: str = Field(min_length=1, max_length=100)
    evidence: Literal["all", "sourced", "documented"] = "all"
    direction: Literal["undirected", "forward"] = "undirected"
    maxHops: int = Field(default=12, ge=1, le=12)
    maxPaths: int = Field(default=3, ge=1, le=5)
    excludeNodeIds: list[str] = Field(default_factory=list, max_length=50)

    @model_validator(mode='after')
    def unique_exclusions(self):
        if len(self.excludeNodeIds) != len(set(self.excludeNodeIds)):
            raise ValueError('Duplicate excluded entity IDs')
        return self


class StartWorkflow(BaseModel):
    template: Literal["domain-footprint", "username-profiles", "email-infrastructure", "phone-metadata", "domain-infrastructure-chain"]
    entityIds: list[str] = Field(min_length=1, max_length=4)
    maxRetries: int = Field(default=1, ge=0, le=2)


class ApproveWorkflow(BaseModel):
    indices: list[int] = Field(default_factory=list, max_length=80)
    projectVersion: int = Field(ge=1)


class DeleteProjectRequest(BaseModel):
    title: str = Field(min_length=1, max_length=150)
    projectVersion: int = Field(ge=1)


class DeleteNodesRequest(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=2000)
    projectVersion: int = Field(ge=1)

    @model_validator(mode='after')
    def unique_ids(self):
        if len(self.ids) != len(set(self.ids)):
            raise ValueError('Duplicate entity IDs')
        return self


class CreateSnapshotRequest(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    note: str = Field(default='', max_length=1000)
    projectVersion: int = Field(ge=1)


class RestoreSnapshotRequest(BaseModel):
    projectVersion: int = Field(ge=1)


class CreateCollectionRequest(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    entityIds: list[str] = Field(min_length=1, max_length=2000)
    projectVersion: int = Field(ge=1)

    @model_validator(mode='after')
    def unique_ids(self):
        if len(self.entityIds) != len(set(self.entityIds)):
            raise ValueError('Duplicate entity IDs')
        return self


class CreateSourceRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    url: str = Field(default='', max_length=1000)
    citation: str = Field(default='', max_length=600)
    notes: str = Field(default='', max_length=2000)
    entityIds: list[str] = Field(default_factory=list, max_length=2000)
    observedAt: str = Field(default='', max_length=50)

    @model_validator(mode='after')
    def validate_source(self):
        from urllib.parse import urlsplit
        if self.url:
            parsed = urlsplit(self.url)
            if parsed.scheme not in ('https', 'http') or not parsed.netloc:
                raise ValueError('Source URL must be HTTP(S)')
        if len(self.entityIds) != len(set(self.entityIds)):
            raise ValueError('Duplicate linked entity IDs')
        return self


# v0.18 — bounded bulk dataset uploads, never remote URLs or executable plugins.
class DataImportRequest(BaseModel):
    format: Literal["csv", "graphml"]
    nodesCsv: str = Field(default="", max_length=500000)
    edgesCsv: str = Field(default="", max_length=500000)
    graphml: str = Field(default="", max_length=500000)
    mapping: dict[str,str] = Field(default_factory=dict, max_length=25)


class CommitDataImport(DataImportRequest):
    projectVersion: int = Field(ge=1)
    fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    nodeKeys: list[str] = Field(default_factory=list, max_length=1500)
    edgeKeys: list[str] = Field(default_factory=list, max_length=4000)
