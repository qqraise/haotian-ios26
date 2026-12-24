#!/usr/bin/env python3
"""Resolve the pinned commit of every git submodule of a GitHub repo.

codeload tarballs do not carry submodules, and plain `git clone` is not
reachable from this VM (github.com resolves to a bogus IP), so the submodule
commits have to come from the REST API and then be fetched via codeload.

usage: gh-submods.py <owner/repo> [ref]
"""
import json
import sys
import urllib.request


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "curl/8"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def main():
    repo = sys.argv[1]
    ref = sys.argv[2] if len(sys.argv) > 2 else "main"
    tree = get(f"https://api.github.com/repos/{repo}/git/trees/{ref}?recursive=1")
    print("truncated:", tree.get("truncated"))
    subs = [t for t in tree.get("tree", []) if t.get("type") == "commit"]
    if not subs:
        print("no submodules found")
        return 0
    # map path -> url from .gitmodules (blob in the same tree)
    gm = None
    for t in tree.get("tree", []):
        if t["path"] == ".gitmodules":
            gm = t["sha"]
            break
    urls = {}
    if gm:
        blob = get(f"https://api.github.com/repos/{repo}/git/blobs/{gm}")
        import base64
        text = base64.b64decode(blob["content"]).decode("utf-8", "replace")
        path = None
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("path"):
                path = line.split("=", 1)[1].strip()
            elif line.startswith("url") and path:
                urls[path] = line.split("=", 1)[1].strip()
                path = None
    for t in subs:
        print(f"{t['path']}\t{t['sha']}\t{urls.get(t['path'], '?')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
