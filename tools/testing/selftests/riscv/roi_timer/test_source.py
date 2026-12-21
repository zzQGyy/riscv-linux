#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0
"""Host-only unit tests of the actual private ROI syscall source; no CSR writes."""
import argparse
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = None


class RoiTimerSourceTests(unittest.TestCase):
    def test_syscall_build_wiring(self):
        header = (ROOT / 'arch/riscv/include/uapi/asm/unistd.h').read_text()
        makefile = (ROOT / 'drivers/misc/Makefile').read_text()
        self.assertIn('#define __NR_roi_timer_local (__NR_arch_specific_syscall + 0)', header)
        self.assertIn('__SYSCALL(__NR_roi_timer_local, sys_roi_timer_local)', header)
        self.assertIn('obj-y += roi_timer.o', makefile)

    def test_actual_syscall_permissions_affinity_and_csr_readback(self):
        source = (ROOT / 'drivers/misc/roi_timer.c').read_text()
        for forbidden in ('misc_register', 'module_init', 'on_each_cpu', 'unlocked_ioctl'):
            self.assertNotIn(forbidden, source)
        body = '\n'.join(line for line in source.splitlines()
                         if not line.lstrip().startswith('#include'))
        before = r'''
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdarg.h>
#include <stdio.h>
#define SYSCALL_DEFINE1(name, type, arg) long sys_##name(type arg)
#define CAP_SYS_ADMIN 21
#define CSR_SIE 0
#define CSR_SIP 1
#define IE_TIE 0x20UL
static unsigned current, depth, calls;
static bool privileged = true, machine_failure, bad_mie, stuck_sie;
static unsigned long sie[2] = {0x222, 0x222};
static unsigned long mie[2] = {0x2aa, 0x2aa};
static unsigned long sip[2];
static bool capable(unsigned cap) { assert(cap == CAP_SYS_ADMIN); return privileged; }
static void preempt_disable(void) { assert(depth == 0); depth++; }
static void preempt_enable(void) { assert(depth == 1); depth--; }
static unsigned smp_processor_id(void) { assert(depth == 1); return current; }
static unsigned long mock_csr_read(unsigned csr) {
    assert(depth == 1); return csr == CSR_SIE ? sie[current] : sip[current];
}
#define csr_read mock_csr_read
#define csr_clear(csr, bits) do { \
    assert(depth == 1 && (csr) == CSR_SIE); \
    if (!stuck_sie) sie[current] &= ~(bits); \
} while (0)
static void mock_log(const char *fmt, ...) { (void)fmt; }
#define pr_notice mock_log
#define pr_err mock_log
struct sbiret { long error; unsigned long value; };
static struct sbiret sbi_ecall(unsigned long ext, unsigned long fid,
        unsigned long a0, unsigned long a1, unsigned long a2,
        unsigned long a3, unsigned long a4, unsigned long a5) {
    assert(depth == 1 && ext == 0x0a00f100 && fid == 0);
    assert(!(a0 | a1 | a2 | a3 | a4 | a5)); calls++;
    if (machine_failure) return (struct sbiret){-2, 0};
    mie[current] &= ~0xa0UL;
    return (struct sbiret){0, mie[current] | (bad_mie ? 0x80 : 0)};
}
'''
        after = r'''
int main(void) {
    privileged = false;
    assert(sys_roi_timer_local(0) == -EPERM && calls == 0 && depth == 0);
    privileged = true;
    assert(sys_roi_timer_local(1) == -EINVAL && calls == 0 && depth == 0);
    machine_failure = true;
    assert(sys_roi_timer_local(0) == -EOPNOTSUPP && depth == 0);
    assert(sie[0] == 0x222 && mie[0] == 0x2aa);
    machine_failure = false;
    assert(sys_roi_timer_local(0) == 0 && depth == 0);
    assert(sie[0] == 0x202 && mie[0] == 0x20a);
    assert(sie[1] == 0x222 && mie[1] == 0x2aa);
    assert(sys_roi_timer_local(0) == 0 && depth == 0);
    current = 1;
    assert(sys_roi_timer_local(0) == 0 && depth == 0);
    assert(sie[1] == 0x202 && mie[1] == 0x20a);
    bad_mie = true;
    assert(sys_roi_timer_local(0) == -EIO && depth == 0);
    bad_mie = false; stuck_sie = true; sie[1] = 0x222;
    assert(sys_roi_timer_local(0) == -EIO && depth == 0);
    puts("PASS: actual syscall privilege, operation, per-hart state, SBI errors and readback");
}
'''
        with tempfile.TemporaryDirectory(prefix='linux-roi-timer-') as temp:
            directory = Path(temp)
            source_file = directory / 'test.c'
            source_file.write_text(before + '\n' + body + '\n' + after)
            executable = directory / 'test'
            subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                            str(source_file), '-o', str(executable)], check=True)
            subprocess.run([str(executable)], check=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root', type=Path,
                        default=Path(__file__).resolve().parents[5])
    args, remaining = parser.parse_known_args()
    ROOT = args.source_root.resolve()
    unittest.main(argv=[__file__, *remaining])
