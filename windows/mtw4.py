"""Query only the streaming statistic, through the paired MTW4's GAIA3 service.
No new pairing, configuration, subscriptions or audio playback.
"""
import re, socket, sys, time, winreg, struct, functools, operator
from pathlib import Path

def paired():
    devices = r'SYSTEM\CurrentControlSet\Services\BTHPORT\Parameters\Devices'
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, devices) as root:
        for i in range(winreg.QueryInfoKey(root)[0]):
            addr = winreg.EnumKey(root, i)
            if not re.fullmatch('[a-fA-F0-9]{12}', addr): continue
            with winreg.OpenKey(root,addr) as d:
                try:
                    name = winreg.QueryValueEx(d,'Name')[0].split(b'\0')[0]
                    winreg.QueryValueEx(d,'COD')
                except OSError: continue
                if name != b'MOMENTUM TW 4':continue
                channels = set()
                for key in ['CachedServices','DynamicCachedServices']:
                    try:
                        with winreg.OpenKey(d,key) as cache:
                            for j in range(winreg.QueryInfoKey(cache)[1]):
                                record=winreg.EnumValue(cache,j)[1]
                                if not isinstance(record,bytes): continue
                                uuid=bytes.fromhex('a2129ff3 081b 4c45 8afe 469d9c4842ec')
                                if uuid not in record or b'GAIA' not in record:continue
                                m=re.search(rb'\x19\x00\x03\x08(.)',record.split(uuid,1)[1],re.S)
                                if m and m[1][0] in (11,12): channels.add(m[1][0])
                    except OSError:continue
                if channels:
                    yield ':'.join(re.findall('..',addr.upper())), sorted(channels)

def receive(s,n,limit):
    buf=bytearray()
    while len(buf)<n:
        remaining=limit-time.monotonic()
        if remaining<=0: raise TimeoutError('GAIA timeout')
        s.settimeout(remaining)
        chunk=s.recv(n-len(buf))
        if not chunk: raise ConnectionError('GAIA connection closed')
        buf.extend(chunk)
    return bytes(buf)

def query(s,vendor,cmd,data=b''):
    allowed={(29,4),(29,0x1800),(29,0x1801),(29,0x1802),(0x495,0x0800),(0x495,0x081A)}
    if (vendor,cmd) not in allowed: raise ValueError('Only telemetry is supported')
    s.settimeout(2.2)
    s.sendall(struct.pack('>BBBBHH',255,3,0,len(data),vendor,cmd)+data)
    return read_response(s,vendor,cmd)

def read_response(s,vendor,cmd):
    """Receive a matching GAIA reply. Does not transmit or change a setting."""
    until=time.monotonic()+2.4
    while True:
        if receive(s,1,until)!=b'\xff':continue
        v,flags=receive(s,2,until)
        if v!=3 or flags&~3:raise ValueError("Unexpected GAIA header")
        rawlen=receive(s,2 if flags&2 else 1,until)
        n=int.from_bytes(rawlen,'big')
        if n>8192: raise ValueError("Oversize GAIA response")
        raw=receive(s,4+n+(flags&1),until)
        if flags&1 and functools.reduce(operator.xor,bytes([255,v,flags])+rawlen+raw)!=0:raise ValueError("GAIA checksum")
        vid,reply=struct.unpack('>HH',raw[:4])
        if vid!=vendor:continue
        if reply==(cmd|0x180):return 'error',raw[4:4+n]
        if reply==(cmd|0x100):return 'ok',raw[4:4+n]

def parse(data):
    if len(data)<3 or data[1:3]!=b'\0\1' or data[0] not in (0,1):raise ValueError("Not streaming statistics")
    i=3; fields={}
    while i<len(data):
        if len(data)-i<3:raise ValueError("Incomplete field")
        tag,flags,n=data[i:i+3];i+=3
        if i+n>len(data) or tag<=max(fields,default=0):raise ValueError("Invalid GAIA statistics")
        fields[tag]=(flags,data[i:i+n]);i+=n
    return fields

def diagnostic(s):
    status,model=query(s,29,4)
    print('Headset:',status,model[:36],flush=True)
    if status!='ok' or not any(n in model.upper() for n in (b'MOMENTUM TW 4',b'MTW4',b'MOMENTUM TRUE WIRELESS 4')):
        raise ValueError('MTW4 model not confirmed')
    for v,c,p in [(0x495,0x800,b''),(0x495,0x81a,b''),(29,0x1800,b'\0\0')]:
        st,b=query(s,v,c,p)
        print('GET %04x/%04x:'%(v,c),st,b[:32].hex(),flush=True)
    for k in range(3):
        st,b=query(s,29,0x1801,b'\0\1\0')
        print('GET streaming statistics:',st,b[:45].hex(),flush=True)
        if st!='ok':return
        f=parse(b)
        flags,rate=f.get(3,(None,b''))
        print('kbps:',int.from_bytes(rate,'big')/1000 if flags==0 and len(rate)==4 and any(rate) else 'unavailable',flush=True)
        if k<2:time.sleep(1)

if __name__=='__main__':
    items=list(paired())
    if len(items)!=1:sys.exit('Expected one paired MOMENTUM TW 4, got '+str(len(items)))
    addr,channels=items[0]
    print('GAIA services for MTW4:',channels,flush=True)
    if '--read' not in sys.argv:sys.exit(0)
    for channel in channels:
        with socket.socket(socket.AF_BLUETOOTH,socket.SOCK_STREAM,socket.BTPROTO_RFCOMM) as sock:
            sock.settimeout(5)
            try: sock.connect((addr,channel))
            except OSError as err:
                print('MTW4 control channel:',channel,type(err).__name__,err.errno,flush=True)
                continue
            diagnostic(sock)
            break
    else: sys.exit(2)
