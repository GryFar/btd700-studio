"""Read endpoint format and sessions through Windows Core Audio. No mixer writes."""
import ctypes as c, uuid, winreg, time, sys, os
from contextlib import contextmanager
P, U, I, F, Q = c.c_void_p,c.c_uint32,c.c_int32,c.c_float,c.c_int64
by, ptr = c.byref, c.POINTER
com=c.OleDLL("ole32")
def guid(v):
    return (c.c_ubyte*16).from_buffer_copy(uuid.UUID(v).bytes_le)
def invoke(obj,idx,sig,*args):
    vtable=c.cast(obj,ptr(ptr(P)))[0]
    code=c.WINFUNCTYPE(I,P,*sig)(vtable[idx])(obj,*args)
    if code<0: raise OSError('Core Audio %s / 0x%08X'%(idx,code&0xffffffff))
    return code
def release(obj):
    if obj: invoke(obj,2,())
def getid(ep):
    s=P()
    invoke(ep,5,[ptr(P)],by(s))
    try:return c.wstring_at(s)
    finally:com.CoTaskMemFree(s)
def usb_btd700(interface, physical=''):
    """Identify only the BTD 700 audio function, even behind Intel SST."""
    # The physical USB path takes priority when Windows exposes a proxy.
    raw = (physical or interface or '').upper()
    if raw.startswith('{') and '}.' in raw:
        raw = raw.split('}.', 1)[1]
    return raw.startswith('USB\\VID_3542&PID_3001&MI_02\\')

def name(ep):
    key=r'SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Render'+'\\'+ep.split('.')[-1]+r'\Properties'
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,key) as k:
        def val(id):return winreg.QueryValueEx(k,id)[0]
        def optional(index):
            try: result=val('{b3f8fa53-0004-438e-9003-51a46e139bfc},'+str(index))
            except OSError: return ''
            return result if isinstance(result,str) else ''
        device=optional(6)
        if usb_btd700(optional(2),optional(39)):
            device='BTD 700'
        elif device.strip().upper()=='BTD 700':
            # A name by itself is insufficient grounds for selecting an output.
            device='BTD 700 (unverified)'
        label=val('{a45c254e-df1c-4efd-8020-67d146a850e0},2')
        return device,label
def api(ep,id):
    o=P()
    invoke(ep,3,(P,U,P,ptr(P)),guid(id),23,None,by(o))
    return o
@contextmanager
def endpoints():
    com.CoInitializeEx(None,0)
    items=[]; enum=P(); coll=P()
    try:
        com.CoCreateInstance(guid('bcde0395-e52f-467c-8e3d-c4579291692e'),None,23,guid('a95664d2-9614-4f35-a746-de8db63617e6'),by(enum))
        invoke(enum,3,[I,U,ptr(P)],0,1,by(coll))
        n=U();invoke(coll,3,[ptr(U)],by(n))
        for i in range(n.value):
            o=P();invoke(coll,4,[U,ptr(P)],i,by(o));items.append(o)
        yield enum,items
    finally:
        for o in items:release(o)
        release(coll);release(enum);com.CoUninitialize()
def defaults(en):
    for role in (0,1,2):
        ep=P()
        try:
            invoke(en,4,[I,I,ptr(P)],0,role,by(ep)); print(['Console','Media','Chat'][role],name(getid(ep)))
        finally: release(ep)
def scalar(obj,i):
    x=F();invoke(obj,i,[ptr(F)],by(x));return round(x.value,4)
