# @category Remap
# args: outfile start:len [start:len ...]  -> linear disassembly written to outfile
from ghidra.program.model.address import AddressSet
from ghidra.app.cmd.disassemble import DisassembleCommand
args = getScriptArgs(); out = open(args[0], "w")
af = currentProgram.getAddressFactory(); lst = currentProgram.getListing()
for a in args[1:]:
    s, n = a.split(":"); addr = af.getAddress(s); end = addr.add(int(n, 16) - 1)
    while addr.compareTo(end) <= 0:
        ins = lst.getInstructionAt(addr)
        if ins is None:
            DisassembleCommand(addr, AddressSet(addr, addr.add(3)), False).applyTo(currentProgram)
            ins = lst.getInstructionAt(addr)
        if ins is None:
            addr = addr.add(2); continue
        out.write("%s %s\n" % (addr, ins)); addr = addr.add(ins.getLength())
out.close()
