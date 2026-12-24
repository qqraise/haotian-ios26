"""Opt-in boot-phase frequency ramp for haotian's CPUCP SCMI governor.

The xuanyuan iOS 27.2 port (Chiron525/ios-27.2-on-xiaomi15ultra,
package/adreno830/XuanyuanCpuFreq.cpp) keeps the Oryon cores on a much higher
floor for the first 75 s after its governor starts: cluster 0 asks for
3532.8 MHz (or 2918.4 MHz once hot) from 45% busy, cluster 1 for 4320 MHz (or
3513.6 MHz once hot) from 35% busy, and a touch stops it once 25 s have passed.
That shortens SpringBoard launch and early service startup without changing
steady-state policy.

This overlay adds the same boot-active tiers to annibale_cpufreq.c behind the
explicit boot argument cpufreq_boot_turbo=1 (cpufreq=1 only).  The existing
ceiling (cpufreq_mhz / sustained) and step-wise TSENS thermal limit are still
applied after the tier is chosen, so the opt-in cannot exceed the driver's
current safety bounds.  Without the boot argument, or with cpufreq=2/3, the
driver behaves byte-for-byte as before.

usage: apply_kernel.py <kernel-tree>
"""
from pathlib import Path
import sys

ANCHOR_STATE = (
    "static uint64_t wi_frame_at[4][2];\n"
    "static bool governing;\n"
)
NEW_STATE = (
    "static uint64_t wi_frame_at[4][2];\n"
    "/* cpufreq_boot_turbo=1 (mode 1 only): boot_active is refreshed each tick in governor_thread(). */\n"
    "static bool boot_turbo, boot_active;\n"
    "static bool governing;\n"
)

ANCHOR_CONST = (
    "#define BOOST_MS                300\n"
    "#define BOOST_MHZ               2500"
)
NEW_CONST = (
    "#define BOOST_MS                300\n"
    "#define BOOT_BOOST_MS           75000           /* boot turbo: at most 75 s from governor start */\n"
    "#define BOOT_TOUCH_MS           25000           /* ... ends after 25 s once a touch has been seen */\n"
    "#define BOOST_MHZ               2500"
)

ANCHOR_WANT = (
    "\tif (mode == 3) {\n"
    "\t\treturn pd->limit;\n"
    "\t}\n"
    "\twhile (want < pd->ceiling && pd->khz[want] < khz) {\n"
    "\t\twant++;\n"
    "\t}\n"
)
NEW_WANT = (
    "\tif (mode == 3) {\n"
    "\t\treturn pd->limit;\n"
    "\t}\n"
    "\tif (boot_turbo && boot_active) {\n"
    "\t\t/*\n"
    "\t\t * Boot-phase tiers from the xuanyuan governor: ask for a high level at low busy,\n"
    "\t\t * falling back once the cluster is warm.  The ceiling and thermal limit still\n"
    "\t\t * bound the result below, so this never widens the current safety envelope.\n"
    "\t\t */\n"
    "\t\tuint32_t boot_khz;\n"
    "\n"
    "\t\tif (d == 0) {\n"
    "\t\t\tboot_khz = busy >= 450 ? (t < 760 ? 3532800u : 2918400u) :\n"
    "\t\t\t           busy >= 220 ? (t < 760 ? 2918400u : 2227200u) :\n"
    "\t\t\t           busy >= 80 ? 2227200u : 1555200u;\n"
    "\t\t} else {\n"
    "\t\t\tboot_khz = busy >= 350 ? (t < 780 ? 4320000u : 3513600u) :\n"
    "\t\t\t           busy >= 150 ? 3513600u :\n"
    "\t\t\t           busy >= 40 ? 2649600u : 1689600u;\n"
    "\t\t}\n"
    "\t\tfor (uint32_t i = 0; i <= pd->ceiling && i < pd->count; i++) {\n"
    "\t\t\tif (pd->khz[i] <= boot_khz) {\n"
    "\t\t\t\twant = i;\n"
    "\t\t\t}\n"
    "\t\t}\n"
    "\t} else {\n"
    "\t\twhile (want < pd->ceiling && pd->khz[want] < khz) {\n"
    "\t\t\twant++;\n"
    "\t\t}\n"
    "\t}\n"
)

ANCHOR_INIT = (
    "\tif (!PE_parse_boot_argn(\"cpufreq\", &mode, sizeof(mode)) || mode < 1 || mode > 3) {\n"
    "\t\treturn;\n"
    "\t}\n"
)
NEW_INIT = (
    ANCHOR_INIT +
    "\t{\n"
    "\t\tuint32_t boot = 0;\n"
    "\n"
    "\t\t/* Opt-in only: keep the verified default governor unchanged until enabled on a run. */\n"
    "\t\tboot_turbo = PE_parse_boot_argn(\"cpufreq_boot_turbo\", &boot, sizeof(boot)) &&\n"
    "\t\t    boot == 1 && mode == 1;\n"
    "\t\tif (!boot_turbo) {\n"
    "\t\t\tboot_active = false;\n"
    "\t\t}\n"
    "\t}\n"
)

