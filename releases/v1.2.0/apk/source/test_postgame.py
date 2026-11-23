#!/usr/bin/env python3
"""Verify the published APK and execute a bounded interpreter of its ARM64 guard.

This checks B, CBZ, STP and RET only; it does not emulate the full engine.
"""
import hashlib
from pathlib import Path
import struct
import zipfile

APK = Path(__file__).resolve().parents[1] / 'NBA2K20-Mobile-Mod-v1.2.0.apk'
LIB = 'lib/arm64-v8a/libnba2k20_clean_opt.so'
ENTRY, CAVE, CONTINUE = 0xd70bb8, 0x1755800, 0xd70bbc

def signed(v,n):return v-(1<<n) if v&(1<<(n-1)) else v

def run(code,scene,flags,stop):
    regs=[0x1122334400000000+i for i in range(31)]
    regs[1]=scene;regs[30]=0x50000000
    sp=0x40008000;pc=ENTRY;memory={}
    initial=(regs[:],sp,flags,memory.copy())
    for _ in range(12):
        if pc==stop:return (regs,sp,flags,memory),initial
        assert 0 <= pc <= len(code)-4, 'Unexpected control flow'
        w=struct.unpack_from('<I',code,pc)[0]
        if w&0xfc000000==0x14000000:
            pc+=signed(w&0x3ffffff,26)*4
        elif w&0x7f000000==0x34000000:
            value=regs[w&31]
            if not (w>>31):value&=0xffffffff
            pc+=signed((w>>5)&0x7ffff,19)*4 if value==0 else 4
        elif w==0xa9bc5ff8:
            sp-=0x40;memory[sp]=regs[24];memory[sp+8]=regs[23];pc+=4
        elif w==0xd65f03c0:pc=regs[30]
        else:raise AssertionError('Unexpected instruction '+hex(w))
    raise AssertionError('Did not reach expected continuation')

with zipfile.ZipFile(APK) as archive:
    assert archive.testzip() is None
    assert len(set(archive.namelist())) == len(archive.namelist())
    actual = archive.read(LIB)
assert hashlib.sha256(APK.read_bytes()).hexdigest() == '29f721700c999a244becfb7e138eb17184c768d79ec1f1cef0416c22812dd025'
assert hashlib.sha256(actual).hexdigest() == '56d2b07a2a5f0e3c9260fa94a47f0688f4a1599237b0b6deda78327b74c662a2'
assert actual[ENTRY:ENTRY+4].hex() == '12932714'
assert actual[CAVE:CAVE+16].hex() == '610000b4f85fbca9ed6cd817c0035fd6'
assert actual[0x1aab2d8:0x1aab2e8].hex() == '089162d31f0d00f108919f9a08f57ed3'
assert actual[0x1755054:0x1755064].hex() == 'e00313aafd7b41a9f353c2a8c0035fd6'
# Reference execution of the original entry stack-save, prior to redirection.
base = bytearray(actual)
base[ENTRY:ENTRY+4] = bytes.fromhex('f85fbca9')
cases=0
for flags in [0,0xa0000000,0xf0000000]:
    state,initial=run(actual,0,flags,0x50000000)
    assert state==initial;cases+=1
    for scene in [1,0x100000000,0x123456789abc]:
        state,_=run(actual,scene,flags,CONTINUE)
        baseline,_=run(base,scene,flags,CONTINUE)
        assert state==baseline;cases+=1
# Confirm that representative defects are rejected by the behavioral checks.
mutations={'missing_entry_redirect':(ENTRY,base[ENTRY:ENTRY+4]),
 '32bit_scene_test':(CAVE,bytes.fromhex('61000034')),
 'missing_stack_save':(CAVE+4,bytes.fromhex('1f2003d5')),
 'bad_continuation':(CAVE+8,bytes.fromhex('ee6cd817'))}
for name,(offset,value) in mutations.items():
    bad=bytearray(actual);bad[offset:offset+4]=value
    try:
        if name=='missing_entry_redirect':
            state,initial=run(bad,0,0,0x50000000);assert state==initial
        else:
            state,_=run(bad,0x100000000,0,CONTINUE)
            baseline,_=run(base,0x100000000,0,CONTINUE);assert state==baseline
    except AssertionError:pass
    else:raise AssertionError('Missed mutation '+name)
print(f'PASS: APK/library integrity, {cases} bounded instruction cases and {len(mutations)} rejected guard mutations.')