def sessions(ep):
    import psutil
    sm=api(ep,'77aa99a0-1bd6-484f-8bc7-2c654c9a9b6f')
    coll=P()
    try:
        invoke(sm,5,[ptr(P)],by(coll));n=I();invoke(coll,3,[ptr(I)],by(n))
        for k in range(n.value):
            ses=P();s2=P();vol=P();meter=P()
            try:
                invoke(coll,4,[I,ptr(P)],k,by(ses)); state=I();invoke(ses,3,[ptr(I)],by(state))
                invoke(ses,0,[P,ptr(P)],guid('bfb7ff88-7239-4fc9-8fa2-07c950be9c6d'),by(s2))
                pid=U();invoke(s2,14,[ptr(U)],by(pid))
                try: proc=psutil.Process(pid.value).name() if pid.value else 'system'
                except psutil.Error: continue
                if not state.value and proc.lower()!='spotify.exe':continue
                if proc.lower() not in ['spotify.exe','system','steelseriessonar.exe','chrome.exe','msedge.exe','comet.exe','firefox.exe','gta5.exe','discord.exe','vlc.exe','tidal.exe','applemusic.exe','telegram.exe','audiodg.exe']:proc='other'
                invoke(ses,0,[P,ptr(P)],guid('87ce5498-68d6-44e5-9215-6da47ef883d8'),by(vol))
                invoke(ses,0,[P,ptr(P)],guid('c02216f6-8c67-4b5b-9d00-d008e73e0064'),by(meter))
                print(' ',proc,'state',state.value,'vol',scalar(vol,4),'peak',scalar(meter,3))
            except Exception as ex: print(' session',ex)
            finally:
                for o in (vol,meter,s2,ses):release(o)
    finally:release(coll);release(sm)
def _active_sources(ep):
    """Read render sessions on one endpoint. Return (active, active Spotify)."""
    active=False
    import psutil
    mgr=api(ep,'77aa99a0-1bd6-484f-8bc7-2c654c9a9b6f')
    coll=P()
    try:
        invoke(mgr,5,[ptr(P)],by(coll))
        n=I();invoke(coll,3,[ptr(I)],by(n))
        for k in range(n.value):
            ses=P();control=P()
            try:
                invoke(coll,4,[I,ptr(P)],k,by(ses))
                state=I();invoke(ses,3,[ptr(I)],by(state))
                if state.value!=1:continue
                active=True
                invoke(ses,0,[P,ptr(P)],guid('bfb7ff88-7239-4fc9-8fa2-07c950be9c6d'),by(control))
                pid=U();invoke(control,14,[ptr(U)],by(pid))
                if pid.value and psutil.Process(pid.value).name().lower()=='spotify.exe':
                    return True,True
            except (psutil.Error,OSError):
                continue
            finally:
                release(control); release(ses)
        return active,False
    finally:
        release(coll); release(mgr)

def spotify_active(ep):
    """Compatible single-endpoint check."""
    return _active_sources(ep)[1]

def spotify_route(btd_ep, eps):
    """Call during BTD playback. SONAR denotes concurrent active sessions,
    not an assertion that every sample in the mix originated in Spotify."""
    try:
        active,direct=_active_sources(btd_ep)
        if direct:return 'SPOTIFY'
        if not active:return 'OTHER'
    except (OSError,ImportError):
        return 'UNKNOWN'
    unknown=False
    for ep in eps:
        if ep==btd_ep:continue
        try:
            device,label=name(getid(ep))
            if (label.casefold()=='steelseries sonar - media' and
                    'steelseries sonar' in device.casefold() and spotify_active(ep)):
                return 'SONAR'
        except (OSError,ImportError):
            unknown=True
    return 'UNKNOWN' if unknown else 'OTHER'

def _endpoint_level(ep,iid,index):
    # Intel SST may expose endpoint volume but omit IAudioMeterInformation.
    obj=P()
    try:
        obj=api(ep,iid)
        return scalar(obj,index)
    except OSError:
        return 'n/a'
    finally:
        release(obj)

def report():
    with endpoints() as (en,eps):
        defaults(en)
        for ep in eps:
            try:
                info=name(getid(ep))
                vol=_endpoint_level(ep,'5cdf2c82-841e-4546-9722-0cf74078229a',9)
                peak=_endpoint_level(ep,'c02216f6-8c67-4b5b-9d00-d008e73e0064',3)
                print(*info,'master',vol,'peak',peak)
                if info[0]=='BTD 700':print('  Spotify route',spotify_route(ep,eps))
                sessions(ep)
            except (OSError,ImportError) as e:print('Endpoint unavailable:',e)
if __name__=='__main__':report()
