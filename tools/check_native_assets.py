"""Check locally supplied, separately licensed native Android dependencies."""
import hashlib
import json
from pathlib import Path
import sys

if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    manifest = json.loads((root / 'app/native-assets.json').read_text(encoding='utf-8'))
    failures = []
    for name, expected in manifest.items():
        asset = root / 'app' / name
        if not asset.is_file():
            failures.append('Missing: app/' + name)
        elif hashlib.sha256(asset.read_bytes()).hexdigest() != expected:
            failures.append('SHA256 mismatch: app/' + name)
    if failures:
        print('\n'.join(failures), file=sys.stderr)
        print('See docs/NATIVE_DEPENDENCIES.md. Native binaries and models are external dependencies, not included in the public source package.', file=sys.stderr)
        sys.exit(1)
    print('All 8 external native assets match the compatibility manifest.')
