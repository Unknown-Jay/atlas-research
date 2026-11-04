"""Atlas v0.18: bounded, review-first CSV / GraphML dataset ingestion.

Only data uploaded by an authenticated operator is parsed. No outbound traffic,
plugin code execution, remote URL fetching, or implicit graph modification.
"""
import csv
import hashlib
import io
import json
import re
import xml.etree.ElementTree as ET
from collections import Counter
from pydantic import ValidationError
from .schemas import NodeData, EdgeData

MAX_NODES = 1500
MAX_EDGES = 4000
MAX_TEXT = 500_000
TYPE_ALIASES = {'ip':'IP Address','ip address':'IP Address','ipaddress':'IP Address',
                'company':'Organization','org':'Organization','individual':'Person',
                'location':'Place','url':'Website','host':'Domain', 'social':'Username'}
VALID_TYPES = set(NodeData.model_fields['type'].annotation.__args__)
VALID_CONFIDENCE = {'Documented','Probable','Unverified'}
NODE_FIELDS = {'id':'id','label':'label','type':'type','description':'description',
               'citation':'citation','url':'url','externalId':'externalId','x':'x','y':'y'}
EDGE_FIELDS = {'id':'id','source':'source','target':'target','label':'label',
               'confidence':'confidence','citation':'citation','url':'url',
               'notes':'notes','provider':'provider','observedAt':'observedAt'}


def fingerprint(payload):
    data = {k: getattr(payload, k) for k in ['format', 'nodesCsv','edgesCsv','graphml','mapping']}
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def _read_csv(value):
    if not value.strip():
        return []
    reader = csv.DictReader(io.StringIO(value, newline=''), restkey='__extra__')
    if not reader.fieldnames or len(reader.fieldnames) > 80:
        raise ValueError('CSV requires a header row with at most 80 columns')
    if any(not x for x in reader.fieldnames) or len(set(reader.fieldnames)) != len(reader.fieldnames):
        raise ValueError('CSV header names must be unique and nonempty')
    rows = list(reader)
    if any('__extra__' in row or any(v is None for v in row.values()) for row in rows):
        raise ValueError('CSV has irregular column counts')
    return rows


def _graphml(value):
    if re.search(r'<!\s*(DOCTYPE|ENTITY)', value, re.I):
        raise ValueError('GraphML DTDs and entities are not supported')
    try:
        root = ET.fromstring(value)
    except ET.ParseError as exc:
        raise ValueError('Invalid GraphML XML: ' + str(exc)) from exc
    def local(el): return el.tag.rsplit('}',1)[-1]
    if local(root) != 'graphml':
        raise ValueError('Root element must be graphml')
    keys = {}
    for k in root:
        if local(k) == 'key':
            keys[k.get('id','')] = k.get('attr.name') or k.get('id','')
    graph = next((g for g in root if local(g)=='graph'), None)
    if graph is None: raise ValueError('GraphML contains no graph')
    nodes, edges = [], []
    for elem in graph:
        kind=local(elem)
        if kind not in ('node','edge'): continue
        row = {'id':elem.get('id','')}
        if kind=='edge': row.update(source=elem.get('source',''),target=elem.get('target',''))
        for data in elem:
            if local(data)=='data':
                key=keys.get(data.get('key',''),data.get('key',''))
                if key and key not in row: row[key] = (data.text or '').strip()
        (nodes if kind=='node' else edges).append(row)
    return nodes,edges


def _get(row, key, mapping):
    column=mapping.get(key,key)
    if column in row:return (row[column] or '').strip()
    # Column mappings are mainly for the node file. Never hide canonical edge
    # columns just because a node-only mapping points at another header.
    if key in row:return (row[key] or '').strip()
    return next(((v or '').strip() for k,v in row.items() if k.lower()==key.lower()),'')


