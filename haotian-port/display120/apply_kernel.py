"""Apply after the existing haotian display overlay; independent of buttons/audio.

Adds opt-in, bounded read-only rate evidence. Does not change panel packets,
display MMIO writes, framebuffer pacing, or claim a hardware refresh fix.
"""
import hashlib
import json
from pathlib import Path
import sys

EXPECTED = '238498506652fb1a0bf9f3259ce1be53a94aef27ccdcd8cb572afb71a0c9561d'

def main():
    root = Path(sys.argv[1]).resolve()
    replacement = Path(__file__).with_name('haotian_panel_mode.inc').read_text(encoding='utf-8')
    changes = []
    for tree in ('xnu/files', 'xnu-src/xnu-12377.121.6'):
        path = root/tree/'iokit/Kernel/haotian_panel_mode.inc'
        source = path.read_text(encoding='utf-8')
        assert 'gPanelRateTrace' not in source, 'rate overlay already applied'
        digest = hashlib.sha256(source.encode()).hexdigest()
        assert digest == EXPECTED, f'display baseline changed: {path}: {digest}'
        changes.append((path, digest))
    for path, digest in changes:
        path.write_text(replacement,encoding='utf-8')
        print(json.dumps({'path':str(path),'before_sha256':digest,
                          'after_sha256':hashlib.sha256(replacement.encode()).hexdigest()}))

if __name__ == '__main__':
    main()
