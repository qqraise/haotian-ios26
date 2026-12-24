"""Disable background ktrace (tailspind) by default on the DEVELOPMENT kernel.

The xuanyuan iOS 27.2 port (Chiron525/ios-27.2-on-xiaomi15ultra, Boot 444 /
Wave 85) disables background tailspind ktrace unless ktrace-bg=1 is passed.
A background tailspind session costs a 100 MiB kdebug buffer plus 10 ms
full-system kperf PET sampling; foreground ktrace, Instruments, sample and
spindump are unaffected, and tailspind still receives a clean status instead
of spinning.

This overlay applies the same opt-in gate to Apple xnu-12377.121.6's
bsd/kern/kern_ktrace.c: ktrace_init_background registers the tool without
sending the notification, ktrace_promote_background declines promotion, and
a registered background tool may not configure ktrace directly unless
ktrace-bg=1 is present.

usage: apply_kernel.py <kernel-tree>
"""
from pathlib import Path
import sys

REL = "bsd/kern/kern_ktrace.c"

INCLUDE_OLD = (
    "#include <kern/host.h>\n"
    "\n"
    "#define KTRACE_ALLOW_ENTITLEMENT \"com.apple.private.ktrace-allow\"\n"
)
INCLUDE_NEW = (
    "#include <kern/host.h>\n"
    "#include <pexpert/pexpert.h>\n"
    "\n"
    "static int\n"
    "native_ktrace_bg_allowed(void)\n"
    "{\n"
    "\tstatic int cached = -1;\n"
    "\tif (cached < 0) {\n"
    "\t\tunsigned enabled = 0;\n"
    "\t\tPE_parse_boot_argn(\"ktrace-bg\", &enabled, sizeof(enabled));\n"
    "\t\tcached = (enabled != 0) ? 1 : 0;\n"
    "\t}\n"
    "\treturn cached;\n"
    "}\n"
    "\n"
    "#define KTRACE_ALLOW_ENTITLEMENT \"com.apple.private.ktrace-allow\"\n"
)

PROMOTE_OLD = (
    "static void\n"
    "ktrace_promote_background(void)\n"
    "{\n"
    "\tassert(ktrace_state != KTRACE_STATE_BG);\n"
    "\n"
    "\tos_log(OS_LOG_DEFAULT, \"ktrace: promoting background tool\");\n"
)
PROMOTE_NEW = (
    "static void\n"
    "ktrace_promote_background(void)\n"
    "{\n"
    "\tassert(ktrace_state != KTRACE_STATE_BG);\n"
    "\n"
    "\tif (!native_ktrace_bg_allowed()) {\n"
    "\t\tshould_notify_on_init = false;\n"
    "\t\tktrace_release_ownership();\n"
    "\t\tktrace_state = KTRACE_STATE_OFF;\n"
    "\t\treturn;\n"
    "\t}\n"
    "\n"
    "\tos_log(OS_LOG_DEFAULT, \"ktrace: promoting background tool\");\n"
)

INIT_OLD = (
    "\tif ((err = priv_check_cred(kauth_cred_get(), PRIV_KTRACE_BACKGROUND, 0))) {\n"
    "\t\treturn err;\n"
    "\t}\n"
    "\n"
    "\t/*\n"
    "\t * When a background tool first checks in, send a notification if ktrace\n"
)
INIT_NEW = (
    "\tif ((err = priv_check_cred(kauth_cred_get(), PRIV_KTRACE_BACKGROUND, 0))) {\n"
    "\t\treturn err;\n"
    "\t}\n"
    "\n"
    "\tif (!native_ktrace_bg_allowed()) {\n"
    "\t\tshould_notify_on_init = false;\n"
    "\t\tproc_t p = current_proc();\n"
    "\t\tktrace_bg_unique_id = proc_uniqueid(p);\n"
    "\t\tktrace_bg_pid = proc_pid(p);\n"
    "\t\treturn 0;\n"
    "\t}\n"
    "\n"
    "\t/*\n"
    "\t * When a background tool first checks in, send a notification if ktrace\n"
)

CONFIGURE_OLD = (
    "\tproc_t p = current_proc();\n"
    "\n"
    "\t/* if process clearly owns ktrace, allow */\n"
    "\tif (proc_uniqueid(p) == ktrace_owning_unique_id) {\n"
)
CONFIGURE_NEW = (
    "\tproc_t p = current_proc();\n"
    "\n"
    "\t/* A registered background tool can also request ownership directly. */\n"
    "\tif (proc_uniqueid(p) == ktrace_bg_unique_id && !native_ktrace_bg_allowed()) {\n"
    "\t\treturn EBUSY;\n"
    "\t}\n"
    "\n"
    "\t/* if process clearly owns ktrace, allow */\n"
    "\tif (proc_uniqueid(p) == ktrace_owning_unique_id) {\n"
)

MARKER = "native_ktrace_bg_allowed"


def ktrace_source(text):
    if MARKER in text:
        return text
    for old, new in (
        (INCLUDE_OLD, INCLUDE_NEW),
        (PROMOTE_OLD, PROMOTE_NEW),
        (INIT_OLD, INIT_NEW),
        (CONFIGURE_OLD, CONFIGURE_NEW),
    ):
        if text.count(old) != 1:
            raise ValueError("bsd/kern/kern_ktrace.c is not as expected")
        text = text.replace(old, new, 1)
    return text


def apply_tree(root):
    root = Path(root)
    changes = []
    for tree in ("xnu/files", "xnu-src/xnu-12377.121.6"):
        path = root / tree / REL
        if not path.is_file():
            if tree.startswith("xnu-src/"):
                continue  # a bare baseline checkout before xnu26/apply.sh
            continue
        changes.append((path, ktrace_source(path.read_text(encoding="utf-8"))))
    if not changes:
        raise FileNotFoundError(f"{root}: no {REL} under xnu/files or xnu-src/xnu-12377.121.6")
    for path, contents in changes:
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(contents)
    return [path for path, _ in changes]


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply_kernel.py <kernel-tree>")
    apply_tree(sys.argv[1])
