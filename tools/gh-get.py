#!/usr/bin/env python3
"""Fetch files out of the kernel repo (api.github.com, since raw.githubusercontent is blocked).

usage: gh-get.py PATH [PATH ...]      -- writes to ./<basename>
"""
import base64
import json
import os
import sys
import urllib.request

REPO = os.environ.get("GH_REPO", "iola1999/hackios-xnu-kernel")
REF = os.environ.get("GH_REF", "k90-port")


def get(path, out_dir="."):
    url = "https://api.github.com/repos/%s/contents/%s?ref=%s" % (REPO, path, REF)
    req = urllib.request.Request(url, headers={"User-Agent": "x"})
    d = json.load(urllib.request.urlopen(req, timeout=90))
    data = base64.b64decode(d["content"])
    out = os.path.join(out_dir, os.path.basename(path))
    with open(out, "wb") as f:
        f.write(data)
    print("%-60s -> %s (%d bytes)" % (path, out, len(data)))
    return out


if __name__ == "__main__":
    for p in sys.argv[1:]:
        get(p)
