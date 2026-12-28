"""Optional GAIA3 stream monitor. Send a line only when an actual field is returned."""
import sys, socket, time, os, ctypes, struct
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mtw4 import paired,query,parse
from tw4_control import battery

def emit(line):
    print(line, flush=True)

def radio():
    import ctypes as c
    dll=c.WinDLL('bthprops.cpl',use_last_error=True)
    dll.BluetoothFindFirstRadio.restype=c.c_void_p
    dev=c.c_void_p()
    handle=dll.BluetoothFindFirstRadio(c.byref(c.c_ulong(4)),c.byref(dev))
    if not handle:return False
    dll.BluetoothFindRadioClose(c.c_void_p(handle))
    c.windll.kernel32.CloseHandle(dev)
    return True

def fields_page(s):
    start=0; fields={}
    for _ in range(12):
        res,page=query(s,29,0x1801,bytes((0,1,start)))
        if res!='ok':return None
        items=parse(page)
        if items and min(items)<=start: raise ValueError('Replayed statistics')
        fields.update(items)
        if not page[0]:return fields
        if not items or max(items)<=start:raise ValueError("No progress in statistics")
        start=max(items)
    raise ValueError("Unexpected page count")

def number(fields,key,size,signed=False):
    flags,data=fields.get(key,(None,b''))
    return int.from_bytes(data,'big',signed=signed) if flags==0 and len(data)==size else None

def stats(s):
    f=fields_page(s)
    if f is None:return 'UNSUPPORTED'
    value=number(f,3,4)
    if not value:return 'EMPTY'
    codec=number(f,1,1)
    if codec is None:return 'NO_CODEC'
    return 'BPS %d %d'%(value,codec)

def individual(s):
    # Qualcomm GAIA GET_STATISTICS_VALUES, category 1, field 3 only.
    status,r=query(s,29,0x1802,bytes.fromhex('000103'))
    if status!='ok' or len(r)!=10 or r[:6]!=bytes.fromhex('000001030004'):return None
    return int.from_bytes(r[6:],'big') or None

def live(s,extra=False):
    fields=fields_page(s)
    if fields is None:return 'UNSUPPORTED'
    rate=number(fields,3,4) or (individual(s) if extra else None)
    codec=number(fields,1,1)
    if codec is None:return 'NO_CODEC'
    flag=number(fields,2,1)
    rssi=number(fields,4,2,True)
    quality=number(fields,5,2)
    return 'LIVE '+' '.join(str(i) if i is not None else '-' for i in (rate or None,codec,flag,rssi,quality))

def monitor():
    if not radio():return 'OFF'
    paired_set=list(paired())
    if len(paired_set)!=1:return 'NOT_PAIRED'
    addr,channels=paired_set[0]
    for ch in channels:
        with socket.socket(socket.AF_BLUETOOTH,socket.SOCK_STREAM,socket.BTPROTO_RFCOMM) as s:
            s.settimeout(5)
            try:s.connect((addr,ch))
            except OSError:continue
            ok,model=query(s,29,4)
            if ok!='ok' or not any(tag in model.upper() for tag in [b'MOMENTUM TW 4',b'MOMENTUM TRUE WIRELESS 4',b'MTW4']):return 'MODEL'
            tick=0
            while True:
                result=live(s,tick%10==0)
                if result=='UNSUPPORTED':return result
                emit(result)
                if tick % 45 == 0:
                    try:
                        emit("BAT %d %d %d" % battery(s))
                    except (OSError, ValueError, struct.error):
                        # A missing optional battery report does not end streaming stats.
                        emit("BAT -1 -1 -1")
                tick+=1
                time.sleep(1)
    return 'NO_LINK'

if __name__=='__main__':
    try:emit(monitor())
    except (ValueError, OSError, struct.error,IndexError):emit('NO_LINK')
