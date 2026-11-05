"""Provider manifest registry — configuration is server-side, not browser-supplied."""
import os
from dataclasses import asdict, dataclass
from typing import Protocol, Any

@dataclass(frozen=True)
class ConnectorManifest:
    id: str
    name: str
    description: str
    kind: str
    inputs: tuple[str, ...]
    needs_secret: bool = False

class ConnectorAdapter(Protocol):
    """Stable SDK contract for installed, administrator-reviewed provider adapters.

    `lookup` returns only normalized candidate findings for analyst review.
    It must not directly write to Atlas's graph database.
    """
    manifest: ConnectorManifest
    async def lookup(self, input_value: str, *, context: dict[str, Any]) -> list[dict[str, Any]]: ...

# Discovery manifests are intentionally explicit: no dynamic import of uploaded
# Python files and no execution of third-party connector code via the browser.
CONNECTORS = (
    ConnectorManifest('csv','CSV datasets','Local entity and relationship tables','file',('Dataset',)),
    ConnectorManifest('graphml','GraphML networks','Local GraphML graph and metadata','file',('Dataset',)),
    ConnectorManifest('github','GitHub profiles','Public account metadata','public_api',('Username',)),
    ConnectorManifest('gitlab','GitLab profiles','Public account metadata','public_api',('Username',)),
    ConnectorManifest('rdap','RDAP','Public registration records','public_api',('Domain',)),
    ConnectorManifest('dns','DNS','Public DNS observations','public_api',('Domain','Email')),
    ConnectorManifest('ct','Certificate Transparency','Public certificate history','public_api',('Domain',)),
    ConnectorManifest('ripestat','RIPEstat','Public IP / ASN routing observations','public_api',('IP Address','Dataset')),
    ConnectorManifest('gleif','GLEIF','Legal entity identifier search, analyst review required','public_api',('Organization',)),
    ConnectorManifest('bluesky','Bluesky','Exact public handle and stable DID lookup','public_api',('Username',)),
    ConnectorManifest('mastodon','Mastodon','Exact public accounts on vetted instances','public_api',('Username',)),
)

def catalog():
    disabled={s.strip() for s in os.getenv('ATLAS_DISABLED_CONNECTORS','').split(',') if s.strip()}
    return {'connectors':[{**asdict(x),'enabled':x.id not in disabled} for x in CONNECTORS]}
