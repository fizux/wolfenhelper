"""Helpers for poking at CW.EXE (16-bit MZ, MS-C 1.04 / Lattice small model)."""
import struct, sys
from capstone import Cs, CS_ARCH_X86, CS_MODE_16

class Exe:
    def __init__(self, path):
        self.raw = open(path, 'rb').read()
        h = struct.unpack('<14H', self.raw[2:30])
        (self.cblp, self.cp, self.nreloc, self.hdrparas, _, _, self.ss, self.sp,
         _, self.ip, self.cs, self.reloff, _, _) = h[:14]
        self.img = self.raw[self.hdrparas * 16:]
        self.relocs = [struct.unpack('<HH', self.raw[self.reloff + 4*i:self.reloff + 4*i + 4])
                       for i in range(self.nreloc)]
        self.md = Cs(CS_ARCH_X86, CS_MODE_16)

    def dis(self, start, end, base=0):
        """Linear disassembly of image[start:end]; base = segment start (image offset)."""
        off = start
        while off < end:
            got = False
            for i in self.md.disasm(self.img[off:min(end, off + 16)], off - base):
                yield off, i
                off += i.size
                got = True
                break
            if not got:
                yield off, None
                off += 1

if __name__ == '__main__':
    e = Exe(sys.argv[1])
    print('image size %#x  entry %04x:%04x  ss:sp %04x:%04x  relocs %s' % (
        len(e.img), e.cs, e.ip, e.ss, e.sp, [('%04x:%04x' % (s, o)) for o, s in e.relocs]))
    if len(sys.argv) > 2:
        s, n = int(sys.argv[2], 16), int(sys.argv[3], 16)
        base = int(sys.argv[4], 16) if len(sys.argv) > 4 else 0
        for off, i in e.dis(s, s + n, base):
            print('%05x  %s' % (off, ('%-6s %s' % (i.mnemonic, i.op_str)) if i else 'db %02x' % e.img[off]))