ANCHOR_INIT_LOG = (
    "\tgoverning = mode == 1 || mode == 3;\n"
    "\tif (governing) {\n"
)
NEW_INIT_LOG = (
    "\tif (boot_turbo) {\n"
    "\t\ttell(\"cpufreq: boot turbo enabled for up to %u ms (a touch after %u ms ends it)\\n\",\n"
    "\t\t    BOOT_BOOST_MS, BOOT_TOUCH_MS);\n"
    "\t}\n"
) + ANCHOR_INIT_LOG

ANCHOR_THREAD_DECL = (
    "\tconst ml_topology_info_t *topology = ml_get_topology_info();\n"
    "\tuint64_t idle_before[MAX_CORES] = { 0 }, then = mach_absolute_time(), level_since[PERF_DOMAINS], boost_abs, down_abs;\n"
    "\tuint64_t report_ns = 0;\n"
)
NEW_THREAD_DECL = (
    "\tconst ml_topology_info_t *topology = ml_get_topology_info();\n"
    "\tuint64_t idle_before[MAX_CORES] = { 0 }, then = mach_absolute_time(), level_since[PERF_DOMAINS], boost_abs, down_abs;\n"
    "\tuint64_t report_ns = 0, boot_span, boot_touch_span, boot_start = then, boot_end, boot_touch_after;\n"
    "\tbool boot_was_active = false;\n"
)

ANCHOR_THREAD_BOOST = (
    "\tnanoseconds_to_absolutetime(BOOST_MS * NSEC_PER_MSEC, &boost_abs);\n"
    "\tnanoseconds_to_absolutetime(DOWN_MS * NSEC_PER_MSEC, &down_abs);\n"
)
NEW_THREAD_BOOST = (
    ANCHOR_THREAD_BOOST +
    "\tnanoseconds_to_absolutetime(BOOT_BOOST_MS * NSEC_PER_MSEC, &boot_span);\n"
    "\tnanoseconds_to_absolutetime(BOOT_TOUCH_MS * NSEC_PER_MSEC, &boot_touch_span);\n"
    "\tboot_end = boot_start + boot_span;\n"
    "\tboot_touch_after = boot_start + boot_touch_span;\n"
)

ANCHOR_TOUCH = (
    "\t\tuint64_t touched = os_atomic_load(&touch_at, relaxed);\n"
    "\t\tuint32_t boosts = (touched != 0 && now - touched < boost_abs ? 1 : 0) |\n"
    "\t\t    (wi_boost ? 2 : 0) | (overrun_boost ? 4 : 0);\n"
)
NEW_TOUCH = (
    ANCHOR_TOUCH +
    "\t\tboot_active = boot_turbo && now < boot_end &&\n"
    "\t\t    !(touched != 0 && touched >= boot_start && now >= boot_touch_after);\n"
    "\t\tif (boot_turbo && boot_active != boot_was_active) {\n"
    "\t\t\tabsolutetime_to_nanoseconds(now, &ns);\n"
    "\t\t\ttell(\"cpufreq: boot turbo %s at %llu ms\\n\", boot_active ? \"on\" : \"off\",\n"
    "\t\t\t    ns / NSEC_PER_MSEC);\n"
    "\t\t\tboot_was_active = boot_active;\n"
    "\t\t}\n"
)

MARKER = "cpufreq: boot turbo %s at %llu ms"


def _replace_once(text, old, new, what):
    count = text.count(old)
    if count != 1:
        raise ValueError(f"unexpected annibale_cpufreq.c anchors near {what} (found {count})")
    return text.replace(old, new, 1)


def cpufreq(text):
    if MARKER in text:
        return text
    text = _replace_once(text, ANCHOR_CONST, NEW_CONST, "BOOST_MS")
    text = _replace_once(text, ANCHOR_STATE, NEW_STATE, "wi_frame_at/governing")
    text = _replace_once(text, ANCHOR_WANT, NEW_WANT, "perf_want ceiling loop")
    text = _replace_once(text, ANCHOR_INIT, NEW_INIT, "cpufreq boot arg parse")
    text = _replace_once(text, ANCHOR_INIT_LOG, NEW_INIT_LOG, "governing setup")
    text = _replace_once(text, ANCHOR_THREAD_DECL, NEW_THREAD_DECL, "governor_thread declarations")
    text = _replace_once(text, ANCHOR_THREAD_BOOST, NEW_THREAD_BOOST, "governor_thread timeouts")
    text = _replace_once(text, ANCHOR_TOUCH, NEW_TOUCH, "governor_thread tick")
    return text


def apply_tree(root):
    root = Path(root)
    changes = []
    for tree in ("xnu/files", "xnu-src/xnu-12377.121.6"):
        if tree.startswith("xnu-src/") and not (root / "xnu-src").exists():
            continue  # a bare baseline checkout before xnu26/apply.sh
        path = root / tree / "bsd/dev/annibale/annibale_cpufreq.c"
        text = path.read_text(encoding="utf-8")
        changes.append((path, cpufreq(text)))
    for path, contents in changes:
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(contents)
    return [path for path, _ in changes]


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply_kernel.py <kernel-tree>")
    apply_tree(sys.argv[1])
