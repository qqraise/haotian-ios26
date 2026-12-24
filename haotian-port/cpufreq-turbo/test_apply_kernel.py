#!/usr/bin/env python3
"""Host checks for the haotian opt-in CPU boot turbo overlay.

usage: test_apply_kernel.py <kernel-tree>

Applies the source transform to the pinned tree in memory (and checks that it
is idempotent), then compiles the real annibale_cpufreq.c against a simulated
CPCP/TSENS/scheduler clock to exercise the 75 s boot ramp, the 25 s touch
escape, ceiling/thermal limits and the unchanged default path.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

from apply_kernel import MARKER, cpufreq

HEAD = r'''
#include <assert.h>
#include <setjmp.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uintptr_t vm_offset_t;
typedef unsigned long vm_size_t;
typedef int boolean_t, wait_result_t, kern_return_t;
typedef void *thread_t, *event_t;
typedef void (*thread_continue_t)(void *, wait_result_t);
typedef struct { uint32_t phys_id; } ml_topology_cpu_t;
typedef struct { unsigned int num_cpus; ml_topology_cpu_t cpus[2]; } ml_topology_info_t;
#define FALSE 0
#define KERN_SUCCESS 0
#define THREAD_UNINT 0
#define THREAD_CONTINUE_NULL NULL
#define NSEC_PER_USEC 1000ULL
#define NSEC_PER_MSEC 1000000ULL
#define NSEC_PER_SEC 1000000000ULL
#define MIN(a, b) ((a) < (b) ? (a) : (b))
#define MAX(a, b) ((a) > (b) ? (a) : (b))
#define __builtin_arm_rsr64(name) 0x10100ULL
#define __builtin_arm_dsb(kind) ((void)0)
#define os_atomic_load(p, order) (*(p))
#define os_atomic_store(p, v, order) (*(p) = (v))
#define os_atomic_xchg(p, v, order) ({ __typeof__(*(p)) _old = *(p); *(p) = (v); _old; })
#define os_atomic_cmpxchg(p, e, v, order) (*(p) == (e) ? (*(p) = (v), true) : false)
#define os_atomic_inc(p, order) (++*(p))
#define WORK_INTERVAL_TYPE_MASK 0xf0000000u
#define WORK_INTERVAL_TYPE_COREAUDIO 0x10000000u
#define WORK_INTERVAL_TYPE_CA_RENDER_SERVER 0x20000000u
#define WORK_INTERVAL_TYPE_CA_CLIENT 0x30000000u
#define WORK_INTERVAL_TYPE_HID_DELIVERY 0x50000000u
#define WORK_INTERVAL_TYPE_FRAME_COMPOSITOR 0x80000000u
#define QUANTUM_EXPIRY 4
#define PERFCONTROL_CLASS_USER_INITIATED 5
#define SCHED_PERFCONTROL_CALLBACKS_VERSION_7 7
typedef struct perfcontrol_state *perfcontrol_state_t;
typedef struct perfcontrol_work_interval { uint32_t create_flags; uint64_t start, finish, deadline; } *perfcontrol_work_interval_t;
typedef int perfcontrol_event;
struct perfcontrol_thread_data { int perfctl_class; };
struct sched_perfcontrol_callbacks {
    unsigned long version;
    void (*work_interval_notify)(perfcontrol_state_t, perfcontrol_work_interval_t);
    void (*state_update)(perfcontrol_event, uint32_t, uint64_t, uint32_t, struct perfcontrol_thread_data *, uint64_t *);
};
static struct sched_perfcontrol_callbacks *perfcontrol_registered;
static void sched_perfcontrol_register_callbacks(struct sched_perfcontrol_callbacks *callbacks, unsigned long size) {
    (void)size; perfcontrol_registered = callbacks;
}

static const uint32_t device_khz[16] = { 1017600, 1209600, 1401600, 1689600, 1958400, 2246400, 2438400, 2649600,
    2841600, 3072000, 3283200, 3513600, 3801600, 4089600, 4204800, 4320000 };
static uint32_t shmem[0x80], doorbell[0xc0], tsens[3][0x80];
static uint32_t version, indexing, batch, sustained_khz, descending, level_key[2];
static uint32_t get_words[2], level_gets[2];
static int32_t get_status[2];
static uint32_t sets, set_domain[256], set_key[256], deny_set, never_free;
static uint32_t cfg_mode, cap_mhz, cap_given, boot_arg, boot_given, threads, wakeups;
static uint64_t now_ns, idle_ns[2];
static uint32_t busy_now;
static int32_t temp_now;
static unsigned ticks, stop_after, touch_tick;
static jmp_buf out_of_thread;
static thread_continue_t thread_fn;
/* one core per cluster: cpu 0 -> domain 0, cpu 1 -> domain 1 */
static ml_topology_info_t topology = { 2, { { 0x00100 }, { 0x10100 } } };

#define LINES 128
static char lines[LINES][512];
static unsigned nlines;

static bool disable_serial_output, disable_kprintf_output;
static void annibale_tl(const char *format, ...) { (void)format; }
static void loader_log_line(const char *line)
{
    snprintf(lines[nlines++ % LINES], sizeof(lines[0]), "%s", line);
}
static int printf_stub(const char *format, ...)
{
    va_list list;
    va_start(list, format);
    vsnprintf(lines[nlines++ % LINES], sizeof(lines[0]), format, list);
    va_end(list);
    return 0;
}
#define printf printf_stub
static const ml_topology_info_t *ml_get_topology_info(void) { return &topology; }
static boolean_t ml_set_interrupts_enabled(boolean_t on) { (void)on; return 1; }
static uint64_t mach_absolute_time(void) { return now_ns++; }
static void absolutetime_to_nanoseconds(uint64_t a, uint64_t *n) { *n = a; }
static void nanoseconds_to_absolutetime(uint64_t n, uint64_t *a) { *a = n; }
static void thread_deallocate(thread_t t) { (void)t; }
static kern_return_t kernel_thread_start(thread_continue_t f, void *arg, thread_t *t) { (void)arg; thread_fn = f; *t = 0; threads++; return 0; }
static void thread_wakeup(event_t e) { (void)e; wakeups++; }
static wait_result_t assert_wait_timeout(event_t e, int i, uint32_t interval, uint64_t scale) { (void)e; (void)i; assert(interval * scale == 50000000ULL); return 0; }
static bool ml_cpu_idle_time(int cpu, uint64_t *idle) { *idle = idle_ns[cpu]; return true; }
static uint64_t annibale_touch_last(void) { return 0; }
static void annibale_freeze_check(uint64_t touched) { (void)touched; }
void annibale_cpufreq_touch(void);
static bool PE_parse_boot_argn(const char *name, void *value, int size)
{
    (void)size;
    if (!strcmp(name, "cpufreq") && cfg_mode) { *(uint32_t *)value = cfg_mode; return true; }
    if (!strcmp(name, "cpufreq_mhz") && cap_given) { *(uint32_t *)value = cap_mhz; return true; }
    if (!strcmp(name, "cpufreq_boot_turbo") && boot_given) { *(uint32_t *)value = boot_arg; return true; }
    return false;
}
static vm_offset_t ml_io_map(vm_offset_t phys, vm_size_t size)
{
    (void)size;
    switch (phys) {
    case 0x17b4e000: return (vm_offset_t)shmem;
    case 0x17830000: return (vm_offset_t)doorbell;
    case 0x0c228000: return (vm_offset_t)tsens[0];
    case 0x0c229000: return (vm_offset_t)tsens[1];
    case 0x0c22a000: return (vm_offset_t)tsens[2];
    }
    assert(0);
    return 0;
}

static void put_reading(unsigned group, unsigned sensor, int32_t tenths)
{
    tsens[group][(0xa0 + 4 * sensor) / 4] = tenths < -1000 ? 0 : (1u << 21) | ((uint32_t)tenths & 0xfff);
}
static void set_temperature(unsigned group, int32_t tenths)
{
    for (unsigned s = 0; s < 0x18; s++)
        put_reading(group, s, tenths);
}
static void thread_block(void *continuation)
{
    (void)continuation;
    if (++ticks > stop_after)
        longjmp(out_of_thread, 1);
    now_ns += 50000000ULL;
    for (int i = 0; i < 2; i++)
        idle_ns[i] += 50000000ULL * (1000 - busy_now) / 1000;
    for (unsigned g = 0; g < 3; g++)
        set_temperature(g, temp_now);
    if (touch_tick && touch_tick == ticks)
        annibale_cpufreq_touch();
}

/* The platform: answers whatever is in the channel once the doorbell rang. */
static void firmware(void)
{
    uint32_t message = shmem[6] & 0xff, *in = &shmem[7], *out = &shmem[8], words = 0;
    int32_t status = 0;

    if (never_free || (shmem[1] & 1) || doorbell[0x41] == 0)
        return;
    doorbell[0x41] = 0;
    assert(((shmem[6] >> 10) & 0xff) == 0x13 && shmem[4] == 0);
    switch (message) {
    case 0x0: out[0] = version; words = 1; break;
    case 0x1: out[0] = 2; words = 4; break;
    case 0x3:
        out[0] = 0x6a000000 & (indexing ? ~0u : ~(1u << 25)); out[1] = 0; out[2] = sustained_khz; out[3] = 15;
        memcpy(&out[4], in[0] ? "NCC1\0\0\0\0\0\0\0\0\0\0\0\0" : "NCC0\0\0\0\0\0\0\0\0\0\0\0\0", 16);
        words = 8; break;
    case 0x4: {
        uint32_t entry = version >= 0x40000 ? 5 : 3, first = in[1], n = MIN(batch, 16 - first);
        out[0] = n | (16 - first - n) << 16;
        for (uint32_t i = 0; i < n; i++) {
            uint32_t k = descending ? 15 - (first + i) : first + i;
            out[1 + i * entry] = indexing ? k * 1000 : device_khz[k];
            out[2 + i * entry] = 7;
            if (entry == 5) { out[4 + i * entry] = device_khz[k]; out[5 + i * entry] = k; }
        }
        words = 1 + n * entry; break;
    }
    case 0x7: {
        uint32_t ok = 0;
        for (uint32_t k = 0; k < 16; k++) ok |= in[1] == (indexing ? k : device_khz[k]);
        if (deny_set || !ok) { status = deny_set ? -3 : -2; break; }
        set_domain[sets] = in[0]; set_key[sets++] = in[1]; level_key[in[0]] = in[1]; break;
    }
    case 0x8: {
        uint32_t d = in[0];
        level_gets[d]++;
        out[0] = level_key[d];
        words = get_words[d];
        status = get_status[d];
        break;
    }
    default: status = -1;
    }
    shmem[7] = (uint32_t)status;
    shmem[5] = 8 + 4 * words;
    shmem[1] = 1;
}
static void delay_for_interval(uint32_t interval, uint64_t scale) { (void)interval; (void)scale; firmware(); }
'''

TAIL = r'''
static const char *last_of(const char *prefix)
{
    for (unsigned k = 0; k < LINES && k < nlines; k++) {
        char *line = lines[(nlines - 1 - k) % LINES];
        if (!strncmp(line, prefix, strlen(prefix)))
            return line;
    }
    return "";
}

static void reset(uint32_t m)
{
    memset(shmem, 0, sizeof(shmem));
    shmem[1] = 1;
    version = 0x40000; indexing = 1; batch = 8; sustained_khz = 4089600; descending = 0;
    level_key[0] = level_key[1] = 0;
    get_words[0] = get_words[1] = 1;
    get_status[0] = get_status[1] = 0;
    level_gets[0] = level_gets[1] = 0;
    sets = deny_set = never_free = threads = wakeups = ticks = nlines = 0;
    touch_tick = 0;
    busy_now = 50; temp_now = 400; touch_at = 0; governing = false;
    boot_turbo = boot_active = false;
    boot_given = boot_arg = 0;
    cap_given = 0; cap_mhz = 0;
    cfg_mode = m;
    reports = 0;
    now_ns = 0; idle_ns[0] = idle_ns[1] = 0;
    memset(perf_domain, 0, sizeof(perf_domain));
    memset(tsens_seen, 0, sizeof(tsens_seen));
    for (unsigned g = 0; g < 3; g++) set_temperature(g, 400);
}

static void run(unsigned n)
{
    stop_after = ticks + n;
    if (!setjmp(out_of_thread))
        thread_fn(NULL, 0);
}

static unsigned mhz(unsigned d) { return perf_domain[d].khz[perf_domain[d].now] / 1000; }
static unsigned sets_for(unsigned d)
{
    unsigned n = 0;
    for (unsigned i = 0; i < sets; i++)
        n += set_domain[i] == d;
    return n;
}
static uint32_t last_key_for(unsigned d)
{
    for (unsigned i = sets; i > 0; i--)
        if (set_domain[i - 1] == d)
            return set_key[i - 1];
    return 0xffffffffu;
}

int main(void)
{
    /* default (no cpufreq_boot_turbo): unchanged governor, low busy stays at 1017.6 MHz */
    reset(1);
    annibale_cpufreq_init();
    busy_now = 50;
    run(40);
    assert(sets == 0 && mhz(0) == 1017 && mhz(1) == 1017);
    assert(last_of("cpufreq: boot turbo")[0] == '\0');

    /* opt-in with the default ceiling: low busy raises both clusters on the first tick */
    reset(1);
    boot_given = 1; boot_arg = 1;
    annibale_cpufreq_init();
    assert(perf_domain[0].ceiling == 9 && perf_domain[1].ceiling == 9);
    assert(strstr(last_of("cpufreq: boot turbo enabled"), "75000 ms") != NULL);
    busy_now = 50;
    run(1);
    assert(sets == 2 && mhz(0) == 1401 && mhz(1) == 2649);
    assert(strstr(last_of("cpufreq: boot turbo on"), "on at") != NULL);
    /* the current 3100 MHz ceiling still bounds the boot target */
    busy_now = 1000;
    run(1);
    assert(mhz(0) == 3072 && mhz(1) == 3072);

    /* cpufreq_mhz=4320 lets the full reference tiers through */
    reset(1);
    boot_given = 1; boot_arg = 1; cap_given = 1; cap_mhz = 4320;
    annibale_cpufreq_init();
    /* the firmware's sustained 4089.6 MHz still caps even cpufreq_mhz=4320 */
    assert(perf_domain[0].ceiling == 13 && perf_domain[1].ceiling == 13);
    busy_now = 1000;
    run(1);
    assert(mhz(0) == 3513 && mhz(1) == 4089);

    reset(1);
    boot_given = 1; boot_arg = 1; cap_given = 1; cap_mhz = 4320;
    annibale_cpufreq_init();
    busy_now = 220;
    run(1);
    assert(mhz(0) == 2841 && mhz(1) == 3513);

    reset(1);
    boot_given = 1; boot_arg = 1; cap_given = 1; cap_mhz = 4320;
    annibale_cpufreq_init();
    busy_now = 80;
    run(1);
    assert(mhz(0) == 1958 && mhz(1) == 2649);

    /* thermal limit still caps the boot ramp: 70 C steps down, 75 C cuts to the slowest */
    reset(1);
    boot_given = 1; boot_arg = 1; cap_given = 1; cap_mhz = 4320;
    annibale_cpufreq_init();
    busy_now = 1000; temp_now = 700;
    run(1);
    assert(mhz(0) == 3513 && mhz(1) == 3801);
    temp_now = 750;
    run(1);
    assert(mhz(0) == 1017 && mhz(1) == 1017);

    /* invalid reading also drops to the slowest level during boot */
    reset(1);
    boot_given = 1; boot_arg = 1; cap_given = 1; cap_mhz = 4320;
    temp_now = -2000;
    for (unsigned g = 0; g < 3; g++) set_temperature(g, -2000);
    annibale_cpufreq_init();
    busy_now = 1000;
    run(1);
    assert(mhz(0) == 1017 && mhz(1) == 1017 && perf_domain[0].limit == 0 && perf_domain[1].hot);

    /* an early touch (5 s) does not end boot turbo before the 25 s minimum */
    reset(1);
    boot_given = 1; boot_arg = 1; cap_given = 1; cap_mhz = 4320;
    annibale_cpufreq_init();
    busy_now = 50; touch_tick = 100;
    run(300);
    assert(mhz(0) == 1401 && mhz(1) == 2649 && wakeups > 0);
    assert(last_of("cpufreq: boot turbo off")[0] == '\0');

    /* the same early touch ends boot turbo at 25 s, then the normal down delay applies */
    reset(1);
    boot_given = 1; boot_arg = 1; cap_given = 1; cap_mhz = 4320;
    annibale_cpufreq_init();
    busy_now = 50; touch_tick = 100;
    run(600);
    assert(mhz(0) == 1017 && mhz(1) == 1017);
    assert(sets_for(1) == 2 && last_key_for(1) == 0);
    assert(strstr(last_of("cpufreq: boot turbo off"), "off at 25000 ms") != NULL);

    /* a touch at 27.5 s ends boot turbo immediately */
    reset(1);
    boot_given = 1; boot_arg = 1; cap_given = 1; cap_mhz = 4320;
    annibale_cpufreq_init();
    busy_now = 50; touch_tick = 550;
    run(600);
    assert(mhz(0) == 1017 && mhz(1) == 1017);
    assert(sets_for(1) >= 2 && last_key_for(1) == 0);
    assert(strstr(last_of("cpufreq: boot turbo off"), "off at 27500 ms") != NULL);

    /* without any touch, boot turbo ends by itself at 75 s */
    reset(1);
    boot_given = 1; boot_arg = 1; cap_given = 1; cap_mhz = 4320;
    annibale_cpufreq_init();
    busy_now = 50;
    run(1520);
    assert(mhz(0) == 1017 && mhz(1) == 1017);
    assert(sets_for(1) == 2 && last_key_for(1) == 0 && wakeups == 0);
    assert(strstr(last_of("cpufreq: boot turbo off"), "off at 75000 ms") != NULL);

    /* cpufreq=2 only reports even with cpufreq_boot_turbo=1 */
    reset(2);
    boot_given = 1; boot_arg = 1;
    annibale_cpufreq_init();
    busy_now = 1000;
    run(50);
    assert(sets == 0 && wakeups == 0);
    assert(last_of("cpufreq: boot turbo")[0] == '\0');

    puts("PASS cpufreq boot turbo: opt-in default unchanged, tiers, ceiling/thermal bounds, 25 s / 75 s end rules");
    return 0;
}
'''


def main():
    if len(sys.argv) != 2:
        raise SystemExit("usage: test_apply_kernel.py <kernel-tree>")
    root = Path(sys.argv[1])
    path = root / "xnu/files/bsd/dev/annibale/annibale_cpufreq.c"
    original = path.read_text(encoding="utf-8")
    patched = cpufreq(original)
    assert cpufreq(patched) == patched, "cpufreq transform is not idempotent"
    assert MARKER in patched, "cpufreq boot turbo marker missing"
    try:
        cpufreq("not the cpufreq source")
    except ValueError:
        pass
    else:
        raise AssertionError("cpufreq transform accepted an unexpected source")

    block = patched[patched.index("#define SCMI_SHMEM_PHYS"):]
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / "t.c"
        binary = Path(directory) / "t"
        source.write_text(HEAD + block + TAIL, encoding="utf-8")
        subprocess.run([
            "cc", "-std=gnu11", "-O1", "-g", "-Wall", "-Wextra", "-Werror",
            "-Wno-unused-function", "-fsanitize=address,undefined",
            "-fno-sanitize-recover=all", str(source), "-o", str(binary),
        ], check=True)
        subprocess.run([str(binary)], check=True)


if __name__ == "__main__":
    main()
