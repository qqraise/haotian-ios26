"""Explicit opt-in haotian GPIO6 pull-up overlay; leaves legacy behavior intact."""
import hashlib
import json
from pathlib import Path
import sys

def transform(text):
    marker = '#include "haotian_volup.inc"'
    assert marker not in text, 'volume-up overlay already applied'
    anchor = '/* Step 4 for the pin: it is volume up only if it is an input with a pull-up, and switched on. */'
    assert text.count(anchor) == 1
    text = text.replace(anchor, marker+'\n\n'+anchor)
    anchor = '\tmode = c[0] & 3;'
    assert text.count(anchor) == 1
    text = text.replace(anchor, '\tif (!haotian_volup_prepare(c, &status)) { return; }\n'+anchor)
    # The original comment describes the default; clearly mark the opt-in exception.
    text = ('/* Haotian overlay: buttons_volup_pullup=1 permits the verified GPIO6 bias\n'
            ' * correction in haotian_volup.inc. The original read-only description below\n'
            ' * applies when this argument is absent. */\n'+text)
    return text

def main():
    root = Path(sys.argv[1]).resolve()
    include = Path(__file__).with_name('haotian_volup.inc').read_bytes()
    paths = [root/tree/'bsd/dev/annibale/annibale_buttons.c' for tree in
             ('xnu/files','xnu-src/xnu-12377.121.6')]
    changes = [(p,p.read_bytes(),transform(p.read_text())) for p in paths]
    for p,before,after in changes:
        p.write_text(after)
        p.with_name('haotian_volup.inc').write_bytes(include)
        print(json.dumps({'path':str(p),'before_sha256':hashlib.sha256(before).hexdigest(),
                          'after_sha256':hashlib.sha256(p.read_bytes()).hexdigest()}))

if __name__ == '__main__': main()
