// Windows HID transport for btd700ctl, read-only commands. LGPL-2.1.
// Uses standard Windows HID and SetupAPI, without replacing the device driver.
using System;
using System.IO;
using System.ComponentModel;
using System.Collections.Generic;
using System.Diagnostics;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;
using System.Threading;

namespace Btd700Ctl {
internal sealed class HidLink : IDisposable {
    [StructLayout(LayoutKind.Sequential)]
    struct Interface { public int Size; public Guid ClassId; public int Flags; public IntPtr Reserved; }
    [StructLayout(LayoutKind.Sequential,Size=64)]
    struct Cap { public ushort Usage,Page,ReadBytes,WriteBytes; }
    [DllImport("hid.dll")] static extern void HidD_GetHidGuid(out Guid id);
    [DllImport("hid.dll")] static extern bool HidD_GetPreparsedData(SafeFileHandle device, out IntPtr p);
    [DllImport("hid.dll")] static extern bool HidD_FreePreparsedData(IntPtr p);
    [DllImport("hid.dll")] static extern int HidP_GetCaps(IntPtr p,out Cap cap);
    [DllImport("setupapi.dll",SetLastError=true)] static extern IntPtr SetupDiGetClassDevsW(ref Guid id,IntPtr enumerator,IntPtr hwnd,uint flags);
    [DllImport("setupapi.dll",SetLastError=true)] static extern bool SetupDiEnumDeviceInterfaces(IntPtr dev,IntPtr info,ref Guid id,uint n,ref Interface i);
    [DllImport("setupapi.dll",SetLastError=true)] static extern bool SetupDiGetDeviceInterfaceDetailW(IntPtr dev,ref Interface i,IntPtr buf,int len,out int required,IntPtr info);
    [DllImport("setupapi.dll")] static extern bool SetupDiDestroyDeviceInfoList(IntPtr dev);
    [DllImport("kernel32.dll",SetLastError=true,CharSet=CharSet.Unicode,ExactSpelling=true)]
    static extern SafeFileHandle CreateFileW(string path,uint access,uint share,IntPtr attr,uint creation,uint flags,IntPtr t);
    [DllImport("kernel32.dll",SetLastError=true)] static extern bool CancelIoEx(SafeFileHandle f, IntPtr request);
    private readonly SafeFileHandle handle;
    private readonly FileStream io;
    private readonly int input,output;
    private HidLink(SafeFileHandle h, Cap c) {
        handle=h; input=c.ReadBytes; output=c.WriteBytes;
        io=new FileStream(h,FileAccess.ReadWrite,1,true);
    }
    private static IEnumerable<string> Enumerate() {
        Guid id; HidD_GetHidGuid(out id);
        IntPtr dev=SetupDiGetClassDevsW(ref id,IntPtr.Zero,IntPtr.Zero,0x12);
        if(dev==new IntPtr(-1)) throw new Win32Exception();
        try {
            Interface i=new Interface(); i.Size=Marshal.SizeOf(typeof(Interface));
            string ids=String.Format("vid_{0:x4}&pid_{1:x4}",P.VENDOR_ID,P.PID);
            for(uint n=0;SetupDiEnumDeviceInterfaces(dev,IntPtr.Zero,ref id,n,ref i);n++) {
                int size; SetupDiGetDeviceInterfaceDetailW(dev,ref i,IntPtr.Zero,0,out size,IntPtr.Zero);
                if(size<8 || size>65536) continue;
                IntPtr buf=Marshal.AllocHGlobal(size);
                try {
                    Marshal.WriteInt32(buf,IntPtr.Size==8?8:6);
                    if(!SetupDiGetDeviceInterfaceDetailW(dev,ref i,buf,size,out size,IntPtr.Zero)) continue;
                    string path=Marshal.PtrToStringUni(IntPtr.Add(buf,4));
                    if(path.IndexOf(ids,StringComparison.OrdinalIgnoreCase)>=0) yield return path;
                } finally { Marshal.FreeHGlobal(buf); }
            }
        } finally { SetupDiDestroyDeviceInfoList(dev); }
    }
    public static HidLink Connect(bool verbose) {
        int err=0; bool any=false;
        foreach(string path in Enumerate()) {
            any=true;
            Cap cap;
            using(var meta=CreateFileW(path,0,3,IntPtr.Zero,3,0,IntPtr.Zero)) {
                if(meta.IsInvalid){err=Marshal.GetLastWin32Error();continue;}
                IntPtr pre;
                if(!HidD_GetPreparsedData(meta,out pre)) continue;
                try {if(HidP_GetCaps(pre,out cap)!=0x110000) continue;}
                finally {HidD_FreePreparsedData(pre);}
            }
            if(verbose) Console.WriteLine("BTD 700 HID {0:X4}/{1:X2}   in={2} out={3}",cap.Page,cap.Usage,cap.ReadBytes,cap.WriteBytes);
            if(cap.Page!=P.USAGE_PAGE || cap.Usage!=P.USAGE || cap.ReadBytes<8 || cap.WriteBytes<4) continue;
            var h=CreateFileW(path,0xc0000000u,3,IntPtr.Zero,3,0x40000000u,IntPtr.Zero);
            if(h.IsInvalid){err=Marshal.GetLastWin32Error(); h.Dispose();continue;}
            try {return new HidLink(h,cap);} catch {h.Dispose();throw;}
        }
        if(err!=0) throw new Win32Exception(err);
        throw new IOException(any ? "Нет доступа к интерфейсу BTD 700" : "Подключите BTD 700 к USB");
    }
    void Wait(IAsyncResult op,int timeout) {
        var e=op.AsyncWaitHandle;
        if(!e.WaitOne(Math.Max(0,timeout))) {
            CancelIoEx(handle,IntPtr.Zero);
            throw new TimeoutException("BTD 700 не ответил");
        }
    }
    internal byte[] Query(byte cmd,int minBytes) {
        // No raw command endpoint. Allow only the five status queries.
        if(cmd!=0x01 && cmd!=0x05 && cmd!=0x06 && cmd!=0x08 && cmd!=0x12)
            throw new ArgumentException("Not a status request");
        byte[] req=new byte[output]; req[0]=P.REPORT_ID; req[1]=P.MARKER_HOST_CMD; req[2]=cmd;
        var w=io.BeginWrite(req,0,req.Length,null,null);
        Wait(w,750); io.EndWrite(w);
        var timer=Stopwatch.StartNew();
        byte[] resp=new byte[input];
        while(timer.ElapsedMilliseconds<1000) {
            var r=io.BeginRead(resp,0,resp.Length,null,null);
            Wait(r,1000-(int)timer.ElapsedMilliseconds);
            int n=io.EndRead(r);
            if(n==0)throw new EndOfStreamException("BTD 700 отключён");
            if(n<4 || resp[0]!=P.REPORT_ID || resp[1]!=P.MARKER_DONGLE_RSP || resp[2]!=cmd)continue;
            if(resp[3]<minBytes || resp[3]>n-4)throw new InvalidDataException("Короткий ответ BTD 700 ("+cmd.ToString("X2")+", "+resp[3]+")");
            return resp;
        }
        throw new TimeoutException("BTD 700 не ответил");
    }
    public void Dispose(){io.Dispose();handle.Dispose();}
}
}