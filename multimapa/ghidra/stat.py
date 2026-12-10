# @category Remap
from ghidra.program.model.address import AddressSet
from ghidra.app.cmd.disassemble import DisassembleCommand
af = currentProgram.getAddressFactory(); lst = currentProgram.getListing()
for a in getScriptArgs():
    s, n = a.split(":"); addr = af.getAddress(s); end = addr.add(int(n, 16) - 1)
    ok = bad = 0; calls = 0; lit = 0
    while addr.compareTo(end) <= 0:
        ins = lst.getInstructionAt(addr)
        if ins is None:
            DisassembleCommand(addr, AddressSet(addr, addr.add(3)), False).applyTo(currentProgram)
            ins = lst.getInstructionAt(addr)
        if ins is None:
            bad += 1; addr = addr.add(2); continue
        ok += 1
        m = ins.getMnemonicString()
        if m in ("call", "calla"): calls += 1
        if m == "ld.a" or m == "lea": lit += 1
        addr = addr.add(ins.getLength())
    print("STAT %s len=%s instr=%d invalidos=%d (%.1f%% validos) call=%d ld.a/lea=%d" % (s, n, ok, bad, 100.0*ok/max(1,ok+bad), calls, lit))
