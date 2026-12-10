"""Post-reservation UnitOfWork hook cannot consume a source without a receipt."""
import sqlite3
import pytest
from test_research_lab_chain_budget import desc, context, grant, answer


@pytest.mark.parametrize('failure',['capacity','receipt','writer',None])
def test_reservation_writer_runs_only_inside_successful_reservation(desc,failure):
    flow,project,manager,chain,access=context(desc,model_calls=1)
    g,packet=grant(access,project,'fixed')
    with flow.ws.connection() as db:
        db.execute('CREATE TABLE fixed_transport_consumption(grant_id PRIMARY KEY)')
        if failure=='receipt':
            db.execute("CREATE TRIGGER reject_fixed_receipt BEFORE INSERT ON model_receipts BEGIN SELECT RAISE(ABORT,'fixed receipt failure'); END")
    writes=[]
    def writer(db,doc):
        assert db.in_transaction
        assert db.execute('SELECT count(*) FROM model_receipts WHERE grant_id=?',(doc['grant_id'],)).fetchone()[0]==1
        assert db.execute('SELECT count(*) FROM chain_model_links WHERE grant_id=?',(doc['grant_id'],)).fetchone()[0]==1
        db.execute('INSERT INTO fixed_transport_consumption VALUES (?)',(doc['grant_id'],))
        writes.append(doc['grant_id'])
        if failure=='writer': raise ValueError('fixed writer failure')
    access.reservation_writer=writer
    if failure=='capacity':
        # Consume existing capacity through the same normal reservation first.
        access.reservation_writer=None
        assert access.invoke(g,packet,'first',simulate=answer)['status']=='returned'
        g,packet=grant(access,project,'second')
        access.reservation_writer=writer
    before=None
    with flow.ws.connection(readonly=True) as db:
        before=[db.execute('SELECT count(*) FROM '+table).fetchone()[0] for table in ('chain_model_links','model_receipts','fixed_transport_consumption')]
    if failure:
        with pytest.raises((ValueError,sqlite3.IntegrityError)):
            access.invoke(g,packet,'target',simulate=answer)
        with flow.ws.connection(readonly=True) as db:
            assert [db.execute('SELECT count(*) FROM '+table).fetchone()[0] for table in ('chain_model_links','model_receipts','fixed_transport_consumption')]==before
        assert writes==([g] if failure=='writer' else [])
    else:
        assert access.invoke(g,packet,'target',simulate=answer)['status']=='returned'
        assert access.invoke(g,packet,'target',simulate=lambda *_:pytest.fail('duplicate'))['status']=='returned'
        assert writes==[g]
        with flow.ws.connection(readonly=True) as db:
            assert db.execute('SELECT count(*) FROM fixed_transport_consumption').fetchone()[0]==1
