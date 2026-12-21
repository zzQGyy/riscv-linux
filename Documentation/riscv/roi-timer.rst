.. SPDX-License-Identifier: GPL-2.0

Private ROI timer experiment
============================

Scope and paired firmware
-------------------------

This experimental branch is based on Linux v6.6.30, commit
``5697d159afef8c475f13a0b7b85f09bd4578106c``. It is not an upstream syscall
proposal and does not provide a stable userspace ABI. Building this branch for
RISC-V includes the local syscall unconditionally; selecting the branch is an
explicit experiment choice. No misc device, ioctl, module, all-hart callback or
boot-time automatic masking is added.

Use with the matching ``feat/roi-timer-minimal`` branch of ``zzQGyy/opensbi``
(base OpenSBI v1.6). That firmware implements experimental SBI extension
``0x0a00f100``, function 0. Do not confuse this software operation with a QEMU
magic instruction that disables virtual timer interrupts only inside QEMU.

Interface
---------

``syscall(244, 0)`` requires ``CAP_SYS_ADMIN``. Syscall 244 is this branch's
private use of ``__NR_arch_specific_syscall + 0`` and can conflict with other
private ABIs. A different operation returns ``EINVAL``. Firmware rejection is
reported as ``EOPNOTSUPP``. Failed enable-bit readback is reported as ``EIO``.

The caller must bind a worker to each participating guest CPU, call the syscall
on each worker, check every return value, then join the workers before the ROI
start marker. The syscall pins the current task against migration with
``preempt_disable()`` while it reads local CSRs and calls firmware. It does not
itself enumerate CPUs or restrict the guest to two CPUs.

The firmware saves the current hart's timer-enable bits once and clears
``mie.STIE`` and ``mie.MTIE``. Linux clears its local ``sie.STIE`` and prints
``ROI_TIMER_LOCAL`` with actual SIE, SIP and returned MIE readback. No application
benchmark or ROI marker is changed by this kernel branch.

Limits and safety
-----------------

This changes scheduler-tick behavior. Only use it for controlled experiments
whose worker placement and synchronization have been validated. It does not
disable software/external interrupts, clear every pending interrupt, freeze
``mtime`` or promise the absence of other synchronous exceptions.

The firmware guard covers timer programming and delivery through the modified
OpenSBI paths. Sstc or direct supervisor CSR timer re-enabling can bypass those
paths; the kernel does not globally prohibit future writes to SIE. Validate the
actual CSR state and timer event causes on the chosen CPU configuration.

Linux exposes only operation 0. Firmware query/restore operations are separate
privileged SBI operations; this syscall does not offer a userspace restore API.
If the final readback fails after firmware has masked timers, the call reports
failure but does not roll back the partial state; abort the experiment.

Image construction is a separate change
--------------------------------------

This source branch does **not** remove initramfs padding from the LoopPoint
image builder. Build the cpio at its actual length, and distinguish valid cpio
length from reserved firmware address space. Layout alignment can still require
padding outside the cpio payload. Rebuild and hash-bind kernel, OpenSBI, DTB,
rootfs and application together before profiling or generating checkpoints.
Do not mix a checkpoint from an old image with a new image's measurements or
reuse an old absolute Linux warmup PC after a kernel rebuild.

Validation
----------

Run host-only source tests, which replace CSR/SBI access with stubs::

  python3 tools/testing/selftests/riscv/roi_timer/test_source.py -v

These exercise the actual syscall body, privilege/operation checks, per-hart
isolation, SBI errors and CSR-readback errors. They do not mask host interrupts.
Cross-compiling ``drivers/misc/roi_timer.o`` and
``arch/riscv/kernel/syscall_table.o`` checks the RISC-V source and syscall-table
binding. Neither test replaces a complete kernel build and paired QEMU/EMU
validation of the eventual images.
