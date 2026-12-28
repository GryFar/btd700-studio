// Local dashboard for btd700ctl. LGPL-2.1. Optional local analysis of BTD 700 output only.
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Diagnostics;
using System.IO;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;
using System.Runtime.InteropServices;
namespace Btd700Ctl {
internal sealed partial class Dashboard : Form {
    static Color Hex(string hex){return ColorTranslator.FromHtml("#"+hex);}
    static readonly Color paper=Hex("10141C"),tile=Hex("1A212D"),ink=Hex("F1F5FB"),grey=Hex("9CADE0"),muted=Hex("A2B1C6"),mint=Hex("67E1BA"),rule=Hex("2C3645");
    Sample live;
    List<string> log=new List<string>();
    string previous="",gaiaStatus="Битрейт по USB недоступен";
    DateTime lastReport=DateTime.MinValue;
    long bps;
    int source, lossless=-1, rssi=-999, quality=-1;
    int validReadings=0;
    string StateLabel() {
        return lossless<0?"—":lossless==0?"Выкл.":"Вкл.";
    }
    Button poll, pin;
    float scale;
    volatile bool closing;
    Process worker;
    System.Windows.Forms.Timer tick;
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [STAThread] public static void Main(){
        SetProcessDPIAware();
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        using(Mutex m=new Mutex(false,@"Local\Btd700CtlMonitorStudio_747f3d6")) {
            try { if(!m.WaitOne(0)) return; } catch(AbandonedMutexException) {}
            try {Application.Run(new Dashboard());} finally {m.ReleaseMutex();}
        }
    }
    int D(int px){return (int)Math.Round(px*scale);}
    public Dashboard(){
        Text="BTD 700  •  Studio 1.1";
        StartPosition=FormStartPosition.CenterScreen;
        using(var g=CreateGraphics()) scale=Math.Min(g.DpiX/96f,Math.Min((Screen.PrimaryScreen.WorkingArea.Width-40f)/822f,(Screen.PrimaryScreen.WorkingArea.Height-54f)/638f));
        ClientSize=new Size(D(822),D(638)); AutoScaleMode=AutoScaleMode.None;
        FormBorderStyle=FormBorderStyle.FixedSingle; MaximizeBox=false;
        BackColor=paper; DoubleBuffered=true;
        Icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        pin=MakeButton(681,16,121,30,"Поверх окон",tile,ink);
        pin.Click+=delegate {TopMost=!TopMost;pin.Text=TopMost?"Закреплено":"Поверх окон";pin.ForeColor=TopMost?mint:ink;};
        poll=MakeButton(36,385,170,32,"Подключить TW 4",Hex("233B3D"),mint);
        poll.Click+=delegate {
            if(wantTw || worker!=null) {wantTw=false;StopReader();}
            else {wantTw=true;twNext=0;BeginReader();}
        };
        SetupSound();
        SetupStudio();
        SetupAnalysis();
        tick=new System.Windows.Forms.Timer();tick.Interval=125;
        tick.Tick+=delegate { ServiceStudio(); if(live!=null && (DateTime.Now-live.At).TotalSeconds>4) Display(new Sample{Error="Нет свежего ответа"}); Invalidate(); };
        tick.Start();
        Shown+=delegate { CenterToScreen(); var t=new Thread(Watch);t.IsBackground=true;t.Start(); };
        FormClosed+=delegate {closing=true;tick.Stop();StopReader();StopAnalysis();};
    }
    Button MakeButton(int x,int y,int w,int h,string text,Color bg,Color fg){
        var b=new Button{Text=text, BackColor=bg,ForeColor=fg,FlatStyle=FlatStyle.Flat,Cursor=Cursors.Hand,Font=new Font("Segoe UI",D(13),FontStyle.Bold,GraphicsUnit.Pixel)};
        b.SetBounds(D(x),D(y),D(w),D(h));b.FlatAppearance.BorderSize=0;Controls.Add(b);return b;
    }
    void Post(Action act){
        if(closing || IsDisposed)return;
        try {BeginInvoke(act);}catch(InvalidOperationException){}
    }
    void Watch(){
        while(!closing){
            try {
                using(var link=HidLink.Connect(false)) {
                    while(!closing){
                        Sample s=Sample.Read(link);
                        Post(delegate { Display(s); });
                        Thread.Sleep(1000);
                    }
                }
            } catch(Exception e){
                var s=new Sample{Error=(e is TimeoutException?"Передатчик не ответил":e is System.ComponentModel.Win32Exception?"Нет доступа к USB":"BTD 700 не подключён")};
                Post(delegate{Display(s);});
                Thread.Sleep(1800);
            }
        }
    }
    void Display(Sample s){
        bool changed=live==null || !s.Audio || live.codec!=s.codec;
        if(changed){bps=0;lastReport=DateTime.MinValue;if(worker!=null && !s.Audio) { StopReader(); if(wantTw)poll.Text="Жду звук   ·   Отмена"; }}
        live=s;
        if (s.Audio && s.Codec!="—") usbHistory.Note(s.codec==P.CODEC_APTX_LOSSLESS);
        string item=s.Audio ? s.Codec+"   /   "+Format(s)+"   /   "+s.Mode:s.Status;
        if(item!=previous){
            previous=item;
            log.Insert(0,s.At.ToString("HH:mm:ss")+"     "+item);
            if(log.Count>3)log.RemoveAt(3);
        }
        Invalidate();
    }
    static string Format(Sample s){return s.Hz>0&&s.Bits>0?s.Bits+" бит   ·   "+(s.Hz/1000d).ToString("0.#",System.Globalization.CultureInfo.GetCultureInfo("ru-RU"))+" кГц":"—";}
    void StopReader(){
        chargeAt=-90000;var p=worker;worker=null;lastReport=DateTime.MinValue;
        if(p!=null) {
            try{if(!p.HasExited)p.Kill();}catch(Exception){}finally {p.Dispose();}
        }
        bps=0;
        gaiaStatus="Опрос наушников остановлен";
        poll.Text="Подключить TW 4";Invalidate();
    }
    void BeginReader(){
        twNext=watch.ElapsedMilliseconds+15000;
        validReadings=0;lastReport=DateTime.MinValue;
        bps=0;
        if(live==null||!live.Audio) {gaiaStatus="Жду воспроизведения через BTD 700";twNext=0;poll.Text="Жду звук   ·   Отмена";Invalidate();return;}
        try {
            string py=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles),@"Python313\python.exe");
            if(!File.Exists(py)) {
                wantTw=false;gaiaStatus="Для проверки нужен Python 3.13";Invalidate();return;
            }
            var p=new Process();
            var file=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,@"windows\tw4_stream.py");
            if(!File.Exists(file)) throw new IOException();
            p.StartInfo=new ProcessStartInfo(py,"-I -B -u \""+file+"\""){UseShellExecute=false,RedirectStandardOutput=true,CreateNoWindow=true};
            p.OutputDataReceived+=delegate(object sender,DataReceivedEventArgs e) {
                string line=e.Data;
                Post(delegate {
                    if(worker!=p)return;
                    if(line==null){
                        worker=null; p.Dispose();bps=0;lastReport=DateTime.MinValue;
                        twNext=watch.ElapsedMilliseconds+15000;poll.Text=wantTw?"Жду TW 4   ·   Отмена":"Подключить TW 4";
                        if(gaiaStatus.StartsWith("Подключ")||gaiaStatus.StartsWith("Показания"))gaiaStatus="Связь с наушниками прервана";
                    } else Interpret(line);
                    Invalidate();
                });
            };
            worker=p;p.Start();p.BeginOutputReadLine();
            poll.Text="Остановить опрос";gaiaStatus="Подключение к MOMENTUM TW 4…";
        } catch(Exception) {worker=null;wantTw=false;gaiaStatus="Модуль опроса недоступен";}
        Invalidate();
    }
    void Interpret(string line){
        if(line.StartsWith("BAT ")){
            var values=new int[3];var parts=line.Split(' ');
            if(parts.Length==4 && EarStatus.ReadBatteries(parts,values))NewCharge(values);
            return;
        }
        bps=0;
        string[] a=line.Split(' ');
        long value; int codec;
        lastReport=DateTime.MinValue;
        if(a.Length==6 && a[0]=="LIVE" && Int32.TryParse(a[2],out codec)){
            int x;
            bps=Int64.TryParse(a[1],out value)&&value>0?value:0;
            source=codec;
            lossless=Int32.TryParse(a[3],out x)&&(x==0||x==1)?x:-1;
            rssi=Int32.TryParse(a[4],out x)?x:-999;
            quality=Int32.TryParse(a[5],out x)?x:-1;
            lastReport=DateTime.Now;validReadings++;
            if(Compatible() && (lossless==1 || lossless==0)) twHistory.Note(lossless==1);
            gaiaStatus=bps>0?"Показания наушников":"TW 4 вернули пустое поле";
            return;
        }
        if(a.Length==3 && a[0]=="BPS" && Int64.TryParse(a[1],out value) && value>0 && Int32.TryParse(a[2],out codec)){
            bps=value;source=codec; lastReport=DateTime.Now;gaiaStatus="Показания наушников";return;
        }
        switch(line){
            case "EMPTY":gaiaStatus="Наушники не вернули значение";break;
            case "UNSUPPORTED":wantTw=false;gaiaStatus="Наушники отклонили запрос";break;
            case "OFF":wantTw=false;gaiaStatus="Bluetooth Windows выключен";break;
            case "MODEL":case "NOT_PAIRED":wantTw=false;gaiaStatus="Проверьте сопряжение TW 4 с Windows";break;
            case "NO_CODEC":gaiaStatus="Кодек источника не подтверждён";break;
            default:gaiaStatus="Нет связи с TW 4 через Windows";break;
        }
    }
    bool Compatible(){
        if(live==null||!live.Audio)return false;
        return (source==1&&live.codec==P.CODEC_SBC)||(source==3&&live.codec==P.CODEC_APTX)||
          (source==5&&(live.codec==P.CODEC_APTX_ADAPTIVE||live.codec==P.CODEC_APTX_LOSSLESS));
    }
    void T(Graphics g,string t,float x,float y,float size,Color col,bool bold=false){
        using(var b=new SolidBrush(col))using(var f=new Font("Segoe UI",size,bold?FontStyle.Bold:FontStyle.Regular,GraphicsUnit.Pixel))
            g.DrawString(t??"",f,b,x,y,StringFormat.GenericTypographic);
    }
}
}
