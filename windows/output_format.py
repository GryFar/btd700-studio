import os, sys, struct, ctypes as c
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from coreaudio import endpoints, getid, name, com, P, I, guid, by, api, invoke, ptr, release
W=c.c_wchar_p

def getfmt(pc, ac, uid, mix=False):
    p=P()
    if mix: invoke(ac,8,[ptr(P)],by(p))
    else:invoke(pc,4,[W,I,ptr(P)],uid,0,by(p))
    try:
        if not p: raise ValueError('No endpoint')
        data=c.string_at(p,18)
        tag, channels, rate, avg, align, bits, extra=struct.unpack('<HHIIHHH',data)
        print('MIX' if mix else 'USB',channels,rate,avg,align,bits,tag,extra,flush=True)
        if tag!=65534 or extra!=22 or channels!=2: raise ValueError('Unrecognized format')
        full=c.string_at(p,40)
        if struct.unpack_from('<I',full,24)[0]!=(3 if mix else 1):raise ValueError('Subtype')
        return full
    finally:com.CoTaskMemFree(p)

def with_rate(blob,hz,bits):
    a=c.create_string_buffer(blob)
    align=2*(bits//8)
    struct.pack_into('<IIHHHH',a,4,hz,hz*align,align,bits,22,bits)
    return a

def run(mode):
    with endpoints() as (en,eps):
        match=[ep for ep in eps if name(getid(ep))[0]=='BTD 700']
        if len(match)!=1:raise ValueError('USB')
        ep=match[0]; uid=getid(ep); pc=P();ac=P()
        try:
            com.CoCreateInstance(guid('870af99c-171d-4f9e-af0d-e63df40c2bc9'),None,23,guid('f8679f50-850a-41cf-9c72-430f290290c8'),by(pc))
            ac=api(ep,'1cb9ad4c-dbfa-4c32-b178-c2f568a703b2')
            old=getfmt(pc,ac,uid)
            mix=getfmt(pc,ac,uid,True)
            hz,bits=(48000,16) if mode=='--16-48' else (44100,16) if mode=='--16-44' else (44100,24)
            fmt=with_rate(old,hz,bits)
            mf=with_rate(mix,hz,32)
            if invoke(ac,7,[I,P,P],1,fmt,None)!=0:raise ValueError('Unsupported')
            if mode=='--status':return
            if mode not in ('--24-44','--16-44','--16-48'):raise ValueError('Mode')
            if old==fmt.raw[:40]:return
            if (struct.unpack_from('<I',old,4)[0],struct.unpack_from('<H',old,18)[0]) not in [(48000,16),(44100,16),(44100,24),(48000,24)]:raise ValueError('Unexpected source')
            invoke(pc,6,[W,P,P],uid,fmt,None if bits==16 else mf)
            try:
                if getfmt(pc,ac,uid)!=fmt.raw[:40]:raise ValueError('Device rejected format')
            except Exception:
                invoke(pc,6,[W,P,P],uid,c.create_string_buffer(old),None)
                raise
        finally:release(ac);release(pc)
if __name__=='__main__':
    try:
        run(sys.argv[1] if len(sys.argv)==2 else '--status')
        print('OK FORMAT')
    except Exception as ex:
        print('ERROR FORMAT',str(ex))
        sys.exit(1)