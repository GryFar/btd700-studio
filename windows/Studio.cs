// BTD 700 Studio. Read-only dashboard with two local measurement slots.
// No PCM is passed to the dashboard. Manual start, no recording. LGPL-2.1.
using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Collections.Generic;
using System.Globalization;
using System.Diagnostics;
using System.IO;
using System.Threading;
using System.Windows.Forms;
namespace Btd700Ctl {
internal sealed class Comparison {
    internal readonly double[] Peaks={Double.NaN,Double.NaN};
    internal readonly double[] Rms={Double.NaN,Double.NaN};
    internal int Slot=-1,Count;
    double maximum,power;
    internal void Start(int slot){
        if(slot!=0 && slot!=1)throw new ArgumentOutOfRangeException("slot");
        Slot=slot;Count=0;maximum=Double.NegativeInfinity;power=0;
    }
    internal void Cancel(){Slot=-1;Count=0;}
    internal void Add(double peakDb,double rmsDb){
        if(Slot<0)return;
        maximum=Math.Max(maximum,peakDb);
        power+=Math.Pow(10,rmsDb/10);
        if(++Count==10){
            Peaks[Slot]=maximum;Rms[Slot]=10*Math.Log10(power/Count);Slot=-1;
        }
    }
}
internal sealed partial class Dashboard {
    readonly Stopwatch watch=Stopwatch.StartNew();
    readonly Color wash=Hex("202B39"),dim=Hex("8599B4"),red=Hex("FF9784"),sea=Hex("203E3D");
    readonly float[] fft=new float[16];
    Button mini,first,second;
    readonly Comparison ab=new Comparison();
    bool interrupted,skipBlock;
    bool compact,wantTw,wantMeter;
    long twNext,meterNext,levelAt=-5000,routeAt=-5000;
    double left=-100,right=-100;
    string route="";
    int mixHz;
    readonly Queue<Frame> series=new Queue<Frame>();
    sealed class Frame { public long when; public int kbps; public double db; }
    long Now {get {return watch.ElapsedMilliseconds;}}
    bool Good {get {return analyzer!=null&&rate>0&&freshness.IsRunning&&freshness.ElapsedMilliseconds<2350;}}
    float Limit(float x,float lo,float hi){return Math.Max(lo,Math.Min(x,hi));}
    void ResetLevels(){CancelComparison();left=right=-100;levelAt=routeAt=-5000;mixHz=0;route="";for(int i=0;i<16;i++)fft[i]=-100;}
    void ReadLevels(string s){
        string[] a=s.Split(' ');if(a.Length!=19)return;
        var w=new float[18];
        for(int i=0;i<18;i++)if(!float.TryParse(a[i+1],NumberStyles.Float,CultureInfo.InvariantCulture,out w[i])||!(w[i]>=-120&&w[i]<100))return;
        left=w[0];right=w[1];levelAt=Now;
        for(int i=0;i<16;i++)fft[i]=w[i+2];
    }
    void ReadRoute(string line){
        var a=line.Split(' ');int hz;
        if(a.Length!=3||!int.TryParse(a[1],out hz)||hz<8000||hz>192000)return;
        if(mixHz!=0 && (hz!=mixHz || route!=a[2]))CancelComparison();
        routeAt=Now;route=a[2];mixHz=hz;
    }
    void Remember(int n,double db){
        series.Enqueue(new Frame{when=Now,kbps=n,db=db});
        Prune();
    }
    void Prune(){while(series.Count>0 && Now-series.Peek().when>=60000)series.Dequeue();}
    void ServiceStudio(){
        Prune();
        if(!Good)CancelComparison();
        if(ab.Slot<0 && first.Enabled!=Good)SyncButtons();
        if(wantTw && worker==null && live!=null && live.Audio && Now>=twNext)BeginReader();
        if(wantMeter && analyzer==null && Now>=meterNext)StartAnalysis();
    }
    void ToggleSize(){
        compact=!compact;
        sound.Visible=poll.Visible=first.Visible=second.Visible=analysis.Visible=!compact;
        ClientSize=compact?new Size(D(430),D(181)):new Size(D(822),D(638));
        mini.Text=compact?"Развернуть":"Мини";
        mini.Left=D(compact?202:596);mini.Width=D(compact?86:76);
        pin.Left=D(compact?295:681);
        var r=Screen.FromControl(this).WorkingArea;
        Left=Math.Max(r.Left,Math.Min(Left,r.Right-Width));
        Top=Math.Max(r.Top,Math.Min(Top,r.Bottom-Height));
        Invalidate();
    }
    void SetupStudio(){
        ResetLevels();
        mini=MakeButton(596,16,76,30,"Мини",tile,ink);
        mini.Click+=delegate {ToggleSize();};
        first=MakeButton(382,139,198,31,"Замер A   ·   10 с",wash,mint);
        second=MakeButton(588,139,198,31,"Замер B   ·   10 с",wash,blue);
        first.Click+=delegate{BeginComparison(0);};
        second.Click+=delegate{BeginComparison(1);};
        SyncButtons();
    }
    void SyncButtons(){
        for(int i=0;i<2;i++){
            Button b=i==0?first:second;
            bool running=ab.Slot==i;
            b.Enabled=running || (ab.Slot<0 && Good);
            b.Text=running?"Отменить   ·   "+ab.Count+" / 10":"Замер "+(i==0?"A":"B")+"   ·   10 с";
            b.BackColor=running?sea:wash;
        }
    }
    void BeginComparison(int slot){
        if(ab.Slot>=0)CancelComparison();
        else if(Good){
            ab.Start(slot);
            // Omit a partial second which might contain sound from before the click.
            skipBlock=true;interrupted=false;
        }
        SyncButtons();Invalidate();
    }
    void CancelComparison(){
        if(ab.Slot>=0){ab.Cancel();interrupted=true;SyncButtons();}
    }
    string SummaryOf(int i){
        return Double.IsNaN(ab.Rms[i])?"—":ab.Peaks[i].ToString("0.0",ru)+" / "+ab.Rms[i].ToString("0.0",ru);
    }
    string ComparisonLine(){
        if(ab.Slot>=0)return "Замер "+(ab.Slot==0?"A":"B")+"   ·   "+(skipBlock?"Начало со следующей секунды":"Пик и RMS за 10 секунд");
        if(!Double.IsNaN(ab.Rms[0])||!Double.IsNaN(ab.Rms[1]))
            return "Пик / RMS, dBFS      A   "+SummaryOf(0)+"      B   "+SummaryOf(1);
        if(interrupted)return "Замер прерван. Повторите на непрерывном фрагменте.";
        return Good?"Для сравнения повторите один фрагмент с разным EQ.":"Включите анализ и музыку для сравнения A / B.";
    }
    void Panel(Graphics g,int x,int y,int w,int h,Color c){
        using(var br=new SolidBrush(c))using(var p=new GraphicsPath()){
            const int d=18;
            p.AddArc(x,y,d,d,180,90);p.AddArc(x+w-d,y,d,d,270,90);
            p.AddArc(x+w-d,y+h-d,d,d,0,90);p.AddArc(x,y+h-d,d,d,90,90);p.CloseFigure();
            g.FillPath(br,p);
        }
    }
    void Rect(Graphics g,float x,float y,float w,float h,Color c){
        if(w<=0||h<=0)return;
        using(var b=new SolidBrush(c))g.FillRectangle(b,x,y,w,h);
    }
    void TinyMark(Graphics g){
        int[] hs={10,19,28,14};
        for(int i=0;i<4;i++)Rect(g,20+6*i,31-hs[i]/2,3.6f,hs[i],mint);
    }
    void TextFit(Graphics g,string t,float x,float y,float size,float width,Color color,bool bold=false){
        using(var f=new Font("Segoe UI",size,bold?FontStyle.Bold:FontStyle.Regular,GraphicsUnit.Pixel)){
            float n=g.MeasureString(t,f,1000,StringFormat.GenericTypographic).Width;
            T(g,t,x,y,n>width?size*width/n:size,color,bold);
        }
    }
    void Channel(Graphics g,string title,int x,int y,int width,double value){
        bool active=Now-levelAt<420;
        T(g,title,x,y-5,12,muted,true);
        for(int i=0;i<40;i++){
            bool lit=active && value>(i-40)*1.5;
            Rect(g,x+19+i*(width/40f),y,width/40f-1.3f,8,lit?(i>=39?red:i>=36?amber:mint):rule);
        }
        T(g,active&&value>-97?value.ToString("0.0",ru):"—",x+width+26,y-5,12,ink,true);
    }
    void Spectrum(Graphics g){
        bool valid=Now-levelAt<420;
        for(int i=0;i<16;i++){
            float v=valid?Limit((fft[i]+72)/72f,0,1):0;
            int x=382+i*25;
            Rect(g,x,283,20,60,wash);Rect(g,x,343-v*60,20,v*60,blue);
            if(v>0)Rect(g,x,341-v*60,20,2,mint);
        }
        T(g,"25 Гц",382,348,11,muted);T(g,"200",494,348,11,muted);T(g,"1 кГц",591,348,11,muted);T(g,"18 кГц",745,348,11,muted);
    }
    void Trend(Graphics g){
        long now=Now;int lo=Int32.MaxValue,hi=0;double max=-200;
        PointF last=new PointF();long prev=-100000;
        for(int i=0;i<=2;i++)Rect(g,382,449+27*i,404,1,rule);
        using(var p=new Pen(blue,2f))using(var br=new SolidBrush(blue)){
            foreach(var f in series){
                if(now-f.when>=60000)continue;
                lo=Math.Min(lo,f.kbps);hi=Math.Max(hi,f.kbps);max=Math.Max(max,f.db);
                float x=785-(now-f.when)*403f/60000;
                float y=503-54*Limit(f.kbps/1500f,0,1);
                var point=new PointF(x,y);
                if(f.when-prev<1750)g.DrawLine(p,last,point);else g.FillEllipse(br,x-1.5f,y-1.5f,3,3);
                last=point;prev=f.when;
            }
        }
        T(g,"−60 с",382,510,11,muted);
        T(g,hi>0?"FLAC   "+lo+" – "+hi+" кбит/с":"Ожидание данных",442,509,12,muted);
        T(g,hi>0?"Макс. пик   "+max.ToString("0.0",ru)+" dBFS":"",644,509,12,max>=-0.1?red:muted);
    }
    protected override void OnPaint(PaintEventArgs e){
        base.OnPaint(e);
        if(scale<=0 || mini==null)return;
        var g=e.Graphics;g.ScaleTransform(scale,scale);g.SmoothingMode=SmoothingMode.AntiAlias;
        g.TextRenderingHint=System.Drawing.Text.TextRenderingHint.ClearTypeGridFit;
        var s=live??new Sample{Error="Подключение к USB"};
        bool recent=worker!=null&&(DateTime.Now-lastReport).TotalSeconds<2.8;
        bool ok=recent&&Compatible();bool exact=ok&&bps>0;
        string bt=exact?(bps/1000d).ToString("0.###",ru)+" кбит/с":"—";
        string btReason=recent&&!ok?"Кодеки источников не совпали":worker!=null&&validReadings>0&&!recent?"Нет свежего ответа TW 4":gaiaStatus;
        string flac=Good?rate+" кбит/с":"—";
        bool fresh=analyzer!=null&&Now-routeAt<3700;
        int hz=fresh?mixHz:Good?khz:0;
        bool matched=hz>0&&s.Hz>0&&hz==s.Hz;
        string hzText=hz>0?(hz/1000.0).ToString("0.###",ru)+" кГц":"—";
        string routeText=!fresh?"Выход BTD 700":route=="SPOTIFY"?"Spotify  →  BTD 700":route=="SONAR"?"Spotify  →  Sonar Media":route=="OTHER"?"Spotify неактивен на этих выходах":"Маршрут Spotify неизвестен";
        TinyMark(g);
        if(compact){
            T(g,"BTD 700",53,17,19,ink,true);
            TextFit(g,s.Audio?s.Codec:s.Status,20,58,19,200,s.Audio?mint:muted,true);
            T(g,Format(s),233,62,14,ink,true);
            T(g,"Bluetooth   "+bt,20,89,13,muted);
            T(g,"FLAC на ПК   "+flac,233,89,13,blue);
            Channel(g,"L",20,121,330,left);Channel(g,"R",20,139,330,right);
            T(g,routeText,20,155,12,muted);T(g,"Lossless   "+usbHistory,272,155,12,mint,true);
            return;
        }
        T(g,"BTD 700",54,15,22,ink,true);T(g,"STUDIO",157,23,12,blue,true);
        using(var b=new SolidBrush(s.Audio?mint:muted))g.FillEllipse(b,249,27,8,8);
        TextFit(g,s.Status,267,20,14,197,s.Audio?mint:muted,true);
        T(g,s.At.ToString("HH:mm:ss"),506,22,13,muted);
        Panel(g,20,61,330,162,tile);Panel(g,20,235,330,197,tile);Panel(g,20,444,330,147,tile);
        Panel(g,366,61,436,122,tile);Panel(g,366,195,436,182,tile);Panel(g,366,389,436,202,tile);
        T(g,"Кодек Bluetooth",36,74,13,muted,true);
        TextFit(g,s.Codec,36,92,25,178,ink,true);T(g,s.Mode,233,100,14,mint,true);
        T(g,Format(s),36,128,14,ink,true);T(g,s.Transport,233,128,14,ink);
        Rect(g,36,156,298,1,rule);
        T(g,"Битрейт Bluetooth",36,165,13,muted);
        TextFit(g,bt,200,162,16,131,exact?mint:ink,true);
        TextFit(g,btReason,36,190,13,295,muted);
        T(g,"MOMENTUM TW 4",36,248,14,ink,true);
        if(recent && Now-chargeAt<70000 && !String.IsNullOrEmpty(chargeText))TextFit(g,chargeText,180,249,12,154,mint,true);
        else T(g,recent?lastReport.ToString("HH:mm:ss"):"Нет опроса",253,250,12,recent?mint:muted);
        T(g,"Lossless",36,278,12,muted);T(g,"RSSI",139,278,12,muted);T(g,"Связь",235,278,12,muted);
        T(g,ok?StateLabel():"—",36,294,17,ok&&lossless==1?mint:ink,true);
        T(g,recent&&rssi!=-999?rssi.ToString():"—",139,294,17,ink,true);
        T(g,recent&&quality>=0?(quality*100d/65535).ToString("0.00",ru)+" %":"—",235,294,17,ink,true);
        Rect(g,36,322,298,1,rule);
        T(g,"Опросы с Lossless за 60 секунд",36,329,12,muted);
        T(g,"BTD   "+usbHistory,36,347,15,mint,true);T(g,"TW 4   "+twHistory,184,347,15,ink,true);
        T(g,"История подключения",36,458,14,ink,true);
        for(int i=0;i<log.Count;i++)TextFit(g,log[i],36,488+29*i,13,300,i==0?ink:muted);
        T(g,"Выход Windows",382,73,12,muted,true);
        T(g,hzText,690,72,13,hz==0?muted:matched?mint:amber,true);
        TextFit(g,routeText,382,89,17,388,ink,true);
        TextFit(g,ComparisonLine(),382,114,12.5f,402,ab.Slot>=0?mint:muted);
        T(g,"Стерео   /   Пики за 100 мс",382,207,13,ink,true);
        T(g,"dBFS",741,207,12,muted);
        Channel(g,"L",382,235,337,left);Channel(g,"R",382,255,337,right);Spectrum(g);
        T(g,"FLAC на ПК   /   16 бит, 44,1 кГц",382,398,12,blue,true);
        T(g,"Пик за 1 с",657,398,12,muted,true);
        T(g,flac,382,414,20,blue,true);
        T(g,Good?peak.ToString("0.0",ru)+" dBFS":"—",657,414,19,Good&&peak>=-0.1?red:ink,true);
        Trend(g);
        string status=Good?(peak>=-0.1?"Пик у предела 0 dBFS. Проверьте усиление.":s.Hz>0&&!matched?"Частоты Windows и Bluetooth различаются.":"FLAC показывает сжимаемость микса. Скорость aptX зависит от кодека и канала."):rate>0?"Ожидание свежих данных…":note;
        TextFit(g,status,20,605,12.7f,636,Good&&peak>=-0.1?amber:muted);
        T(g,"USB   /   "+(s.Error==null?"Подключён":"Нет связи"),674,605,12,s.Error==null?mint:muted,true);
    }
}
}