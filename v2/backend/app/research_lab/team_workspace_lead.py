"""Review pending changes against the current public record, not a fresh report."""
from . import team_workspace as workspace
from .planning import canonical, seal
from .specialist_rounds import history


def packet(db,project,ids):
    s=workspace.view(db,project)
    if not ids or len(ids)!=len(set(ids)):raise ValueError('select distinct submitted records')
    rows=[]
    for wid in ids:
        w=s['work'].get(wid)
        if not w or wid in s['decisions']:raise ValueError('missing or already reviewed work')
        p=w['packet']
        basis=workspace.work_basis(w)
        fixed_fixture=(basis['category']=='manual' and isinstance(w['raw'],dict)
                       and w['raw'].get('origin')=='fixed_fixture')
        rows.append(dict(work_id=wid,role=w['role'],target=w['target'],status=w['status'],
                         at_assignment=w['packet']['item'],current=s['items'][w['target']],
                         proposal=w['proposal'],refs={k:p['materials'][k] for k in w['refs']},
                         fixed_fixture=fixed_fixture,**basis,**workspace.delivery_review(w),
                         source_changed=any(s['source_versions'][k]!=v for k,v in p['material_versions'].items()),
                         context_changed=any(s['items'][k]!=v for k,v in p['context'].items()),
                         upstream_changed=workspace._upstream_changed(s,p)))
    body=dict(project=project,version=s['version'],parent=s['head'],question=s['question'],changes=rows)
    return dict(body,binding=seal(body))


def apply(db,review,raw):
    """Trusted lead confirmation of this exact preview. All or none, no auto-start."""
    ids=[r['work_id'] for r in review['changes']]
    if (not ids or len(set(ids))!=len(ids) or raw.get('binding')!=review['binding']
            or set(raw)!= {'binding','decisions'} or not isinstance(raw['decisions'],dict)
            or set(raw['decisions'])!=set(ids)):
        raise ValueError('stale review or incomplete dispositions')
    parent=review['parent']
    # Preserve the caller's transaction when this is its first write.
    if not db.in_transaction:db.execute('BEGIN')
    db.execute('SAVEPOINT lead_revision')
    try:
        # The decision rows alone cannot distinguish a group from its prefix
        # or adjacent submissions. Seal the group in the same journal transaction.
        subject=['team-workspace-lead',review['project'],parent]
        saved=history(db,subject)
        if saved:
            event=saved[0]['event']
            if (len(saved)!=1 or event['preview']!=seal(review) or event['request']!=seal(raw)):
                raise ValueError('changed historical review')
            journal=history(db,workspace._subject(review['project']))
            start=next((i for i,row in enumerate(journal) if row['parent']==parent),None)
            group=journal[start:start+len(ids)] if start is not None else []
            if ([r['event'].get('work_id') for r in group]!=ids
                    or any(r['event']['op']!='decision' for r in group)
                    or group[-1]['binding']!=event['receipt']):
                raise ValueError('historical decision group mismatch')
            return event['receipt']
        actual=packet(db,review['project'],ids)
        if review!=actual:raise ValueError('stale review')
        for wid in ids:
            change=raw['decisions'][wid]
            if not {'outcome','reason'}<=set(change)<= {'outcome','reason','text','kind','issue','delivery_decision'}:
                raise ValueError('invalid disposition fields')
            parent=workspace.decide(db,review['project'],parent=parent,work_id=wid,**change)
        body=dict(parent=None,decision=dict(subject=subject),
                  event=dict(preview=seal(actual),request=seal(raw),receipt=parent))
        db.execute('INSERT INTO specialist_rounds(subject,seq,binding,body) VALUES (?,?,?,?)',
                   (seal(subject),1,seal(body),canonical(body)))
    except BaseException:
        db.execute('ROLLBACK TO lead_revision')
        raise
    finally:
        db.execute('RELEASE lead_revision')
    return parent


def reading(db,project):
    """Read-only local display. No initialization, dispatch, computed claims or repairs."""
    s=workspace.view(db,project)
    return dict(project=project,version=s.get('version'),head=s['head'],question=s.get('question'),
                items=s['items'],entries=[
                    dict(work_id=wid,role=w['role'],target=w['target'],status=w['status'],
                         refs=w['refs'],proposal=w['proposal'],decision=s['decisions'].get(wid))
                    for wid,w in s['work'].items()],authorized_to_execute=False)
