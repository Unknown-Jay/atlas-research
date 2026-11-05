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
    ConnectorManifest('username_discovery','Public username discovery','Three public API checks plus optional public Telegram channel preview','transform',('Username',)),
    ConnectorManifest('github','GitHub profiles','Public account metadata','public_api',('Username',)),
    ConnectorManifest('gitlab','GitLab profiles','Public account metadata','public_api',('Username',)),
    ConnectorManifest('rdap','RDAP','Public registration records','public_api',('Domain',)),
    ConnectorManifest('otx','AlienVault OTX','Community threat-report references for public IPs/domains','optional_api',('IP Address','Domain'), True),
    ConnectorManifest('abuseipdb','AbuseIPDB','Public-IP community abuse report context','optional_api',('IP Address',), True),
    ConnectorManifest('dns','DNS','Public DNS observations','public_api',('Domain','Email')),
    ConnectorManifest('ct','Certificate Transparency','Public certificate history','public_api',('Domain',)),
    ConnectorManifest('ripestat','RIPEstat','Public IP / ASN routing observations','public_api',('IP Address','Dataset')),
    ConnectorManifest('gleif','GLEIF','Legal entity identifier search, analyst review required','public_api',('Organization',)),
    ConnectorManifest('bluesky','Bluesky','Exact public handle and stable DID lookup','public_api',('Username',)),
    ConnectorManifest('mastodon','Mastodon','Exact public accounts on vetted instances','public_api',('Username',)),
    ConnectorManifest('hunter','Hunter','Publicly listed professional emails; credits may be charged','optional_api',('Domain',), True),
    ConnectorManifest('twilio','Twilio Lookup','Basic phone number validation; optional paid line type','optional_api',('Phone',), True),
    ConnectorManifest('virustotal','VirusTotal','Existing indexed domain report and DNS context','optional_api',('Domain',), True),
    ConnectorManifest('urlscan','urlscan.io','Search already-public archived website scans','optional_api',('Domain',), True),
)

def catalog():
    disabled={s.strip().lower() for s in os.getenv('ATLAS_DISABLED_CONNECTORS','').split(',') if s.strip()}
    secrets = {
        'hunter': ('ATLAS_HUNTER_API_KEY',),
        'twilio': ('ATLAS_TWILIO_API_KEY','ATLAS_TWILIO_API_SECRET'),
        'virustotal': ('ATLAS_VIRUSTOTAL_API_KEY',),
        'urlscan': ('ATLAS_URLSCAN_API_KEY',),
        'otx': ('ATLAS_OTX_API_KEY',),
        'abuseipdb': ('ATLAS_ABUSEIPDB_API_KEY',),
    }
    return {'connectors': [{**asdict(x),
        'enabled': x.id not in disabled and not (x.id in ('otx', 'abuseipdb', 'rdap') and 'infrastructure_intel' in disabled),
        'configured': (all(os.getenv(k, '').strip() for k in secrets[x.id])
                       if x.id in secrets else True),
        'billableAllowed': os.getenv('ATLAS_ALLOW_BILLABLE_LOOKUPS','0') == '1'
                           if x.id in ('hunter','twilio') else False
    } for x in CONNECTORS]}
