"""Fixed-code worker; not a general code execution sandbox."""
import json
from pathlib import Path
import sys
import time


def main():
    directory = Path(sys.argv[1])
    while not (directory/'go').exists(): time.sleep(.02)
    import pandas as pd
    from .baseline import analyze, samples
    from .execution import digest, validate_spec, write_json
    from .reporting import build_bundle, render_report
    from .admission import ASSOCIATION, DESCRIPTION
    resolved = json.loads((directory/'resolved.json').read_text(encoding='utf-8'))
    spec = resolved['spec']; validate_spec(spec)
    for name, sha in resolved['code'].items():
        if Path(name).name != name or digest(Path(__file__).parent/name) != sha:
            raise ValueError('execution code changed after resolution')
    if digest(directory/'snapshot.parquet') != resolved['snapshot_sha256']:
        raise ValueError('snapshot integrity failure')
    from . import registered_table_execution as registered
    if spec['method']==registered.METHOD:
        from .planning import seal
        registered.run(directory/'snapshot.parquet',spec,directory/'staging',
            code_ref=seal(resolved['code']),plan_binding=resolved.get('plan_binding'))
        return
    frame = pd.read_parquet(directory/'snapshot.parquet')
    if sorted(frame.stock_code.unique()) != sorted(spec['symbols']):
        raise ValueError('population inconsistent')
    stage = directory/'staging'
    if spec['method']==DESCRIPTION:
        from .description import analyze as describe
        from .description_reporting import build_bundle as describe_bundle,render_report as describe_report
        from .planning import seal
        result,observations=describe(frame,spec['calendar'],source_ref=dict(snapshot_sha256=resolved['snapshot_sha256'],
            execution_code_ref=seal(resolved['code']),availability=spec['availability']))
        observations.to_parquet(stage/'observations.parquet',index=False)
        bundle=describe_bundle(result);report=describe_report(bundle)
    elif spec['method']==ASSOCIATION:
        result = analyze(frame, spec['calendar'])
        sample, _ = samples(frame, spec['calendar'])
        sample.to_parquet(stage/'samples.parquet', index=False)
        bundle = build_bundle(result);report=render_report(bundle,sample)
    else:raise ValueError('unsupported method')
    write_json(stage/'result.json', result)
    write_json(stage/'bundle.json', bundle)
    (stage/'report.html').write_text(report, encoding='utf-8')


if __name__ == '__main__': main()
