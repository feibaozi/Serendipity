"""One author-selected distinct-key rule, streamed into the batch's private SQLite set."""
import re
from datetime import date
from time import perf_counter
import pyarrow as pa
import pyarrow.parquet as pq
from . import library_batch as b, library_qualification as q, library_metadata, catalogue_profile as profile, team_dispatch


class Partial(ValueError):
    def __init__(self,code):self.code=code;super().__init__(code)

def _batches(parquet,row_group,columns):
    return parquet.iter_batches(batch_size=512,row_groups=[row_group],columns=columns,use_threads=False)


def advance(root,db,batch_id):
    p=b.plan(db,batch_id);g=p['generation']
    if not g or g['complete'] or (p['control']!='active' and g.get('reading_group') is None):return False
    spec=b.Batch.model_validate(p['spec']);rule=spec.generation;source=spec.source
    started=perf_counter()
    q._gate(root,p['context']['scope'])
    metadata=library_metadata.discover(source.candidate_id);policy=q._policy(root,source.candidate_id)
    files=q._files(policy,metadata['item'],rule);before=q._identity(files)
    verify_bytes=sum(x['bytes'] for x in before)
    with db,team_dispatch._write(db):
        fresh=b.plan(db,batch_id)
        fresh['generation']['verification_bytes']+=verify_bytes;fresh['generation']['verification_count']+=1
        b._save_plan(db,fresh,dict(op='generation_verified',verification_bytes=verify_bytes))
        db.execute('CREATE TABLE IF NOT EXISTS library_batch_objects(batch_id TEXT NOT NULL,object_value TEXT COLLATE BINARY NOT NULL,PRIMARY KEY(batch_id,object_value))')
    if g['phase']=='scan' and g['file']<len(files):
        path=files[g['file']][0];columns=list(dict.fromkeys([source.symbol_field,source.date_field]))
        with pq.ParquetFile(path) as parquet:
            schema=parquet.schema_arrow
            if set([*columns,*source.fields])-set(schema.names):raise ValueError('selected profile field is absent from registered snapshot')
            integer=pa.types.is_integer(schema.field(source.date_field).type)
            if integer and source.timestamp_transform is None:raise ValueError('integer date keys require an explicit unit and timezone transform')
            if not integer and source.timestamp_transform is not None:raise ValueError('timestamp transform supplied for a noninteger date key')
            if g['row_group']<parquet.num_row_groups:
                group=parquet.metadata.row_group(g['row_group'])
                size=sum(group.column(i).total_uncompressed_size for i in range(group.num_columns) if group.column(i).path_in_schema in columns)
                if size>profile.MAX_ROW_GROUP_BYTES:raise Partial('row_group_byte_limit')
                # Each key insertion is a short transaction. An unfinished row group may be
                # decoded again after a crash; committed cursor groups never are. UNIQUE
                # prevents duplicate keys, and no parts exist until the full scan is verified.
                with db,team_dispatch._write(db):
                    fresh=b.plan(db,batch_id);state=fresh['generation']
                    key=[g['file'],g['row_group']]
                    if fresh['control']!='active' and state.get('reading_group')!=key:return True
                    repeated=state.get('reading_group')==key
                    state['reading_group']=key;state['read_attempts']=state.get('read_attempts',0)+1
                    if repeated:state['repeated_row_groups']=state.get('repeated_row_groups',0)+1
                    b._save_plan(db,fresh,dict(op='generation_read_started',file=g['file'],row_group=g['row_group'],repeated=repeated))
                chunks=iter(_batches(parquet,g['row_group'],columns));invalid=0
                while True:
                    # Gate before asking Arrow for the next decoded batch.
                    q._gate(root,p['context']['scope']);q._policy(root,source.candidate_id)
                    try:chunk=next(chunks)
                    except StopIteration:break
                    from . import library_batch_metrics
                    library_batch_metrics.decode(chunk)
                    if chunk.nbytes>profile.MAX_BATCH_BYTES:
                        with db,team_dispatch._write(db):
                            fresh=b.plan(db,batch_id);state=fresh['generation']
                            state['rows_decoded']+=chunk.num_rows;state['decode_bytes']+=chunk.nbytes
                            state['elapsed_seconds']+=perf_counter()-started
                            if repeated:state['repeated_decode_bytes']=state.get('repeated_decode_bytes',0)+chunk.nbytes
                            b._save_plan(db,fresh,dict(op='generation_decode_rejected',rows_decoded=chunk.num_rows,decode_bytes=chunk.nbytes))
                        raise Partial('batch_byte_limit')
                    objects=[];invalid_chunk=0
                    for row in chunk.to_pylist():
                        value=row[source.symbol_field];raw=row[source.date_field]
                        try:day=q._epoch_date(raw,source.timestamp_transform) if integer and raw is not None else profile._day(raw)
                        except (TypeError,ValueError,OverflowError,OSError):day=None
                        if day is None:invalid_chunk+=1;continue
                        if not date.fromisoformat(rule.start)<=day<=date.fromisoformat(rule.end):continue
                        if not isinstance(value,str) or re.fullmatch(r'[A-Za-z0-9_.-]{1,64}',value) is None:invalid_chunk+=1;continue
                        objects.append((batch_id,value))
                    invalid+=invalid_chunk
                    with db,team_dispatch._write(db):
                        db.executemany('INSERT OR IGNORE INTO library_batch_objects VALUES(?,?)',objects)
                        fresh=b.plan(db,batch_id);state=fresh['generation']
                        state['rows_decoded']+=chunk.num_rows;state['decode_bytes']+=chunk.nbytes;state['invalid_keys']+=invalid_chunk
                        if repeated:state['repeated_decode_bytes']=state.get('repeated_decode_bytes',0)+chunk.nbytes
                        b._save_plan(db,fresh,dict(op='generation_chunk',rows_decoded=chunk.num_rows,decode_bytes=chunk.nbytes,invalid_keys=invalid_chunk))
                if q._identity(files)!=before:raise ValueError('library source changed during qualification')
                with db,team_dispatch._write(db):
                    fresh=b.plan(db,batch_id);state=fresh['generation']
                    if (state['file'],state['row_group'])!=(g['file'],g['row_group']):raise ValueError('library generation cursor changed')
                    state['row_group']+=1;state['reading_group']=None
                    state['verification_bytes']+=verify_bytes;state['verification_count']+=1;state['elapsed_seconds']+=perf_counter()-started
                    if invalid and spec.on_error in ('pause','stop'):fresh['control']='paused';state['issue']='invalid_generated_keys'
                    b._save_plan(db,fresh,dict(op='generation_row_group',file=g['file'],row_group=g['row_group']))
                return True
        with db,team_dispatch._write(db):
            fresh=b.plan(db,batch_id);fresh['generation']['file']+=1;fresh['generation']['row_group']=0
            b._save_plan(db,fresh,dict(op='generation_next_file'))
        return True
    with db,team_dispatch._write(db):
        fresh=b.plan(db,batch_id);state=fresh['generation']
        if fresh['control']!='active':return True
        if state['phase']=='scan':state['phase']='expand'
        rows=db.execute('SELECT object_value FROM library_batch_objects WHERE batch_id=? AND (? IS NULL OR object_value>?) ORDER BY object_value LIMIT ?',
            (batch_id,state['cursor'],state['cursor'],rule.group_size)).fetchall()
        if not rows:
            state['complete']=True;state['phase']='complete'
            if fresh['part_count']==0:
                state['issue']='empty_generated_set'
                if spec.on_empty in ('pause','stop'):fresh['control']='paused'
        else:
            window=rule.windows[state['window']]
            b.new_part(db,fresh,dict(label='generated-'+str(fresh['part_count']),symbols=[r[0] for r in rows],start=window.start,end=window.end),origin=dict(rule_binding=fresh['version'],group_after=state['cursor'],window=state['window']))
            state['window']+=1
            if state['window']==len(rule.windows):state['cursor']=rows[-1][0];state['window']=0
        state['elapsed_seconds']+=perf_counter()-started
        b._save_plan(db,fresh,dict(op='generation_expanded'))
    return True
