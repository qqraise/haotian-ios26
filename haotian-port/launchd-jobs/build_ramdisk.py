#!/usr/bin/env python3
"""A RAM disk for haotian with iOS's own services registered and, if given, the radio's firmware in fw/.

usage: build_ramdisk.py --ramdisk IN.apfs --stock-cache launchd.plist --features DIR --mkapfs mkapfs.py
                        [--programs LIST | --rootfs DIR] [--fw-dir DIR --cmdline "..."]
                        [--sensors-dir DIR] [--patch-tcs3720-als] [--audio-hal overlay|builtin]
                        [--identity v57] [--gpu-fw FILE --air-lib FILE] --output OUT.apfs

Everything of IN.apfs is kept byte for byte, modes and owners too, except what this has to change: the jobs
(restore_jobs.py), with --fw-dir the fw/ files, and the data volume template's lines for both. The result is
read back and compared before it is left in place. mkapfs.py is upstream's
(iola1999/hackios-xnu-userland tools/apfs/mkapfs.py). Inputs and output hold Apple's and the vendor's files:
keep them local. Nothing here touches the phone.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "build-preflight"))
sys.path.insert(0, str(HERE.parents[1] / "tools"))
from apfs_reader import Container           # noqa: E402
import gpu_inputs                           # noqa: E402
import restore_jobs                         # noqa: E402

DIRECTORY, FILE, LINK = 4, 8, 10

# What installd, SpringBoard and the containers of applications need on the data volume (upstream's
# userland/var.skel.extra). init makes a missing directory and leaves one that is there as it is.
SKELETON = [
    "d\t755\t501\t501\t/private/var/mobile/Library/MobileInstallation",
    "d\t755\t501\t501\t/private/var/mobile/Library/SpringBoard",
    "d\t755\t501\t501\t/private/var/mobile/Containers/Data/Application",
    "d\t755\t501\t501\t/private/var/mobile/Containers/Shared/AppGroup",
    "d\t755\t501\t501\t/private/var/mobile/Library/SyncedPreferences",
    "d\t755\t205\t205\t/private/var/db/locationd",
    "d\t755\t501\t501\t/private/var/mobile/Library/Location",
    # annibalemetal_prewarm.inc reads/writes these two persistent shader caches; init_mount.inc
    # restore_var() creates them too for volumes the template does not cover.
    "d\t777\t0\t0\t/private/var/db/annibale-pipeharvest",
    "d\t777\t0\t0\t/private/var/db/annibale-nircache",
]
# configd gives an interface that appears after the first boot a network service only with this preference
# set (upstream package.py WIFI_CONTROL): without it en0 never asks for an address.
WIFI_CONTROL = "com.apple.InterfaceNamer.control.plist"
WIFI_SKELETON = [
    "d\t755\t0\t0\t/private/var/preferences",
    "d\t755\t0\t0\t/private/var/preferences/SystemConfiguration",
    f"f\t644\t0\t0\t/private/var/preferences/SystemConfiguration/{WIFI_CONTROL}\t/fw/{WIFI_CONTROL}",
]
SENSOR_ROOTS = (
    "vendor/etc/sensors",
    "odm/etc/sensors",
    "mnt/vendor/persist/sensors",
)
SENSOR_REQUIRED = (
    "vendor/etc/sensors/sns_reg_config",
    "odm/etc/sensors/config/json.lst",
)
# Directories the ADSP apps_std / TFTP sensor paths expect on the writable data volume.
# The config files themselves stay in /fw/<android-relative-path> (in the RAM image mounted at
# /annibale after the flash-root switch) and are read through the existing TFTP fallback
# (/fw in annibale_tftp.inc) and through the vendor/odm symlinks below for FastRPC apps_std;
# no vendor blob is put in the RAM disk's persistent data volume or in git.
# persist stays a real writable tree; its top-level calibration files are seeded by init from /fw
# (etc/var.skel 'f' lines) so apps_std sees the phone's own calibration.
SENSOR_SKELETON = [
    "d\t755\t0\t0\t/private/var/annibale",
    "l\t/annibale/fw/vendor\t/private/var/annibale/vendor",
    "l\t/annibale/fw/odm\t/private/var/annibale/odm",
    "d\t755\t0\t0\t/private/var/annibale/persist",
    "d\t755\t0\t0\t/private/var/annibale/persist/sensors",
    "d\t755\t0\t0\t/private/var/annibale/persist/sensors/registry",
    "d\t755\t0\t0\t/private/var/annibale/persist/sensors/registry/registry",
]
SENSOR_PERSIST_PREFIX = "mnt/vendor/persist/sensors/"
TCS_ODM = "odm/etc/sensors/config/sm8750_tcs3720_fb.json"
TCS_PERSIST = ("mnt/vendor/persist/sensors/registry/registry/"
               "sm8750_tcs3720_fb.json.tcs3720_fb_platform.als.def_config")
TCS_ODM_FIELDS = {
    "display_brightness": "0", "residuals_enabled": "0.0",
    "a_time_us": "50000", "a_mode_cfg": "0.0",
}
TCS_PERSIST_FIELDS = {
    "display_brightness": "0", "residuals_enabled": "0",
    "a_time_us": "50000", "a_mode_cfg": "0",
}
SENSOR_MAX_BYTES = 64 * 1024 * 1024
SENSOR_FILE_MAX_BYTES = 16 * 1024 * 1024
SKELETON_LIMIT = 16384                      # init_mount.inc: static char skeleton[16384], read once


def preflight():
    spec = importlib.util.spec_from_file_location("preflight", HERE.parent / "wifi-peach-20261215/preflight.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def walk(volume, oid=None, prefix=""):
    """(path, kind, inode) of everything on the volume, a directory before what is in it."""
    if oid is None:
        oid = volume.lookup("/")[0]
    for name, child, kind in volume.dir_entries(oid):
        path = f"{prefix}/{name}"
        yield path, kind, volume.inode(child)
        if kind == DIRECTORY:
            yield from walk(volume, child, path)


def extract(volume, tree):
    before, manifest = {}, {}
    for path, kind, inode in walk(volume):
        out = tree / path.lstrip("/")
        line = f"{inode.mode:o}\t{inode.owner}\t{inode.group}\t{path.lstrip('/')}"
        if kind == DIRECTORY:
            out.mkdir()
            out.chmod(inode.mode & 0o7777)
            data = None
        elif kind == LINK:
            data = inode.symlink_target_bytes()
            out.symlink_to(os.fsdecode(data))
            line += "\t" + os.fsdecode(data)
        elif kind == FILE:
            data = inode.contents()
            out.write_bytes(data)
            out.chmod(inode.mode & 0o7777)
        else:
            raise ValueError(f"{path}: kind {kind} is not one a RAM disk of this port has")
        before[path] = (kind, inode.mode, inode.owner, inode.group, data)
        manifest[path] = line
    return before, manifest


def ensure_dir(path, mode=0o755):
    """Create a new staging directory (and missing parents) with explicit 0755 permissions.

    The umask of the build shell must not turn a new RAM disk directory into 0700/0750:
    040755 is the mode the other port's pack script had to repair for stage directories.
    Existing directories keep the mode read from the image.
    """
    path = Path(path)
    missing = []
    current = path
    while not current.exists():
        missing.append(current)
        current = current.parent
    for directory in reversed(missing):
        directory.mkdir()
        directory.chmod(mode)
    if not path.is_dir():
        raise SystemExit(f"{path}: expected a staging directory")


def add_staged_file(tree, rel, data, mode):
    """Put a checked build input at rel (no overwrite with different bytes)."""
    path = Path(tree) / rel
    ensure_dir(path.parent)
    if path.exists():
        if path.is_symlink() or not path.is_file() or path.read_bytes() != data:
            raise SystemExit(f"the RAM disk has another {rel} already")
        return False
    path.write_bytes(data)
    path.chmod(mode)
    return True


def patch_tcs3720_json(raw, fields):
    """Set def_config fields on the RAM-only copy of the Xiaomi 15 Pro TCS3720 ALS config.

    Without Android's mi_disp brightness/VSYNC feedback the stock display_brightness=255 and
    residuals_enabled=1 subtract a phantom full-brightness OLED leak and clamp indoor lux to 0.
    Both config and persist copies are patched identically to keep the registry and JSON sources
    consistent. The caller's source tree is never written.
    """
    doc = json.loads(raw.decode("utf-8"))
    if "tcs3720_fb_platform.als.def_config" in doc:
        section = doc["tcs3720_fb_platform.als.def_config"]
    else:
        section = doc.get("tcs3720_fb_platform", {}).get(".als", {}).get(".def_config")
    if not isinstance(section, dict):
        raise SystemExit("TCS3720 slot .def_config is not a mapping")
    for key, value in fields.items():
        entry = section.get(key)
        if not isinstance(entry, dict) or "data" not in entry:
            raise SystemExit(f"TCS3720 config has no string data value for {key}")
        entry["data"] = value
    return (json.dumps(doc, separators=(",", ":")) if "tcs3720_fb_platform.als.def_config" in doc
            else json.dumps(doc, indent=2)).encode("utf-8")


def patch_tcs3720_sensors(sensors):
    """Return patched sensor bytes and a before/after hash report (no source file is written)."""
    patched = dict(sensors)
    report = {}
    if TCS_ODM not in patched and TCS_PERSIST not in patched:
        raise SystemExit("--patch-tcs3720-als: the sensor tree has neither TCS3720 config")
    for rel, fields in ((TCS_ODM, TCS_ODM_FIELDS), (TCS_PERSIST, TCS_PERSIST_FIELDS)):
        if rel not in patched:
            continue
        before = patched[rel]
        after = patch_tcs3720_json(before, fields)
        patched[rel] = after
        report[rel] = {"fields": fields,
                       "before_sha256": hashlib.sha256(before).hexdigest(),
                       "after_sha256": hashlib.sha256(after).hexdigest()}
    return patched, report


def drop_audio_hal_mount(rc_text):
    """Remove the exec of audio_hal_mount from /etc/rc so init_mount.inc's prepare_bundle owns HAL.

    audio_hal_mount bind-mounts a directory holding only AnnibaleAudio.driver over Apple's HAL
    directory and hides AirPlayHalogen.driver and the other stock plugins. With this line removed
    init's own prepare_bundle() does the single-bundle mount instead.
    """
    kept, removed = [], 0
    for line in rc_text.splitlines(keepends=True):
        stripped = line.strip()
        if "audio_hal_mount" in stripped and not stripped.startswith("#"):
            removed += 1
            continue
        kept.append(line)
    if not removed:
        raise SystemExit("--audio-hal builtin: /etc/rc does not exec audio_hal_mount")
    return "".join(kept), removed


def sensor_skeleton(sensors):
    """var.skel lines for the sensor tree: symlink read-only roots, seed persist calibration."""
    lines = list(SENSOR_SKELETON)
    for rel in sorted(sensors):
        if not rel.startswith(SENSOR_PERSIST_PREFIX):
            continue
        name = rel[len(SENSOR_PERSIST_PREFIX):]
        if "/" not in name:
            lines.append(f"f\t644\t0\t0\t/private/var/annibale/persist/sensors/{name}\t/fw/{rel}")
    return lines


def add_skeleton(path, wanted):
    """Lines the template lacks, by their target; returns those added."""
    text = path.read_text()
    have = set()
    for line in text.splitlines():
        fields = line.split("\t")
        if fields[0] in ("d", "f") and len(fields) >= 5:
            have.add(fields[4])
        elif fields[0] == "l" and len(fields) == 3:
            have.add(fields[2])
    added = [line for line in wanted
             if (line.split("\t")[2] if line.startswith("l\t") else line.split("\t")[4]) not in have]
    if added:
        text += ("" if text.endswith("\n") else "\n") + "\n".join(added) + "\n"
        if len(text.encode()) >= SKELETON_LIMIT:
            raise ValueError(f"etc/var.skel would be {len(text.encode())} bytes; init reads {SKELETON_LIMIT - 1}")
        path.write_text(text)
    return added


def sensor_relative_path(rel):
    return not rel.startswith("/") and all(part not in ("", ".", "..") for part in rel.split("/"))


def sensor_ancestor_or_root(rel):
    return any(rel == allowed or allowed.startswith(rel + "/") or rel.startswith(allowed + "/")
               for allowed in SENSOR_ROOTS)


def read_sensor_files(directory):
    """Read the local Android sensor trees to be served from /fw/<relative path>.

    Only the three Android roots the ADSP sensors PD uses are accepted. The local
    calibration/persist tree stays local and is never written to git; this function
    only checks layout/bounds and returns bytes keyed by the relative POSIX path.
    """
    if directory.is_symlink() or not directory.is_dir():
        raise SystemExit(f"--sensors-dir is not a real directory: {directory}")
    files = {}
    total = 0
    for root, dirs, names in os.walk(directory, followlinks=False):
        for name in dirs:
            path = Path(root) / name
            if path.is_symlink():
                raise SystemExit(f"--sensors-dir contains a symlink directory: {path}")
            rel = path.relative_to(directory).as_posix()
            if not sensor_relative_path(rel) or not sensor_ancestor_or_root(rel):
                raise SystemExit(f"--sensors-dir has a directory outside {SENSOR_ROOTS}: {rel}")
        for name in names:
            path = Path(root) / name
            if path.is_symlink() or not path.is_file():
                raise SystemExit(f"--sensors-dir contains a non-regular file: {path}")
            rel = path.relative_to(directory).as_posix()
            if not sensor_relative_path(rel) or not any(rel.startswith(allowed + "/") for allowed in SENSOR_ROOTS):
                raise SystemExit(f"--sensors-dir has a file outside {SENSOR_ROOTS}: {rel}")
            size = path.stat().st_size
            if size > SENSOR_FILE_MAX_BYTES:
                raise SystemExit(f"--sensors-dir file too large ({size} B): {rel}")
            total += size
            if total > SENSOR_MAX_BYTES:
                raise SystemExit(f"--sensors-dir exceeds {SENSOR_MAX_BYTES} bytes")
            files[rel] = path.read_bytes()
    for name in SENSOR_REQUIRED:
        if name not in files or not files[name]:
            raise SystemExit(f"--sensors-dir is missing required nonempty {name}")
    if not files:
        raise SystemExit("--sensors-dir has no sensor files")
    return files


def build(args):
    if args.output.exists():
        raise SystemExit(f"refusing to overwrite {args.output}")
    firmware = {}
    if args.fw_dir is not None:
        result = preflight().check(args.fw_dir, args.cmdline or "")
        if not result["ok"]:
            raise SystemExit("the radio would not come up with these files and arguments:\n  " +
                             "\n  ".join(result["errors"]))
        for warning in result["warnings"]:
            print("warning:", warning)
        firmware = {path.name: path.read_bytes() for path in sorted(args.fw_dir.iterdir())
                    if path.is_file() and path.name != "manifest.json"}     # read_firmware_fat.py's own record
        firmware[WIFI_CONTROL] = plistlib.dumps({"ConfigureNewInterfaces": True})
    sensors = read_sensor_files(args.sensors_dir) if args.sensors_dir is not None else {}
    tcs_report = None
    if args.patch_tcs3720_als:
        sensors, tcs_report = patch_tcs3720_sensors(sensors)
    gpu_added = {}
    try:
        if args.gpu_fw is not None:
            gpu_inputs.validate_zap_file(args.gpu_fw)
            gpu_added["fw/gen80000_zap.mbn"] = (args.gpu_fw.read_bytes(), 0o644)
        if args.air_lib is not None:
            gpu_inputs.validate_air_file(args.air_lib)
            gpu_added["lib/libannibaleair.dylib"] = (args.air_lib.read_bytes(), 0o644)
    except gpu_inputs.GpuInputError as exc:
        raise SystemExit(str(exc))

    volume = Container(str(args.ramdisk)).volumes()[0]
    with tempfile.TemporaryDirectory() as directory:
        tree = Path(directory) / "tree"
        tree.mkdir()
        before, manifest = extract(volume, tree)
        report = restore_jobs.restore(tree, args.stock_cache, args.features,
                                      restore_jobs.presence(args.programs, args.rootfs), args.allow,
                                      wifi=bool(firmware), identity=args.identity)
        changed = {"/xpc/launchd.plist", "/etc/var.skel"}
        audio_hal = {"mode": "overlay", "rc_lines_removed": 0}
        if args.audio_hal == "builtin":
            rc = tree / "etc/rc"
            if not rc.is_file():
                raise SystemExit("--audio-hal builtin: the RAM disk has no /etc/rc")
            if not (tree / "lib/AnnibaleAudio.driver").is_dir():
                raise SystemExit("--audio-hal builtin: the RAM disk has no lib/AnnibaleAudio.driver")
            new_rc, removed = drop_audio_hal_mount(rc.read_text(encoding="utf-8"))
            rc.write_text(new_rc, encoding="utf-8", newline="\n")
            changed.add("/etc/rc")
            audio_hal = {"mode": "builtin", "rc_lines_removed": removed}
        ensure_dir(tree / "fw")
        for name, data in firmware.items():
            path = tree / "fw" / name
            ensure_dir(path.parent)
            if path.exists() and path.read_bytes() != data:
                raise SystemExit(f"the RAM disk has another fw/{name} already")
            path.write_bytes(data)
            path.chmod(0o644)
        sensor_paths = set()
        for rel, data in sensors.items():
            path = tree / "fw" / rel
            ensure_dir(path.parent)
            if path.exists() and path.read_bytes() != data:
                raise SystemExit(f"the RAM disk has another fw/{rel} already")
            path.write_bytes(data)
            path.chmod(0o644)
            parts = Path("fw", rel).parts
            for end in range(1, len(parts) + 1):
                sensor_paths.add("/" + "/".join(parts[:end]))
        gpu_paths = set()
        for rel, (data, mode) in gpu_added.items():
            if add_staged_file(tree, rel, data, mode):
                parts = Path(rel).parts
                for end in range(1, len(parts) + 1):
                    gpu_paths.add("/" + "/".join(parts[:end]))
        skeleton = add_skeleton(tree / "etc/var.skel",
                                SKELETON + (WIFI_SKELETON if firmware else []) +
                                (sensor_skeleton(sensors) if sensors else []))

        listing = Path(directory) / "manifest.tsv"
        listing.write_text("\n".join(manifest.values()) + "\n")
        image = Path(directory) / "ramdisk.apfs"
        subprocess.run([sys.executable, str(args.mkapfs), "-z", "--plain", "fw", "-o", str(image),
                        f"annibale={tree},manifest={listing}"], check=True, stdout=subprocess.DEVNULL)

        after = {path: (kind, inode.mode, inode.owner, inode.group,
                        None if kind == DIRECTORY else inode.symlink_target_bytes() if kind == LINK else inode.contents())
                 for path, kind, inode in walk(Container(str(image)).volumes()[0])}
        for path, entry in before.items():
            if path not in after:
                raise AssertionError(f"{path} is gone")
            if after[path][:4] != entry[:4] or (path not in changed and after[path][4] != entry[4]):
                raise AssertionError(f"{path} changed")
        new = set(after) - set(before)
        expected = {f"/LaunchDaemons/{key.rsplit('/', 1)[-1]}" for key in
                    plistlib.loads(after["/xpc/launchd.plist"][4])["LaunchDaemons"]} | \
                   {f"/fw/{name}" for name in firmware} | {"/fw"} | sensor_paths | gpu_paths
        if new - expected:
            raise AssertionError(f"unexpected new files: {sorted(new - expected)[:5]}")
        for rel, (data, _mode) in gpu_added.items():
            if after["/" + rel][4] != data:
                raise AssertionError(f"{rel} did not survive")
        for rel, data in sensors.items():
            if after[f"/fw/{rel}"][4] != data:
                raise AssertionError(f"fw/{rel} did not survive")
        for key, job in plistlib.loads(after["/xpc/launchd.plist"][4])["LaunchDaemons"].items():
            name = f"/LaunchDaemons/{key.rsplit('/', 1)[-1]}"
            if name in new and plistlib.loads(after[name][4]) != job:
                raise AssertionError(f"{name} and the launchd cache disagree")
        for name, data in firmware.items():
            if after[f"/fw/{name}"][4] != data:
                raise AssertionError(f"fw/{name} did not survive")
        gpu_report = gpu_inputs.check_ramdisk(image)
        if not gpu_report["ok"]:
            raise SystemExit("the RAM disk lacks required annibale GPU inputs:\n  " +
                             "\n  ".join(gpu_report["errors"]))
        args.output.write_bytes(image.read_bytes())

    report.update({
        "source": {"bytes": args.ramdisk.stat().st_size, "sha256": digest(args.ramdisk)},
        "output": {"bytes": args.output.stat().st_size, "sha256": digest(args.output)},
        "entries_kept": len(before), "skeleton_added": skeleton,
        "firmware": {name: hashlib.sha256(data).hexdigest() for name, data in firmware.items()},
        "sensors": {rel: hashlib.sha256(data).hexdigest() for rel, data in sensors.items()},
        "tcs3720_als": tcs_report,
        "audio_hal": audio_hal,
        "gpu_inputs": gpu_report,
        "identity": args.identity,
        "tested_on_device": False,
    })
    return report


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--ramdisk", type=Path, required=True)
    parser.add_argument("--stock-cache", type=Path, required=True)
    parser.add_argument("--features", type=Path, required=True)
    parser.add_argument("--mkapfs", type=Path, required=True)
    where = parser.add_mutually_exclusive_group()
    where.add_argument("--programs", type=Path)
    where.add_argument("--rootfs", type=Path)
    parser.add_argument("--allow", action="append", default=[], metavar="WORD")
    parser.add_argument("--fw-dir", type=Path, help="the phone's own PEACH files (read_firmware_fat.py)")
    parser.add_argument("--cmdline", help="with --fw-dir: the payload's kernel arguments, checked against the files")
    parser.add_argument("--sensors-dir", type=Path,
                        help="local Android sensor tree (vendor/etc/sensors, odm/etc/sensors, mnt/vendor/persist/sensors)")
    parser.add_argument("--gpu-fw", type=Path,
                        help="phone's /odm/firmware/gen80000_zap.mbn; required in the RAM disk (or already in --ramdisk)")
    parser.add_argument("--air-lib", type=Path,
                        help="arm64e libannibaleair.dylib; required in the RAM disk (or already in --ramdisk)")
    parser.add_argument("--patch-tcs3720-als", action="store_true",
                        help="RAM-only TCS3720 ALS override (display_brightness=0, free-running 50 ms integration)")
    parser.add_argument("--audio-hal", choices=("overlay", "builtin"), default="overlay",
                        help="overlay: keep /etc/rc's whole-directory audio_hal_mount; builtin: drop it so init's prepare_bundle mounts AnnibaleAudio.driver alongside stock plugins")
    parser.add_argument("--identity", choices=("", "v57"), default="",
                        help="v57: inject CA_DISABLE_SECURE_INDICATOR=1 into backboardd and SpringBoard")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.fw_dir is not None and not args.cmdline:
        parser.error("--fw-dir needs --cmdline")
    report = build(args)
    args.output.with_suffix(".json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"{args.output}: {report['output']['bytes']} bytes, sha256 {report['output']['sha256']}; "
          f"{report['registered_before']} jobs were registered, {report['added']} added, "
          f"{len(report['firmware'])} firmware files, {len(report['sensors'])} sensor files")


if __name__ == "__main__":
    main()
