"""Fixed synthetic operators only; the host assigns resource limits before GO."""
import json
from pathlib import Path
import sys


def main():
    if sys.stdin.buffer.readline() != b'GO\n':
        raise ValueError('missing host gate')
    # -I ignores environment-provided import paths. This is the maintained source.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from app.research_lab import prototype
    from app.research_lab.planning import canonical, seal
    source = Path.cwd() / 'input.json'
    if source.stat().st_size > prototype.INPUT_LIMITS['max_input_bytes'] + 32768:
        raise ValueError('synthetic input envelope too large')
    envelope = json.loads(source.read_text(encoding='utf-8'))
    spec = prototype.validate(envelope['prototype'])
    if prototype.identity(spec) != envelope['core_identity'] or seal(spec.model_dump()) != envelope['request_hash']:
        raise ValueError('synthetic input identity changed')
    result = prototype.evaluate(spec)
    encoded = canonical(result).encode('utf-8')
    if len(encoded) > prototype.MAX_RECEIPT_BYTES:
        raise ValueError('synthetic receipt too large')
    sys.stdout.buffer.write(encoded)
    sys.stdout.buffer.flush()


if __name__ == '__main__':
    main()
