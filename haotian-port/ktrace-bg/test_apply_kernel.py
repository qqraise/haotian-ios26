#!/usr/bin/env python3
"""Check the background-ktrace gate against the real patched kern_ktrace.c.

usage: test_apply_kernel.py <kernel-tree>

The test extracts native_ktrace_bg_allowed, ktrace_init_background,
ktrace_promote_background and ktrace_configure from the patched Apple source,
compiles them with tiny kernel stubs, and checks:

- default and ktrace-bg=0 register tailspind without notifying or letting it
  configure ktrace directly;
- ktrace-bg=1 restores the normal notification and ownership path;
- promotion is declined by default and kept enabled by ktrace-bg=1.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

from apply_kernel import ktrace_source

HARNESS = r'''
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef int errno_t;
typedef int kern_return_t;
typedef int pid_t;
typedef struct fake_proc *proc_t;
struct fake_proc { uint64_t uid; pid_t pid; };

typedef enum {
	KTRACE_STATE_OFF = 0,
	KTRACE_STATE_FG = 1,
	KTRACE_STATE_BG = 2,
} ktrace_state_t;

#define KTRACE_ALLOW_ENTITLEMENT "com.apple.private.ktrace-allow"
#define PRIV_KTRACE_BACKGROUND 0
#define KERN_FAILURE 5
#define OS_LOG_DEFAULT 0
#define os_log(...) ((void)0)

static int test_argc;
static char **test_argv;
static int boot_arg_parse_calls;
static int notify_calls;
static int release_calls;
static int set_owner_calls;
static int maintenance_calls;
static int notify_result;
static int can_own;
static int priv_result;
static bool should_notify_on_init;
static uint64_t ktrace_owning_unique_id;
static pid_t ktrace_owning_pid;
static uint64_t ktrace_bg_unique_id;
static pid_t ktrace_bg_pid;
static ktrace_state_t ktrace_state;
static uint32_t ktrace_active_mask;
static bool ktrace_owner_kernel;
static proc_t current;

static int PE_parse_boot_argn(const char *name, void *out, unsigned size)
{
	unsigned value = 0;
	int found = 0;
	size_t n = strlen(name);

	for (int i = 2; i < test_argc; i++) {
		const char *arg = test_argv[i];
		if (strncmp(arg, name, n) == 0 && arg[n] == '=') {
			value = (unsigned)strtoul(arg + n + 1, NULL, 0);
			found = 1;
		}
	}
	assert(size == sizeof(value));
	memcpy(out, &value, sizeof(value));
	boot_arg_parse_calls++;
	return found;
}

static void ktrace_assert_lock_held(void) { }
static proc_t current_proc(void) { return current; }
static uint64_t proc_uniqueid(proc_t p) { return p->uid; }
static pid_t proc_pid(proc_t p) { return p->pid; }
static int kauth_cred_get(void) { return 0; }
static errno_t priv_check_cred(int cred, int priv, int flags)
{
	assert(priv == PRIV_KTRACE_BACKGROUND);
	assert(flags == 0);
	return cred == 0 ? priv_result : EPERM;
}
static void ktrace_set_owning_proc(proc_t p)
{
	ktrace_owning_unique_id = p->uid;
	ktrace_owning_pid = p->pid;
	set_owner_calls++;
}
static void ktrace_release_ownership(void)
{
	ktrace_owning_unique_id = 0;
	ktrace_owning_pid = 0;
	release_calls++;
}
static void ktrace_ownership_maintenance(void) { maintenance_calls++; }
static kern_return_t ktrace_background_available_notify_user(void)
{
	notify_calls++;
	return notify_result;
}
static bool _current_task_can_own_ktrace(void) { return can_own != 0; }
'''


def extract(text, signature):
    start = text.index(signature)
    brace = text.index("{", start)
    depth = 0
    for index in range(brace, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
    raise ValueError(f"unterminated function {signature!r}")


def body_for_test(text):
    return "\n\n".join([
        extract(text, "static int\nnative_ktrace_bg_allowed(void)"),
        extract(text, "static void\nktrace_promote_background(void)"),
        extract(text, "int\nktrace_configure(uint32_t config_mask)"),
        extract(text, "static errno_t\nktrace_init_background(void)"),
    ])


MAIN = r'''
static void reset_state(const char *scenario)
{
	printf("scenario %s\n", scenario);
}

int main(int argc, char **argv)
{
	const char *scenario = argc > 1 ? argv[1] : "";
	struct fake_proc me = { .uid = 42, .pid = 4242 };

	test_argc = argc;
	test_argv = argv;
	current = &me;
	notify_result = 0;
	can_own = 1;
	priv_result = 0;
	should_notify_on_init = true;

	if (strcmp(scenario, "default-init") == 0) {
		assert(ktrace_init_background() == 0);
		assert(boot_arg_parse_calls == 1);
		assert(notify_calls == 0);
		assert(should_notify_on_init == false);
		assert(ktrace_bg_unique_id == 42 && ktrace_bg_pid == 4242);
		assert(ktrace_configure(1) == EBUSY);
		assert(ktrace_owning_unique_id == 0 && ktrace_active_mask == 0);
	} else if (strcmp(scenario, "zero-init") == 0) {
		assert(ktrace_init_background() == 0);
		assert(notify_calls == 0);
		assert(should_notify_on_init == false);
		assert(ktrace_configure(1) == EBUSY);
	} else if (strcmp(scenario, "enabled-init") == 0) {
		assert(ktrace_init_background() == 0);
		assert(notify_calls == 1);
		assert(should_notify_on_init == false);
		assert(ktrace_bg_unique_id == 42 && ktrace_bg_pid == 4242);
		assert(ktrace_configure(1) == 0);
		assert(ktrace_owning_unique_id == 42 && ktrace_active_mask == 1);
		assert(set_owner_calls == 1);
	} else if (strcmp(scenario, "default-promote") == 0) {
		ktrace_state = KTRACE_STATE_FG;
		ktrace_promote_background();
		assert(ktrace_state == KTRACE_STATE_OFF);
		assert(should_notify_on_init == false);
		assert(release_calls == 1);
		assert(notify_calls == 0);
	} else if (strcmp(scenario, "enabled-promote-fail") == 0) {
		ktrace_state = KTRACE_STATE_FG;
		notify_result = KERN_FAILURE;
		ktrace_promote_background();
		assert(ktrace_state == KTRACE_STATE_OFF);
		assert(should_notify_on_init == true);
		assert(release_calls == 1);
		assert(notify_calls == 1);
	} else if (strcmp(scenario, "enabled-promote-ok") == 0) {
		ktrace_state = KTRACE_STATE_FG;
		notify_result = 0;
		ktrace_promote_background();
		assert(ktrace_state == KTRACE_STATE_OFF);
		assert(should_notify_on_init == false);
		assert(release_calls == 1);
		assert(notify_calls == 1);
	} else {
		fprintf(stderr, "unknown scenario: %s\n", scenario);
		return 2;
	}
	return 0;
}
'''


def main():
    root = Path(sys.argv[1])
    candidates = [
        root / "xnu-src/xnu-12377.121.6/bsd/kern/kern_ktrace.c",
        root / "xnu/files/bsd/kern/kern_ktrace.c",
    ]
    source = next((path for path in candidates if path.is_file()), None)
    if source is None:
        raise SystemExit(f"{root}: bsd/kern/kern_ktrace.c not found (run xnu26/apply.sh first)")
    patched = ktrace_source(source.read_text(encoding="utf-8"))
    assert patched == ktrace_source(patched), "ktrace patch is not idempotent"
    body = body_for_test(patched)

    with tempfile.TemporaryDirectory() as directory:
        csrc = Path(directory) / "t.c"
        binary = Path(directory) / "t"
        csrc.write_text(HARNESS + "\n" + body + "\n" + MAIN, encoding="utf-8")
        subprocess.run([
            "cc", "-std=gnu11", "-O1", "-g", "-Wall", "-Wextra", "-Werror",
            "-Wno-unused-function", "-fsanitize=address,undefined",
            str(csrc), "-o", str(binary),
        ], check=True)
        cases = [
            ("default-init", []),
            ("zero-init", ["ktrace-bg=0"]),
            ("enabled-init", ["ktrace-bg=1"]),
            ("default-promote", []),
            ("enabled-promote-fail", ["ktrace-bg=1"]),
            ("enabled-promote-ok", ["ktrace-bg=1"]),
        ]
        for scenario, args in cases:
            subprocess.run([str(binary), scenario, *args], check=True)
    print("PASS ktrace background gate: default/0 off, ktrace-bg=1 restores notify and ownership")


if __name__ == "__main__":
    main()
