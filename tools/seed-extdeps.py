#!/usr/bin/env python3
"""Seed the three external dependencies Mu_Basecore declares, without github.com.

The descriptors live in Mu_Basecore:
  BaseTools/Bin/basetoolsbin_ext_dep.yaml   name=Mu-Basetools    type=web    sha256 aaf06542...
  BaseTools/Bin/nasm_ext_dep.yaml           name=mu_nasm         type=nuget
  CryptoPkg/Binaries/OneCrypto_ext_dep.json name=onecrypto-bin   type=web    sha256 c42f8d95...

edk2toolext puts each dependency in <descriptor_dir>/<name>_extdep/ and its
verify() only checks that <contents_dir>/extdep_state.yaml parses and carries
the descriptor's version.  So the files can be placed by hand; what matters is
that the payloads are the real ones.

github.com does not resolve from this VM, so the two `web` payloads are pulled
through api.github.com with `Accept: application/octet-stream`, which redirects
to objects.githubusercontent.com.  The nuget payload comes from the Azure feed,
which is reachable directly.

usage: seed-extdeps.py [repo_root]   (default: ~/udada)
"""
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else str(Path.home() / "udada"))
MB = ROOT / "Mu_Basecore"
UA = {"User-Agent": "curl/8"}


def api_get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


def download(url, dest, accept=None, expect_sha=None):
    hdr = dict(UA)
    if accept:
        hdr["Accept"] = accept
    req = urllib.request.Request(url, headers=hdr)
    h = hashlib.sha256()
    with urllib.request.urlopen(req, timeout=600) as r, open(dest, "wb") as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
            f.write(chunk)
    got = h.hexdigest()
    if expect_sha and got != expect_sha:
        raise SystemExit(f"sha256 mismatch for {url}\n  expected {expect_sha}\n  got      {got}")
    return got


def write_state(contents_dir: Path, version: str):
    contents_dir.mkdir(parents=True, exist_ok=True)
    (contents_dir / "extdep_state.yaml").write_text(f"version: {version}\n", encoding="utf-8")


def reset(p: Path):
    if p.exists():
        shutil.rmtree(p)


def seed_basetools():
    desc = MB / "BaseTools/Bin/basetoolsbin_ext_dep.yaml"
    contents = desc.parent / "Mu-Basetools_extdep"
    tgz = Path("/tmp/bt.tar.gz")
    if not tgz.is_file():
        rel = api_get("https://api.github.com/repos/microsoft/mu_basecore/releases/tags/"
                      "v2026080000.0.0-rc0")
        asset = next(a for a in rel["assets"] if a["name"].endswith(".tar.gz"))
        download(f"https://api.github.com/repos/microsoft/mu_basecore/releases/assets/{asset['id']}",
                 tgz, accept="application/octet-stream",
                 expect_sha="aaf0654218f1705c25d2109de8e6040f8615b71bfdc0fcfb3ae27616f949a8a0")
    reset(contents)
    contents.mkdir(parents=True)
    # internal_path is /basetools/ -> that subtree becomes contents_dir
    with tarfile.open(tgz) as t:
        members = [m for m in t.getmembers() if m.name.startswith("basetools/")]
        for m in members:
            m.name = m.name[len("basetools/"):]
            if not m.name:
                continue
            t.extract(m, contents)
    write_state(contents, "v2026080000.0.0-rc0")
    hosts = sorted(p.name for p in contents.iterdir() if p.is_dir())
    print(f"Mu-Basetools   -> {contents}  hosts={hosts}")


def seed_onecrypto():
    desc = MB / "CryptoPkg/Binaries/OneCrypto_ext_dep.json"
    contents = desc.parent / "onecrypto-bin_extdep"
    rel = api_get("https://api.github.com/repos/microsoft/mu_crypto_release/releases/tags/"
                  "v1.1.2-OneCrypto")
    asset = next(a for a in rel["assets"] if a["name"] == "OneCrypto-Accelerated.zip")
    z = Path("/tmp/onecrypto.zip")
    download(f"https://api.github.com/repos/microsoft/mu_crypto_release/releases/assets/{asset['id']}",
             z, accept="application/octet-stream",
             expect_sha="c42f8d950b5546a062e3c652f3a23c4d12bbfa8a40d967a02367c5d614763661")
    reset(contents)
    contents.mkdir(parents=True)
    with zipfile.ZipFile(z) as f:
        f.extractall(contents)          # internal_path is "/"
    write_state(contents, "1.1.2")
    top = sorted(p.name for p in contents.iterdir())
    print(f"onecrypto-bin  -> {contents}  top={top}")


def seed_nasm():
    desc = MB / "BaseTools/Bin/nasm_ext_dep.yaml"
    contents = desc.parent / "mu_nasm_extdep"
    idx = api_get("https://pkgs.dev.azure.com/projectmu/mu/_packaging/Basetools-Binary/nuget/v3/index.json")
    base = next(r["@id"] for r in idx["resources"]
                if r.get("@type", "").startswith("PackageBaseAddress"))
    pkg = "mu_nasm"
    ver = "20016.1.1"
    url = f"{base}{pkg}/{ver}/{pkg}.{ver}.nupkg"
    nupkg = Path("/tmp/mu_nasm.nupkg")
    download(url, nupkg)
    reset(contents)
    contents.mkdir(parents=True)
    with zipfile.ZipFile(nupkg) as f:
        f.extractall(contents)
    write_state(contents, ver)
    top = sorted(p.name for p in contents.iterdir())
    print(f"mu_nasm        -> {contents}  top={top}")


def main():
    seed_basetools()
    seed_onecrypto()
    seed_nasm()
    print("\nstate files:")
    for p in sorted(ROOT.rglob("*_extdep/extdep_state.yaml")):
        print("  ", p, "->", p.read_text().strip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
