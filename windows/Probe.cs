using System;
using System.Threading;
using System.Text;
namespace Btd700Ctl {
class Probe {
    public static int Main(string[] args) {
        Console.OutputEncoding=new UTF8Encoding(false);
        try {
            bool diag=Array.IndexOf(args,"--diagnose")>=0, watch=Array.IndexOf(args,"--watch")>=0;
            using(var link=HidLink.Connect(diag)) {
                if(diag) {
                    foreach(byte cmd in new byte[]{0x12,0x06,0x01,0x05,0x08}) {
                        byte[] r=link.Query(cmd,0);
                        Console.WriteLine("GET {0:X2}: {1}",cmd, BitConverter.ToString(r,0,Math.Min((int)r[3]+4,r.Length)));
                    }
                }
                do {
                    var s=Sample.Read(link);
                    Console.WriteLine("{0:HH:mm:ss}  {1} | {2} | {3} | {4} | {5} | BT kbps: n/a",s.At,s.Status,s.Transport,s.Mode,s.Codec,s.Audio?s.Bits+" bit / "+s.Hz+" Hz":"—");
                    if(watch)Thread.Sleep(1000);
                } while(watch);
            }
            return 0;
        }catch(Exception e){Console.Error.WriteLine(e.ToString());return 1;}
    }
}
}