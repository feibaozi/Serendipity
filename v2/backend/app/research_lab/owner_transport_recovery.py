"""Explicit engineering recovery of a provably local owner send failure.

The business claim and ticket never change. Metadata records a single successor
grant, atomically with its normal ModelAccess reservation; this grants no scope.
"""
from contextlib import closing
from copy import deepcopy
import getpass
import json
import time

from .planning import canonical, seal

KIND = 'engineering_owner_local_send_recovery_v1'


def _exists(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE name='owner_transport_recovery_sources'").fetchone() is not None


def _schema(db):
    # Do not use executescript: it would commit the caller's reservation lock.
    db.execute('CREATE TABLE IF NOT EXISTS owner_transport_recovery_sources(binding TEXT PRIMARY KEY, project TEXT NOT NULL, ticket TEXT NOT NULL, parent_grant TEXT NOT NULL, request_id TEXT NOT NULL, document TEXT NOT NULL, UNIQUE(project,ticket,parent_grant), UNIQUE(project,request_id))')
    db.execute('CREATE TABLE IF NOT EXISTS owner_transport_recovery_bindings(source_binding TEXT PRIMARY KEY, grant_id TEXT NOT NULL UNIQUE)')


def _local(result):
    if (result.get('status') != 'unknown' or result.get('mode') != 'live'
            or result.get('transport_phase') != 'local_pre_send_rejected'
            or any(result.get(key) is not None for key in ('http_status','elapsed_ms','content','request_id','usage','model','understanding','finish_reason'))):
        raise ValueError('only a proven local owner send rejection can continue')


def _record(db, project, ticket, grant_id):
    links=db.execute('SELECT chain_id,grant_id,round_number FROM chain_model_links WHERE project_id=? AND request_key=? AND grant_id=?',(project,ticket,grant_id)).fetchall()
    rows=db.execute('SELECT r.result,r.input_document,g.document,g.revoked FROM model_receipts r JOIN model_grants g USING(grant_id) WHERE r.request_key=? AND r.grant_id=?',(ticket,grant_id)).fetchall()
    if len(links)!=1 or len(rows)!=1:
        raise ValueError('one exact linked owner transport attempt required')
    result,wire,grant=map(json.loads,rows[0][:3]);chain,actual,number=links[0]
    if (grant.get('grant_id')!=actual or grant.get('project_id')!=project or grant.get('chain_id')!=chain
            or grant.get('round_number')!=number or number!=1 or grant.get('purpose')!='precompute_team:owner_work'
            or grant.get('protocol_id')!='precompute_team:owner_work' or grant.get('mode')!='live'
            or grant.get('external_allowed') is not True or grant.get('packet_hash')!=seal(wire)
            or result.get('request_key')!=ticket or result.get('mode')!='live'):
        raise ValueError('misbound owner transport attempt')
    return dict(link=(chain,actual,number),result=result,wire=wire,grant=grant,revoked=rows[0][3])


def _source(db, binding, doc):
    if seal(doc)!=binding or doc.get('kind')!=KIND:
        raise ValueError('invalid local owner recovery source')
    prior=_record(db,doc['project'],doc['ticket'],doc['parent_grant'])
    _local(prior['result'])
    health=doc['health']
    body=json.loads(prior['wire'][1]['content'])
    if (any(body.get(key)!=doc[value] for key,value in (('project','project'),('version','version'),('owner_work_id','owner_work_id'),('binding','step_binding')))
            or doc['route_hash']!=prior['grant'].get('route_hash')
            or health['route_hash']!=doc['route_hash']
            or prior['revoked']!=1 or prior['link'][0]!=doc['chain_id'] or doc['round_number']!=1
            or seal(prior['result'])!=doc['result_hash'] or seal(prior['wire'])!=doc['wire_hash']
            or seal(prior['grant'])!=doc['grant_hash'] or health['probed_after_result_hash']!=doc['result_hash']
            or type(health['checked_at_ns']) is not int or health['checked_at_ns']<=0
            or not isinstance(health['accounts'],list) or not health['accounts']
            or any(set(item)!={'account','http_status','is_available'} or not isinstance(item['account'],str)
                or type(item['is_available']) is not bool for item in health['accounts'])
            or not any(item['http_status']==200 and item['is_available'] is True for item in health['accounts'])
            or not doc['operator'] or not doc['reason'].strip()):
        raise ValueError('unproven local recovery or account restoration')
    return prior


def resolve(db, project, ticket, *, chain=None, wire=None, _excluding_grant=None):
    """Select one actual attempt; unexplained multiplicity remains an error."""
    links=db.execute('SELECT grant_id FROM chain_model_links WHERE project_id=? AND request_key=?',(project,ticket)).fetchall()
    if not links:
        return None
    links=[row for row in links if row[0]!=_excluding_grant]
    if not links: return None
    ids={row[0] for row in links}
    if len(ids)!=len(links): raise ValueError('ambiguous owner transport links')
    sources=[]
    if _exists(db):
        for binding,text in db.execute('SELECT binding,document FROM owner_transport_recovery_sources WHERE project=? AND ticket=?',(project,ticket)):
            doc=json.loads(text);_source(db,binding,doc)
            child=db.execute('SELECT grant_id FROM owner_transport_recovery_bindings WHERE source_binding=?',(binding,)).fetchone()
            sources.append((binding,doc,child[0] if child else None))
    children={child for _,_,child in sources if child is not None}
    roots=ids-children
    if len(roots)!=1: raise ValueError('ambiguous original owner transport attempt')
    current=next(iter(roots));visited=set();used=set();pending=None
    while True:
        if current in visited: raise ValueError('owner transport recovery cycle')
        visited.add(current)
        record=_record(db,project,ticket,current)
        matching=[entry for entry in sources if entry[1]['parent_grant']==current]
        if len(matching)>1: raise ValueError('branched owner transport recovery')
        if not matching: break
        binding,doc,child=matching[0];used.add(binding)
        if child is None:
            pending=binding;break
        current=child
    if visited!=ids or len(used)!=len(sources):
        raise ValueError('unexplained owner transport attempt or source')
    if (chain is not None and record['link'][0]!=chain or wire is not None and record['wire']!=wire
            or any(doc['wire_hash']!=seal(record['wire']) or doc['route_hash']!=record['grant'].get('route_hash') for _,doc,_ in sources)):
        raise ValueError('owner continuation wire or chain changed')
    return dict(record,pending=pending)


def append_source(db, document):
    """Internal service operation. HTTP accepts no health evidence from callers."""
    _schema(db);binding=seal(document)
    prior=db.execute('SELECT binding,document FROM owner_transport_recovery_sources WHERE project=? AND request_id=?',(document['project'],document['request_id'])).fetchone()
    if prior:
        if tuple(prior)!=(binding,canonical(document)): raise ValueError('conflicting owner recovery request')
        _source(db,binding,document);return binding
    _source(db,binding,document)
    current=resolve(db,document['project'],document['ticket'],chain=document['chain_id'])
    if current is None or current['grant']['grant_id']!=document['parent_grant'] or current['pending'] is not None:
        raise ValueError('exact final local rejection required')
    db.execute('INSERT INTO owner_transport_recovery_sources VALUES (?,?,?,?,?,?)',(binding,document['project'],document['ticket'],document['parent_grant'],document['request_id'],canonical(document)))
    return binding


def bind(db, project, ticket, grant, wire):
    current=resolve(db,project,ticket,wire=wire,_excluding_grant=grant['grant_id'])
    if current is None: return
    if current['grant']['grant_id']==grant['grant_id']: return
    if current['pending'] is None or grant['packet_hash']!=seal(wire):
        raise ValueError('original owner attempt has no unused recovery source')
    child=_record(db,project,ticket,grant['grant_id'])
    if (child['grant']!=grant or child['wire']!=wire or child['link'][0]!=current['link'][0]
            or child['link'][2]!=current['link'][2] or child['revoked']!=0
            or child['grant'].get('route_hash')!=current['grant'].get('route_hash')
            or child['result'].get('status')!='unknown' or child['result'].get('transport_phase')!='reserved'):
        raise ValueError('exact fresh same-scope owner reservation required')
    db.execute('INSERT INTO owner_transport_recovery_bindings VALUES (?,?)',(current['pending'],grant['grant_id']))


def require_send(db, project, ticket, grant_id, wire):
    current=resolve(db,project,ticket,wire=wire)
    if current is not None and current['grant']['grant_id']!=grant_id and current['pending'] is None:
        raise ValueError('owner slot already attempted without local recovery')


def _probe_accounts(route):
    """Official credential-only health read; never send research or retain secrets."""
    import httpx
    from app.news_policy.model_transport import settings, numbered_keys
    from . import model_channel
    if route!=model_channel.configured_route(): raise ValueError('approved account route changed')
    accounts=[]
    for index,key in enumerate(numbered_keys(settings(),route['key_env'])):
        status=None;available=False
        try:
            response=httpx.get('https://api.deepseek.com/user/balance',headers={'Authorization':'Bearer '+key},timeout=5,follow_redirects=False)
            status=response.status_code
            available=status==200 and response.json().get('is_available') is True
        except (httpx.HTTPError,ValueError,AttributeError): pass
        accounts.append(dict(account=str(index),http_status=status,is_available=available))
    return dict(checked_at_ns=time.time_ns(),accounts=accounts,route_hash=seal(route))


def pending_sources(root, project, version, job_id):
    from . import dialogue
    with dialogue.connection(root) as db:
        if not _exists(db): return []
        result=[]
        for binding,text in db.execute('SELECT binding,document FROM owner_transport_recovery_sources WHERE project=?',(project,)):
            doc=json.loads(text)
            if doc['version']==version and doc['job_id']==job_id:
                current=resolve(db,project,doc['ticket'],chain=doc['chain_id'])
                if current['pending']==binding: result.append(binding)
        return result


def submit(root, project, job_id, *, review_version, owner_work_id, step_binding, original_ticket, original_grant,
           request_id, reason, factory):
    from app.api import research_team_worker as worker, research_team_round as review, research_role_transport as transport
    from . import dialogue, project_closure, specialist_rounds, team_owner_work as owners
    dialogue.read_dialogue(root,project)
    if not isinstance(reason,str) or not reason.strip() or len(reason)>2000: raise ValueError('engineering basis required')
    if project_closure.status(root,project)['closed']: raise ValueError('project is closed')
    _,_,version,path=review.context(root,project)
    if version!=review_version: raise ValueError('current original review required')
    rows=worker._rows(root,'job_id=? AND project_id=? AND review_version=?',(job_id,project,version))
    if len(rows)!=1: raise ValueError('original job required')
    row=rows[0];chain=worker._binding(root,row,allow_expired_owner_receipts=True)
    if chain['owner']!=getpass.getuser(): raise PermissionError('current local research owner required')
    provider=factory(confirm_external=True,review_version=version)
    if provider is None or provider.chain!=chain['chain_id'] or provider.owner!=chain['owner']:
        raise ValueError('current same-chain authority required')
    identity=dict(project=project,version=version,job_id=job_id,chain_id=chain['chain_id'],round_number=1,
        owner_work_id=owner_work_id,step_binding=step_binding,ticket=original_ticket,parent_grant=original_grant,
        operator=getpass.getuser(),request_id=request_id,reason=reason)
    with dialogue.connection(root) as ledger:
        if _exists(ledger):
            prior=ledger.execute('SELECT binding,document FROM owner_transport_recovery_sources WHERE project=? AND request_id=?',(project,request_id)).fetchone()
            if prior:
                doc=json.loads(prior[1])
                if any(doc.get(key)!=value for key,value in identity.items()): raise ValueError('conflicting owner recovery request')
                resolve(ledger,project,original_ticket,chain=chain['chain_id'])
                return dict(binding=prior[0],state='recorded',authorized_to_execute=False)
    if row['state']!='needs_reconciliation': raise ValueError('reconciliation job required')
    with specialist_rounds.read_snapshot(path) as db:
        state=owners.replay(db,version,owner_work_id)
        if state is None or state['state']!='claimed' or state['claim']['binding']!=step_binding or state['ticket']!=original_ticket:
            raise ValueError('current exact claimed owner step required')
        packet=deepcopy(state['claim'])
        projected=transport._owner_work_projection(db,root,project,version,chain['chain_id'],packet,original_ticket,for_send=True)
        wire=provider._messages(projected)
    with dialogue.connection(root) as ledger:
        current=resolve(ledger,project,original_ticket,chain=chain['chain_id'],wire=wire)
        if current is None or current['grant']['grant_id']!=original_grant or current['pending'] is not None or current['revoked']!=1:
            raise ValueError('exact revoked original owner attempt required')
        _local(current['result'])
        result_hash=seal(current['result']);grant_hash=seal(current['grant'])
    # This probe causally follows reading the persisted final local failure.
    health=_probe_accounts(provider.route)
    health['probed_after_result_hash']=result_hash
    doc=dict(identity,kind=KIND,route_hash=seal(provider.route),wire_hash=seal(wire),grant_hash=grant_hash,result_hash=result_hash,health=health)
    from .planning import ResearchWorkspace
    with specialist_rounds.read_snapshot(path) as db, ResearchWorkspace(root).connection() as ledger:
        ledger.execute('BEGIN IMMEDIATE')
        # Recheck the exact current step and outbound scope before adding metadata.
        state=owners.replay(db,version,owner_work_id)
        if state is None or state['state']!='claimed' or state['claim']!=packet: raise ValueError('owner step changed during health check')
        if provider._messages(transport._owner_work_projection(db,root,project,version,chain['chain_id'],packet,original_ticket,for_send=True))!=wire:
            raise ValueError('owner scope changed during health check')
        binding=append_source(ledger,doc)
    return dict(binding=binding,state='recorded',authorized_to_execute=False)
