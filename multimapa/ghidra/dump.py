# @category Remap
from ghidra.program.model.address import AddressSet
from ghidra.app.cmd.disassemble import DisassembleCommand
af = currentProgram.getAddressFactory()
lst = currentProgram.getListing()
for a in getScriptArgs():
    s, n = a.split(":")
    addr = af.getAddress(s); end = addr.add(int(n, 16) - 1)
    print("==== %s len %s" % (s, n))
    while addr.compareTo(end) <= 0:
        ins = lst.getInstructionAt(addr)
        if ins is None:
            DisassembleCommand(addr, AddressSet(addr, addr.add(3)), False).applyTo(currentProgram)
            ins = lst.getInstructionAt(addr)
        if ins is None:
            print("%s  ??" % addr); addr = addr.add(2); continue
        print("%s  %-12s %s" % (addr, "".join("%02x" % (b & 0xff) for b in ins.getBytes()), ins))
        addr = addr.add(ins.getLength())
