import sqlite3
import json
from app.news_policy.workbench_activity import activity


def test_activity_requires_unexpired_same_scope_lease():
    c=sqlite3.connect(':memory:');c.row_factory=sqlite3.Row
    c.executescript('''CREATE TABLE news_event_profile_v2(news_id,status,lease_until);
    CREATE TABLE news_screening_task_v2(news_id,task_key,status,lease_until);
    CREATE TABLE news_screening_run_v2(run_key,result_json);''')
    c.execute('INSERT INTO news_screening_run_v2 VALUES (?,?)',('r',json.dumps({'task_keys':['a','b','q']})))
    for key,status,lease in [('a','running',110),('b','running',90),('q','queued',200),('outside','running',200)]:
        c.execute('INSERT INTO news_screening_task_v2 VALUES (?,?,?,?)',('n',key,status,lease))
    trace={'news_id':'n','run_key':'r','stages':[{'key':'source','status':'not_recorded'}],
           'navigation_jobs':[{'status':'running'}]}
    result=activity(c,trace,now=100)
    assert result['active_leases']==1 and result['expired_leases']==1
    assert result['unverified_running']==1 and result['auto_refresh']
    result=activity(c,trace,now=120)
    assert result['active_leases']==0 and not result['auto_refresh']
    c.execute("INSERT INTO news_event_profile_v2 VALUES ('n','running',200)")
    trace['stages'][0]['status']='scope_mismatch'
    assert not activity(c,trace,now=120)['auto_refresh']
    c.close()


def test_shared_activity_requires_verified_scope():
    from app.news_policy.traversal import digest
    c=sqlite3.connect(':memory:');c.row_factory=sqlite3.Row
    c.executescript('''CREATE TABLE news_event_profile_v2(news_id,status,lease_until);
    CREATE TABLE news_screening_task_v2(news_id,task_key,status,lease_until);
    CREATE TABLE news_screening_run_v2(run_key,result_json);
    CREATE TABLE news_routing_scope_v2(news_id,route_key,input_json);
    CREATE TABLE news_driver_eligibility_v2(news_id,input_hash,status,lease_until);''')
    scope={'targeted_run_key':'r','eligibility_input_hash':'h','driver_ids':{}}
    c.execute('INSERT INTO news_routing_scope_v2 VALUES (?,?,?)',('n',digest(scope),json.dumps(scope)))
    c.execute("INSERT INTO news_driver_eligibility_v2 VALUES ('n','h','running',200)")
    trace={'news_id':'n','run_key':'r','stages':[{'key':'source','status':'not_recorded'}],
           'navigation_jobs':[],'shared':{'status':'running','drivers':[]}}
    assert activity(c,trace,now=100)['active_leases']==1
    c.execute("UPDATE news_routing_scope_v2 SET route_key='changed'")
    assert activity(c,trace,now=100)['active_leases']==0
    c.close()
