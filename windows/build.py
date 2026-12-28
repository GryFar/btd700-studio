"""Generate the Windows read-only subset from sobalap/btd700ctl 747f3d6. LGPL-2.1."""
import re, os, subprocess
from pathlib import Path
here = Path(__file__).resolve().parent
os.chdir(here)
src = here.parent/'upstream'
proto = (src/'src/protocol_impl.h').read_text()
header = (src/'include/btd700/btd700_c.h').read_text()
source = (src/'src/btd700.c').read_text()
def match(regex, text):
    m = re.search(regex,text,re.S|re.M)
    if not m: raise RuntimeError('Upstream layout changed: '+regex)
    return m
out = ['// Generated from upstream btd700ctl. LGPL-2.1. See build.py.',
       'namespace Btd700Ctl { internal static class P {']
for name in 'VENDOR_ID PID USAGE_PAGE USAGE REPORT_ID MARKER_HOST_CMD MARKER_DONGLE_RSP'.split():
    n = match(r'^#define\s+BTD700_'+name+r'\s+(0x[0-9a-fA-F]+)',proto)[1]
    out.append('public const '+('ushort' if int(n,16)>255 else 'byte')+' '+name+'='+n+';')
for label,n in re.findall(r'BTD700_((?:AUDIO_MODE|TRANSPORT|STATE|RES|FREQ)_\w+)\s*=\s*(\d+)',header):
    out.append(f'public const int {label}={n};')
for label,n in re.findall(r'#define\s+BTD700_CODEC_MASK_(\w+)\s+\(1 << (\d)\)',header):
    out.append(f'public const int CODEC_{label}=1 << {n};')
out.append('}\ninternal sealed partial class Sample {')
# Port only the original GET operations. No setter or raw command path.
for name, code, fields in [('firmware_version',18,['major','minor','build']),('state',6,['state']),
        ('audio_config',1,['mode','transport']),('active_codec',5,['codec']),('audio_quality',8,['resolution','frequency'])]:
    body=match(r'btd700_error_t btd700_driver_'+name+r'\(.*?\) \{(.*?)^\}',source)[1]
    key=match(r'send_and_receive\(drv, (CMD_GET_[A-Z_]+), NULL, 0, resp, &resp_len\)',body)[1]
    op=int(match(r'^#define\s+'+key+r'\s+(0x[0-9a-fA-F]+)',proto)[1],16)
    if op!=code: raise ValueError(key)
    minimum=max(int(x) for x in re.findall(r'resp\[(\d)\]',body))-3
    if name=='active_codec': minimum=1
    if name=='firmware_version': minimum=3
    out.append('public int '+','.join(fields)+';')
    out.append('public void '+name+'_read(HidLink dev){byte[] resp=dev.Query('+str(op)+','+str(minimum)+');')
    if name=='active_codec':out.append('if(resp[3]==1) resp[5]=0;')
    if name=='firmware_version':out.append('if(resp[3]==3) resp[7]=0;')
    for field in fields:
        lhs=r'\*out' if len(fields)==1 else 'out->'+field
        expr=match(lhs+r'\s*=\s*([^;\n]*resp\[[0-9]+\][^;\n]*);',body)[1]
        expr=re.sub(r'\((?:btd700_[a-z_]+_t|uint16_t)\)','',expr)
        if not re.fullmatch(r'(?:(?:resp\[[4-7]\])|[() |<8])+',expr): raise ValueError(expr)
        out.append(field+'='+expr+';')
    if name=='audio_config':out.append('if(resp[3]>=3 && resp[6]>=1 && resp[6]<=2) transport=resp[6];')
    out.append('}')
out.append('}}')
Path('Protocol.cs').write_text('\n'.join(out)+'\n',encoding='utf-8')
csc=Path(os.environ['SystemRoot'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
base=[str(csc),'/nologo','/codepage:65001','/optimize+','/platform:x64','/warn:4']
files=['HidLink.cs','Protocol.cs','Sample.cs']
subprocess.run(base+['/out:../btd700ctl.exe']+files+['Probe.cs'],check=True)
if Path('Monitor.cs').is_file():
    opts=['/win32icon:Monitor.ico'] if Path('Monitor.ico').exists() else []
    subprocess.run(base+['/target:winexe','/out:../BTD700-Monitor.exe']+opts+files+['Monitor.cs','Meter.cs','Studio.cs','Sound.cs'],check=True)
