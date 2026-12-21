// SPDX-License-Identifier: GPL-2.0
/* Private experiment syscall 244: current-hart STIE/MTIE masking. */
#include <linux/capability.h>
#include <linux/preempt.h>
#include <linux/smp.h>
#include <linux/syscalls.h>
#include <asm/csr.h>
#include <asm/sbi.h>

SYSCALL_DEFINE1(roi_timer_local, unsigned int, operation)
{
	struct sbiret machine;
	unsigned int cpu;
	unsigned long before, after, pending;

	if (!capable(CAP_SYS_ADMIN))
		return -EPERM;
	if (operation != 0)
		return -EINVAL;

	preempt_disable();
	cpu = smp_processor_id();
	before = csr_read(CSR_SIE);
	machine = sbi_ecall(0x0A00F100, 0, 0, 0, 0, 0, 0, 0);
	if (machine.error) {
		preempt_enable();
		pr_err("ROI_TIMER_MACHINE cpu=%u error=%ld\n", cpu,
		       machine.error);
		return -EOPNOTSUPP;
	}
	csr_clear(CSR_SIE, IE_TIE);
	after = csr_read(CSR_SIE);
	pending = csr_read(CSR_SIP);
	preempt_enable();

	pr_notice("ROI_TIMER_LOCAL cpu=%u sie_before=0x%lx sie_after=0x%lx sip_after=0x%lx mie_after=0x%lx scope=STIE+MTIE\n",
		  cpu, before, after, pending, machine.value);
	return ((after & IE_TIE) || (machine.value & 0xa0)) ? -EIO : 0;
}
