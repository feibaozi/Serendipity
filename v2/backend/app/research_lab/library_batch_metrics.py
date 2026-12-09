"""Local batch I/O observations; no sampler thread and no private values in metrics."""
from contextlib import contextmanager
from contextvars import ContextVar
from time import perf_counter
import psutil

_current=ContextVar('library_batch_io',default=None)

def _sample(value):
    value['sampled_peak_rss_bytes']=max(value['sampled_peak_rss_bytes'],psutil.Process().memory_info().rss)

@contextmanager
def capture(value):
    value.update(decode_bytes=0,decode_batches=0,decoded_rows=0,verification_bytes=0,verification_count=0,
        repeated_verification_bytes=0,sampled_peak_rss_bytes=0,memory_basis='sampled_process_rss_not_attributed_stage_peak',
        byte_basis='arrow_decoded_batches_and_full_source_digest_bytes',elapsed_seconds=0.)
    token=_current.set((value,set()));started=perf_counter();_sample(value)
    try:yield value
    finally:
        value['elapsed_seconds']=perf_counter()-started;_sample(value);_current.reset(token)

def decode(batch):
    current=_current.get()
    if current is not None:
        value,_=current;value['decode_bytes']+=batch.nbytes;value['decode_batches']+=1;value['decoded_rows']+=batch.num_rows;_sample(value)

def verify(path,size):
    current=_current.get()
    if current is not None:
        value,seen=current;value['verification_bytes']+=size;value['verification_count']+=1
        if str(path) in seen:value['repeated_verification_bytes']+=size
        seen.add(str(path));_sample(value)

def action(stage,action_id=None):
    current=_current.get()
    if current is not None:current[0].update(stage=stage,action_id=action_id)
