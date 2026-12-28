// Optional shared-mode render analysis. No audio crosses the process boundary.
// LGPL-2.1. The FLAC payload count is deliberately separate from the GAIA bitrate.
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Windows.Forms;

namespace Btd700Ctl {
internal sealed class FlagWindow {
    readonly Queue<KeyValuePair<long,bool>> flags = new Queue<KeyValuePair<long,bool>>();
    readonly Stopwatch clock=Stopwatch.StartNew();
    int positives=0;
    internal void Note(bool flag) { Add(clock.ElapsedMilliseconds,flag); }
    internal void Add(long now,bool flag) {
        Prune(now);
        flags.Enqueue(new KeyValuePair<long,bool>(now,flag));
        if(flag) positives++;
    }
    void Prune(long now) {
        while(flags.Count>0 && now-flags.Peek().Key>=60000)
            if(flags.Dequeue().Value) positives--;
    }
    internal string Read(long now) {
        Prune(now);
        return flags.Count==0 ? "—" : positives+" / "+flags.Count;
    }
    public override string ToString() {return Read(clock.ElapsedMilliseconds);}
}
internal sealed partial class Dashboard {
    readonly FlagWindow usbHistory=new FlagWindow(),twHistory=new FlagWindow();
    readonly Stopwatch freshness=new Stopwatch();
    static readonly CultureInfo ru=CultureInfo.GetCultureInfo("ru-RU");
    readonly Color blue=Hex("93C5FF"), amber=Hex("FFCF80");
    Button analysis;
    Process analyzer;
    string note="Только звук выхода BTD 700. Аудио не сохраняется.";
    int rate,khz;
    double peak;
    bool analysisError;
    void SetupAnalysis() {
        analysis=MakeButton(382,541,404,34,"Включить анализ выхода",Hex("293950"),blue);
        analysis.Click+=delegate {if(wantMeter||analyzer!=null){wantMeter=false;StopAnalysis();}else {wantMeter=true;StartAnalysis();}};
    }
    void StopAnalysis(){
        Process p=analyzer;analyzer=null;
        if(p!=null){
            try {if(!p.HasExited)p.Kill();} catch(Exception){} finally{p.Dispose();}
        }
        rate=0;freshness.Reset();
        note="Только звук выхода BTD 700. Аудио не сохраняется.";
        analysis.Text="Включить анализ выхода";ResetLevels();
        Invalidate();
    }
    void StartAnalysis(){
        if(analyzer!=null||closing)return;
        analysisError=false;rate=0;freshness.Reset();ResetLevels();
        string py=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles),@"Python313\python.exe");
        string file=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,@"windows\flac_meter.py");
        if(!File.Exists(py)||!File.Exists(file)){
            wantMeter=false;note="Проверьте Python 3.13 и flac_meter.py";Invalidate();return;
        }
        var p=new Process();
        try{
            int pid;
            using(var self=Process.GetCurrentProcess())pid=self.Id;
            p.StartInfo=new ProcessStartInfo(py,"-E -P -B -u \""+file+"\" --rms --parent "+pid){
                UseShellExecute=false,RedirectStandardOutput=true,CreateNoWindow=true,
                WorkingDirectory=Path.GetDirectoryName(file)};
            p.OutputDataReceived+=delegate(object sender,DataReceivedEventArgs e){
                string line=e.Data;
                Post(delegate {
                    if(analyzer!=p || closing)return;
                    if(line==null) {
                        analyzer=null;p.Dispose();rate=0;freshness.Reset();
                        if(!analysisError)note="Анализ завершён. Проверьте доступ к выходу.";
                        meterNext=watch.ElapsedMilliseconds+6000;ResetLevels();analysis.Text=wantMeter?"Переподключение   ·   Отменить":"Повторить анализ";
                    } else ReadAnalysis(line);
                    Invalidate();
                });
            };
            analyzer=p;p.Start();p.BeginOutputReadLine();
            analysis.Text="Остановить анализ звука";
            note="Подключение к выходу BTD 700…";
        }catch(Exception){
            wantMeter=false;StopAnalysis();note="Не удалось запустить анализ. Проверьте Python.";
        }
        Invalidate();
    }
    void ReadAnalysis(string line) {
        if(line.StartsWith("LV ")) {ReadLevels(line);return;}
        if(line.StartsWith("ROUTE ")) {ReadRoute(line);return;}
        rate=0;freshness.Reset();
        int n,hz;double db;
        var a=line.Split(' ');
        double rms=0;
        bool gotRms=a.Length==6 && a[4]=="RMS" && double.TryParse(a[5],NumberStyles.Float,CultureInfo.InvariantCulture,out rms) && rms>=-160 && rms<100;
        if((gotRms || a.Length==4 || (a.Length==5 && a[4]=="SPOTIFY")) && a[0]=="PCM" &&
            int.TryParse(a[1],out hz) && hz>=8000 && hz<=192000 &&
            int.TryParse(a[2],out n) && n>0 && n<=2000 &&
            double.TryParse(a[3],NumberStyles.Float,CultureInfo.InvariantCulture,out db) && db>=-100 && db<100) {
            rate=n;khz=hz;peak=db;freshness.Restart();Remember(n,db);
            if(ab.Slot>=0){
                if(!gotRms)CancelComparison();
                else if(skipBlock)skipBlock=false;
                else ab.Add(db,rms);
                SyncButtons();
            }
            note="";return;
        }
        CancelComparison();
        analysisError=line!="IDLE";if(analysisError&&line!="ERROR NO_BTD700"&&line!="ERROR WASAPI")wantMeter=false;
        switch(line) {
            case "IDLE": note="Ожидание звука на BTD 700";break;
            case "ERROR NO_BTD700": note="Подключите BTD 700. Жду подключения…";break;
            case "ERROR MULTIPLE_BTD700": note="Подключено несколько BTD 700.";break;
            case "ERROR DEPENDENCY": note="Для анализа нужны пакеты av и numpy.";break;
            case "ERROR FORMAT": note="Выберите стереоформат для BTD 700.";break;
            case "ERROR WASAPI": note="Проверяю доступ к аудиовыходу…";break;
            default: note="Нет данных для сравнения с FLAC.";break;
        }
    }
}
}
