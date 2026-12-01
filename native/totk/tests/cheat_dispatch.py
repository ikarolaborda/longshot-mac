"""Compare the privately generated ARM64 dispatch paths with each unmodified game instruction.
Run with the build's Python, Unicorn 2.1, and its generated longshot_table.inc.
"""
import re
import struct
import sys
from pathlib import Path
from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM
from unicorn import arm64_const as arm

table = Path(sys.argv[1]).read_text()
image_size = int(re.search(r'LS_IMAGE_SIZE (\d+)', table)[1])
flags = ((image_size + 0x3fff) & ~0x3fff) + int(re.search(r'LS_FIRST_FLAG (\d+)', table)[1])
page = ((image_size + 0x3fff) & ~0x3fff) + 0x4000
words = [int(x, 16) for x in re.findall(r'0x[\da-f]+', table.split('ls_words[] = {')[1].split('};')[0])]
sites = [tuple(map(lambda s: int(s, 16), row)) for row in re.findall(
    r'\{(0x[\da-f]+), (0x[\da-f]+), (0x[\da-f]+)\}', table)]
memory, stack = 0x10000000, 0x20000000
cpu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
cpu.mem_map(0, page + 0x4000)
cpu.mem_map(memory, 0x10000)
cpu.mem_map(stack, 0x10000)
cpu.mem_write(page, struct.pack(f'<{len(words)}I', *words))
regs = [getattr(arm, 'UC_ARM64_REG_X'+str(i)) for i in range(31)]
vectors = [getattr(arm, 'UC_ARM64_REG_Q'+str(i)) for i in range(32)]
state = regs + vectors + [arm.UC_ARM64_REG_NZCV, arm.UC_ARM64_REG_SP, arm.UC_ARM64_REG_PC]
fmt_float = lambda f: struct.unpack('<I', struct.pack('<f', f))[0]


def execute(site, opcode, gated, enabled, condition, maximum, key=memory):
    cpu.mem_write(memory, b'\x11'*0x400)
    cpu.mem_write(memory + 24, struct.pack('<I', maximum))
    cpu.mem_write(stack, b'\x22'*0x10000)
    cpu.mem_write(flags, bytes([int(enabled)]) * 128)
    cpu.mem_write(site, struct.pack('<I', opcode))
    cpu.ctl_remove_cache(site, site + 4)
    for reg in regs:
        cpu.reg_write(reg, memory)
    cpu.reg_write(arm.UC_ARM64_REG_X2, key)
    for i, reg in enumerate(vectors):
        cpu.reg_write(reg, fmt_float(i + 1.0))
    cpu.reg_write(arm.UC_ARM64_REG_SP, stack + 0x8000)
    cpu.reg_write(arm.UC_ARM64_REG_NZCV, condition << 28)
    pc = site
    for _ in range(32):
        cpu.emu_start(pc, 0xffffffffffffffff, count=1)
        pc = cpu.reg_read(arm.UC_ARM64_REG_PC)
        if not gated or not page <= pc < page + 4*len(words):
            break
    else:
        raise AssertionError('Dispatcher did not return')
    return ([cpu.reg_read(reg) for reg in state], bytes(cpu.mem_read(memory, 0x400)),
            bytes(cpu.mem_read(stack+0x8000, 0x100)))


checked = 0
for site, original, branch in sites:
    dest = site + ((branch & 0x3ffffff) << 2)
    index = (dest-page)//4
    ident = (words[index+2] >> 10 & 0xfff) - (flags & 0xfff)
    for condition in (0, 4, 8, 15):
        for maximum in (0, 160):
            baseline = execute(site, original, False, False, condition, maximum)
            off = execute(site, branch, True, False, condition, maximum)
            assert off == baseline, (hex(site), 'disabled path')
            on, data, _ = execute(site, branch, True, True, condition, maximum)
            assert on[16] == memory and on[-2] == stack + 0x8000, (hex(site), 'scratch register or stack')
            if ident == 1:
                assert struct.unpack_from('<I', data, 8)[0] == (maximum or 0x11111111)
            elif ident == 2:
                assert on[len(regs)] == fmt_float(3)
            elif ident == 4:
                assert struct.unpack_from('<I', data, 0x44)[0] == fmt_float(3)
            elif ident == 16:
                assert on[len(regs)+8] == fmt_float(100)
            elif ident == 22:
                assert on[8] == fmt_float(2)
            elif ident == 32 or ident == 33:
                assert on[1] == 0
            elif ident == 38:
                assert on[0] == 1 and on[-1] == memory
            elif ident == 80:
                assert on[8] == 0x11111111
                sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/mac"))
                from gd_names import murmur3
                full, saved, _ = execute(site, branch, True, True, condition, maximum, murmur3(b'PlayerStatus.CurrentRupee'))
                assert full[8] == 999999 and saved == data and full[-3] == condition << 28
            checked += 1
print(f'{len(sites)} sites, {checked} enabled/disabled cases passed')