def prepare(payload, project):
    if sum(len(getattr(payload,k)) for k in ('nodesCsv','edgesCsv','graphml'))>MAX_TEXT:
        raise ValueError('Maximum combined import size is 500 KB')
    if payload.format=='csv':
        raw_nodes=_read_csv(payload.nodesCsv);raw_edges=_read_csv(payload.edgesCsv)
    else:
        raw_nodes,raw_edges=_graphml(payload.graphml)
    if not raw_nodes and not raw_edges:raise ValueError('No nodes or relationships found')
    if len(raw_nodes)>MAX_NODES or len(raw_edges)>MAX_EDGES:
        raise ValueError('Import exceeds 1,500 nodes or 4,000 relationships')
    mapping=payload.mapping
    issues=[];nodes=[];edges=[]
    used_raw=set();used_id=set(n.id for n in project.nodes)
    existing={(n.type,n.label.strip().casefold()):n for n in project.nodes}
    raw_to_node={n.id:n.id for n in project.nodes}
    graph_ids={n.id for n in project.nodes}
    for i,row in enumerate(raw_nodes,1):
        try:
            raw_id=_get(row,'id',mapping) or f'row-{i}'
            label=_get(row,'label',mapping) or _get(row,'name',mapping)
            typ=_get(row,'type',mapping) or 'Document'
            typ=TYPE_ALIASES.get(typ.casefold(),typ.title() if typ.title() in VALID_TYPES else typ)
            if raw_id in used_raw:raise ValueError('duplicate source node ID')
            if not label:raise ValueError('missing label/name')
            if typ not in VALID_TYPES:raise ValueError('unsupported entity type: '+typ)
            data={k:_get(row,k,mapping) for k in NODE_FIELDS if k not in ('id','label','type')}
            data={k:v for k,v in data.items() if v}
            match=existing.get((typ,label.casefold()))
            if match:
                target_id=match.id;status='existing'
            else:
                target_id='imp-'+hashlib.sha256(f'{raw_id}|{typ}|{label}'.encode()).hexdigest()[:22]
                if target_id in used_id:raise ValueError('generated ID collision')
                data.update(id=target_id,type=typ,label=label)
                NodeData.model_validate(data)
                status='new';used_id.add(target_id)
            used_raw.add(raw_id);raw_to_node[raw_id]=target_id;graph_ids.add(target_id)
            nodes.append({'sourceKey':raw_id,'id':target_id,'label':label,'type':typ,'status':status,'data':data if not match else None})
            if not match:existing[(typ,label.casefold())]=type('Match',(),{'id':target_id})()
        except (ValueError,ValidationError) as exc:
            issues.append(f'Node row {i}: {str(exc)[:180]}')
    known_edges={(e.source,e.target,e.label.casefold()) for e in project.edges}
    used_edge_keys=set()
    for i,row in enumerate(raw_edges,1):
        try:
            source=_get(row,'source',mapping);target=_get(row,'target',mapping)
            if source not in raw_to_node or target not in raw_to_node:
                raise ValueError('unknown source/target node: '+source+' → '+target)
            label=_get(row,'label',mapping) or 'related to'
            key=_get(row,'edgeId',mapping) or _get(row,'id',mapping) or f'edge-{i}'
            if key in used_edge_keys:raise ValueError('duplicate relationship source ID')
            used_edge_keys.add(key)
            a,b=raw_to_node[source],raw_to_node[target]
            status='existing' if (a,b,label.casefold()) in known_edges else 'new'
            confidence=_get(row,'confidence',mapping).title() or 'Unverified'
            if confidence not in VALID_CONFIDENCE:raise ValueError('invalid confidence')
            data={k:_get(row,k,mapping) for k in EDGE_FIELDS if k not in ('source','target','id','label','confidence')}
            data={k:v for k,v in data.items() if v}
            if confidence=='Documented' and not (data.get('citation') or data.get('url')):
                confidence='Unverified';issues.append(f'Edge row {i}: Documented claim without a source downgraded to Unverified')
            eid='imp-e-'+hashlib.sha256(f'{key}|{a}|{b}|{label}'.encode()).hexdigest()[:22]
            data.update(id=eid,source=a,target=b,label=label,confidence=confidence)
            EdgeData.model_validate(data)
            edges.append({'sourceKey':key,'status':status,'label':label,'source':a,'target':b,'data':data})
            known_edges.add((a,b,label.casefold()))
        except (ValueError,ValidationError) as exc:
            issues.append(f'Edge row {i}: {str(exc)[:180]}')
    return {'fingerprint':fingerprint(payload),'nodes':nodes,'edges':edges,'issues':issues,
            'summary':{'nodes':len(nodes),'edges':len(edges),
                       'newNodes':sum(n['status']=='new' for n in nodes),
                       'newEdges':sum(e['status']=='new' for e in edges),
                       'skipped':len(issues)}}
