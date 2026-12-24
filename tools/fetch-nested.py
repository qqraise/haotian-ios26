#!/usr/bin/env python3
"""Fetch nested git submodules of an already-downloaded tree, without git.

codeload tarballs never carry submodules, and Mu_Basecore itself has nine of
them, so the tree has to be walked one level at a time.  github.com does not
resolve from this VM; api.github.com and codeload.github.com do.

usage: fetch-nested.py <owner/repo> <ref> <dest_root> [submodule_path ...]

With no paths, every submodule of <ref> is fetched.  Paths are matched against
the submodule path exactly as git records it.
"""
import base64
import io
import json
import os
import shutil
import sys
import tarfile
import urllib.request
from pathlib import Path

UA = {"User-Agent": "curl/8"}


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.load(r)


def gitmodules_urls(repo, ref, tree):
    gm = next((t for t in tree if t["path"] == ".gitmodules"), None)
    if gm is None:
        return {}
    blob = get(f"https://api.github.com/repos/{repo}/git/blobs/{gm['sha']}")
    text = base64.b64decode(blob["content"]).decode("utf-8", "replace")
    urls, path = {}, None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("path"):
            path = line.split("=", 1)[1].strip()
        elif line.startswith("url") and path:
            urls[path] = line.split("=", 1)[1].strip()
            path = None
    return urls


def owner_repo(url):
    u = url.strip()
    if u.endswith(".git"):
        u = u[:-4]
    return u.split("github.com/", 1)[1]


def fetch(repo, ref, dest_root, wanted):
    tree = get(f"https://api.github.com/repos/{repo}/git/trees/{ref}?recursive=1")
    subs = [t for t in tree.get("tree", []) if t.get("type") == "commit"]
    urls = gitmodules_urls(repo, ref, tree.get("tree", []))
    print(f"{repo}@{ref[:12]}: {len(subs)} submodules")
    for t in subs:
        path, sha = t["path"], t["sha"]
        if wanted and path not in wanted:
            print(f"  skip  {path}")
            continue
        dest = Path(dest_root) / path
        if dest.is_dir() and any(dest.iterdir()):
            print(f"  have  {path}")
            continue
        sub = owner_repo(urls.get(path, ""))
        if not sub:
            print(f"  !!    {path}: no url in .gitmodules")
            continue
        url = f"https://codeload.github.com/{sub}/tar.gz/{sha}"
        req = urllib.request.Request(url, headers=UA)
        try:
            with urllib.request.urlopen(req, timeout=900) as r:
                data = r.read()
        except Exception as e:
            print(f"  FAIL  {path}: {e}")
            continue
        dest.mkdir(parents=True, exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(data)) as tf:
            for m in tf.getmembers():
                parts = m.name.split("/", 1)
                if len(parts) < 2:
                    continue
                m.name = parts[1]
                tf.extract(m, dest)
        n = sum(1 for _ in dest.rglob("*") if _.is_file())
        print(f"  ok    {path}  <- {sub}@{sha[:12]}  ({n} files)")


def main():
    if len(sys.argv) < 4:
        print(__doc__)
        return 2
    repo, ref, dest_root = sys.argv[1], sys.argv[2], sys.argv[3]
    wanted = set(sys.argv[4:])
    fetch(repo, ref, dest_root, wanted)
    return 0


if __name__ == "__main__":
    sys.exit(main())
