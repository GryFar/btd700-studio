// Unit checks of rolling windows and A/B readings, independent of headphones and audio.
using System;
namespace Btd700Ctl {
internal static class TestWindow {
    static void Check(string got,string expected) { if(got!=expected) throw new Exception(got+" vs "+expected); }
    static int comparisonChecks;
    static void Expect(bool ok,string label) {
        if(!ok) throw new Exception("Comparison: "+label);
        comparisonChecks++;
    }
    static void Near(double got,double expected,string label) {
        Expect(Math.Abs(got-expected)<0.000001,label+" got "+got+", expected "+expected);
    }
    static void CheckComparison() {
        var m=new Comparison();
        Expect(m.Slot==-1 && m.Count==0,"initial state");
        m.Add(-1,-6);
        Expect(m.Slot==-1 && m.Count==0,"ignore idle input");
        for(int slot=0;slot<2;slot++)
            Expect(double.IsNaN(m.Peaks[slot]) && double.IsNaN(m.Rms[slot]),"empty slot "+slot);

        // Five seconds at each of two powers. Averaging dB instead would give -20.
        double powerDb=10*Math.Log10(0.0505);
        m.Start(0);
        Expect(m.Slot==0 && m.Count==0,"start A");
        for(int i=0;i<9;i++)m.Add(i==3?-1.75:-8,i<5?-10:-30);
        Expect(m.Slot==0 && m.Count==9,"A still sampling");
        Expect(double.IsNaN(m.Peaks[0]) && double.IsNaN(m.Rms[0]),"no partial results");
        m.Add(-8,-30);
        Expect(m.Slot==-1 && m.Count==10,"automatic stop");
        Near(m.Peaks[0],-1.75,"A maximum");
        Near(m.Rms[0],powerDb,"A mean power");
        m.Add(0,0);
        Expect(m.Slot==-1 && m.Count==10,"ignore extra second");
        Near(m.Peaks[0],-1.75,"ignore extra peak");
        Near(m.Rms[0],powerDb,"ignore extra power");

        m.Start(1);
        Expect(m.Slot==1 && m.Count==0,"start B");
        for(int i=0;i<10;i++)m.Add(i==9?-4:-9,-14);
        Near(m.Peaks[1],-4,"B includes final peak");
        Near(m.Rms[1],-14,"B constant power");
        Near(m.Peaks[0],-1.75,"B preserves A peak");
        Near(m.Rms[0],powerDb,"B preserves A power");

        m.Start(0);
        m.Add(0,0);
        Near(m.Peaks[0],-1.75,"pending A preserves prior peak");
        Near(m.Rms[0],powerDb,"pending A preserves prior power");
        m.Cancel();
        Expect(m.Slot==-1 && m.Count==0,"cancel");
        for(int i=0;i<10;i++)m.Add(0,0);
        Near(m.Peaks[0],-1.75,"cancel preserves A peak");
        Near(m.Rms[0],powerDb,"cancel preserves A power");
        m.Start(0);
        for(int i=0;i<10;i++)m.Add(-12,-18);
        Near(m.Peaks[0],-12,"replace A peak");
        Near(m.Rms[0],-18,"replace A power");
        Near(m.Peaks[1],-4,"A preserves B peak");
        Near(m.Rms[1],-14,"A preserves B power");
        Console.WriteLine(comparisonChecks+" A/B checks passed");
    }
    public static void Main() {
        var usb=new FlagWindow(); var tw=new FlagWindow();
        Check(usb.Read(0),"—");
        usb.Add(0,true); usb.Add(1000,true); usb.Add(2000,false);
        tw.Add(500,false); tw.Add(880,true);
        Check(usb.Read(59999),"2 / 3");
        Check(tw.Read(59999),"1 / 2");
        Check(usb.Read(60000),"1 / 2");
        Check(tw.Read(60500),"1 / 1");
        Check(tw.Read(60880),"—");
        Check(usb.Read(61000),"0 / 1");
        Check(usb.Read(62000),"—");
        for(int i=0;i<120;i++)usb.Add(100000+i*1000,i%2==0);
        Check(usb.Read(219999),"30 / 60");
        Console.WriteLine("9 rolling-window checks passed");
        CheckComparison();
        var t=EarStatus.Parse("OK 30 40 100 1 0 1 0 3 30 -10 -20 0 10");
        Expect(t!=null && t.battery[0]==30 && t.battery[2]==100,"battery order");
        Expect(t.mode==3 && !t.CanEq,"keep personalized mode intact");
        Expect(t.anc==1 && t.wind==0 && t.bass==1 && t.transparency==0,"switch order");
        Expect(t.eq[2]==-20 && t.eq[4]==10,"signed gain order");
        Expect(EarStatus.Parse("OK 1 2 3 0 0 0 0 1 -60 0 0 0 60").CanEq,"user EQ");
        Expect(!EarStatus.Parse("OK -1 -1 -1 0 1 1 1 1 0 0 999 0 0").CanEq,"invalid band");
        Expect(EarStatus.Parse("OK 101 0 0 0 1 1 1 1 0 0 1 0 0")==null,"invalid battery");
        Expect(EarStatus.Parse("OK 30 40 100 1 0 1 0 3 61 0 0 0 0")==null,"invalid gain");
        Expect(EarStatus.Parse("OK 30 40 100 1 0 1 0 3 -61 0 0 0 0")==null,"invalid cut");
        Expect(EarStatus.Parse("OK 30 40 100 1 0 1 0 3 0 0 0 0")==null,"short line");
        Expect(EarStatus.Parse("ERROR NO_LINK")==null,"disconnected");
        Expect(EarStatus.Parse("OK 30 40 100 2 0 1 0 3 0 0 0 0 0")==null,"invalid ANC");
        Console.WriteLine("12 TW4 panel checks passed");
    }
}
}
