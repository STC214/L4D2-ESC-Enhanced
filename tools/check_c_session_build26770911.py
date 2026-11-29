"""Read-only x86 ABI evidence for the C session helper on Steam build 26770911."""

import argparse
import hashlib
from pathlib import Path
import re
import struct

from capstone import Cs, CS_ARCH_X86, CS_MODE_32


class PE:
    def __init__(self, path, digest):
        self.raw = path.read_bytes()
        assert hashlib.sha256(self.raw).hexdigest() == digest, path
        pe = self.word(0x3c)
        assert self.raw[pe:pe + 6] == b'PE\0\0\x4c\x01'
        self.base = self.word(pe + 52)
        table = pe + 24 + struct.unpack_from('<H', self.raw, pe + 20)[0]
        count = struct.unpack_from('<H', self.raw, pe + 6)[0]
        self.sections = [struct.unpack_from('<IIIIIIHHI', self.raw, table + n * 40 + 8)
                         for n in range(count)]
        print(path.name, digest)

    def word(self, offset):
        return struct.unpack_from('<I', self.raw, offset)[0]

    def offset(self, va):
        for _, rva, size, raw, *_ in self.sections:
            delta = va - self.base - rva
            if 0 <= delta < size:
                return raw + delta
        raise ValueError(hex(va))

    def find(self, value, executable=None):
        for _, rva, size, raw, *_, flags in self.sections:
            if executable is not None and bool(flags & 0x20000000) != executable:
                continue
            for match in re.finditer(re.escape(value), self.raw[raw:raw + size]):
                yield self.base + rva + match.start()

    def ptr(self, va):
        return self.word(self.offset(va))

    def dis(self, va, count):
        at = self.offset(va)
        return list(Cs(CS_ARCH_X86, CS_MODE_32).disasm_lite(self.raw[at:at + count], va))

    def vtable(self, name, subobject=0):
        [typedesc] = [va - 8 for va in self.find(b'.?AV' + name + b'@@\0', False)]
        header = struct.pack('<III', 0, subobject, 0)
        locators = [va - 12 for va in self.find(struct.pack('<I', typedesc), False)
                    if self.raw[self.offset(va) - 12:self.offset(va)] == header]
        [table] = [ref + 4 for locator in locators for ref in self.find(struct.pack('<I', locator), False)]
        return table

    def method(self, table, slot, size):
        address = self.ptr(table + 4 * slot)
        return self.describe(f'slot {slot}', address, size)

    def describe(self, label, address, size):
        print(f'{label} RVA={address - self.base:#x}')
        rows = []
        for va, _, op, args in self.dis(address, size):
            if op == 'int3':
                break
            row = f'{op} {args}'.strip()
            print(f'  {va:#x} {row}')
            rows.append(row)
        return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('game', type=Path)
    game = parser.parse_args().game
    engine = PE(game / 'bin/engine.dll', 'd451800729322f25bfc65d58a408edb4f4243a8ea8c26fabccbba4bc7ecc1db3')
    client = PE(game / 'left4dead2/bin/client.dll', '4d01ed9fb856d57ce549b8587c386f361083ee581b001295fac0eff4c835d52d')
    vstdlib = PE(game / 'bin/vstdlib.dll', '37d0c98ddfe7fa199d741dfc24526eb435f71f66d2d0e3d0500c4c1be33cb6c5')
    PE(game / 'bin/gameui.dll', '321ec9b5865582330af61e81eb347da31cc213cc6c95b80d6d98170b8a5fbb40')
    [name] = list(engine.find(b'VEngineClient013\0', False))
    [registrar] = list(engine.find(b'\x68' + struct.pack('<I', name) + b'\x68', True))
    engine.describe('VEngineClient013 registration', registrar, 21)
    factory = engine.ptr(registrar + 6)
    assert engine.raw[engine.offset(factory)] == 0xb8
    table = engine.ptr(engine.ptr(factory + 1))
    assert table == engine.vtable(b'CEngineClient')
    for slot, rva, limit in ((26, 0x5f1a0, 16), (27, 0x5f1b0, 16), (52, 0x5f1c0, 64),
                             (74, 0x5dda0, 16), (107, 0x5cf20, 210)):
        assert engine.ptr(table + slot * 4) == engine.base + rva
        engine.method(table, slot, limit)
    net_table = engine.vtable(b'CNetChan')
    assert any(row.startswith('fsub qword ptr') for row in engine.method(net_table, 3, 48))
    assert engine.method(net_table, 8, 16)[-1] == 'jmp edx'
    [fov] = list(client.find(b'r_flashlightfov\0', False))
    [init] = list(client.find(b'\x68' + struct.pack('<I', fov) + b'\xb9', True))
    client.describe('FOV initializer', init - 10, 37)
    ctor_call = next(row for row in client.dis(init, 17) if row[2] == 'call')
    ctor = client.describe('ConVar constructor', int(ctor_call[3], 16), 90)
    interface_write = [row for row in ctor if row.startswith('mov dword ptr [esi + 0x18],')][-1]
    secondary = int(interface_write.split()[-1], 16)
    create = int(next(row for row in ctor if row.startswith('call ')).split()[-1], 16)
    layout = client.describe('ConVar value layout', create, 242)
    for row in ('mov dword ptr [esi + 0x1c], esi', 'mov dword ptr [esi + 0x30], eax',
                'mov dword ptr [esi + 0x14], eax'):
        assert row in layout
    for module, table in ((client, secondary), (vstdlib, vstdlib.vtable(b'ConVar', 0x18))):
        assert 'mov eax, dword ptr [eax + 0x38]' in module.method(table, 1, 16)
        assert 'fld dword ptr [ebp + 8]' in module.method(table, 2, 25)
        assert module.method(table, 4, 8)[0] == 'sub ecx, 0x18'
    assert vstdlib.ptr(vstdlib.vtable(b'CCvar') + 12 * 4) == vstdlib.base + 0x20b0
    print('PASS engine registration/slots, network queries, ConVar layout and integer setter slot 1')


if __name__ == '__main__':
    main()
