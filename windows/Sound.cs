// BTD 700 Studio 1.1.0 • on-demand controls for paired MOMENTUM TW 4 earbuds.
// LGPL-2.1. No writes at startup. Settings are re-read on the Bluetooth link.
using System;
using System.Globalization;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Text;
using System.Threading;
using System.Windows.Forms;

namespace Btd700Ctl {
internal sealed class EarStatus {
    internal int[] battery=new int[3], eq=new int[5];
    internal int anc,wind,bass,transparency,mode;
    internal static string Charge(int n){return n<0?"—":n+"%";}
    internal static bool ReadBatteries(string[] a, int[] b){
        if(a.Length<4)return false;
        for(int i=0;i<3;i++)if(!Int32.TryParse(a[i+1],out b[i])||b[i]<-1||b[i]>100)return false;
        return true;
    }
    internal static EarStatus Parse(string row){
        string[] parts=(row??"").Trim().Split(' ');
        EarStatus state=new EarStatus();
        if(parts.Length!=14||parts[0]!="OK"||!ReadBatteries(parts,state.battery))return null;
        int[] v=new int[10];
        for(int i=0;i<10;i++){
            if(!Int32.TryParse(parts[4+i],out v[i]))return null;
            if(i<4 && (v[i]<-1||v[i]>1))return null;
            if(i==4 && v[i]!=-1 && (v[i]<1||v[i]>4))return null;
            if(i>4 && v[i]!=999 && (v[i]<-60||v[i]>60))return null;
        }
        state.anc=v[0];state.wind=v[1];state.bass=v[2];state.transparency=v[3];state.mode=v[4];
        Array.Copy(v,5,state.eq,0,5);
        return state;
    }
    internal bool CanEq {get{return mode==1 && Array.IndexOf(eq,999)<0;}}
    internal string Profile {
        get {switch(mode){
            case 1:return "Эквалайзер";
            case 2:return "Подкасты";
            case 3:return "Sound Personalization";
            case 4:return "Параметрический EQ";
            default:return "Не определён";
        }}
    }
    internal static string Error(string line) {
        switch(line){
            case "ERROR MODE":return "Выберите обычный эквалайзер в Smart Control и обновите данные.";
            case "ERROR TRANSPARENCY":return "Отключите прозрачность в Smart Control и нажмите «Обновить».";
            case "ERROR NOT_PAIRED":return "Для управления нужна одна пара TW 4, сопряжённая с Windows.";
            case "ERROR PYTHON":return "Проверьте Python 3.13 в Program Files и файл tw4_control.py.";
            case "ERROR ROLLBACK_FAILED":return "Изменения могли сохраниться частично. Проверьте EQ в Smart Control.";
            case "ERROR RESTORED":return "Запись прервана. Исходные значения EQ восстановлены.";
            case "ERROR MODEL":return "Не удалось подтвердить модель MOMENTUM TW 4.";
            case "ERROR UNSUPPORTED":return "Наушники не поддерживают эту команду.";
            case "ERROR VERIFY":return "Наушники не подтвердили изменение. Обновите данные.";
            case "ERROR REJECTED":return "Наушники отклонили изменение. Обновите данные.";
            case "ERROR NO_LINK":return "Нет связи с TW 4. Проверьте Bluetooth и свободное подключение.";
            default:return "Нет подтверждения от TW 4. Нажмите «Обновить» для проверки.";
        }
    }
}
internal sealed partial class Dashboard {
    Button sound;
    string chargeText;
    long chargeAt=-90000;
    void NewCharge(int[] m){
        chargeText="Л "+EarStatus.Charge(m[0])+"   П "+EarStatus.Charge(m[1])+"   К "+EarStatus.Charge(m[2]);
        chargeAt=Now;Invalidate();
    }
    void SetupSound(){
        sound=MakeButton(214,385,120,32,"Звук TW 4",Hex("2A3B53"),blue);
        sound.Click+=delegate{
            using(var panel=new SoundPanel(this)){panel.ShowDialog(this);}
        };
    }
    sealed class SoundPanel : Form {
        readonly Dashboard root;
        Button refresh,anc,wind,bass,flat,apply,undo;
        Label result,hint,profile;
        readonly NumericUpDown[] knobs=new NumericUpDown[5];
        readonly Label[] batteries=new Label[3];
        EarStatus state;
        bool busy,writing,loading,dirty;
        int S(int n){return root.D(n);}
        Font Face(int n,bool bold){return new Font("Segoe UI",S(n),bold?FontStyle.Bold:FontStyle.Regular,GraphicsUnit.Pixel);}
        Label Caption(string t,int x,int y,int w,int h,int size,Color color,bool bold){
            var l=new Label{Text=t,Font=Face(size,bold),ForeColor=color,BackColor=Color.Transparent,TextAlign=ContentAlignment.MiddleLeft,UseMnemonic=false};
            l.SetBounds(S(x),S(y),S(w),S(h));Controls.Add(l);return l;
        }
        sealed class SoundButton : Button {
            protected override void OnPaint(PaintEventArgs e){
                if(Enabled || SystemInformation.HighContrast){base.OnPaint(e);return;}
                e.Graphics.Clear(Hex("222D3D"));
                TextRenderer.DrawText(e.Graphics,Text,Font,ClientRectangle,Hex("A9B8CB"),
                    TextFormatFlags.HorizontalCenter|TextFormatFlags.VerticalCenter|TextFormatFlags.NoPrefix);
            }
        }
        Button ActionKey(string label,int x,int y,int w,EventHandler click){
            var b=new SoundButton{Text=label,FlatStyle=FlatStyle.Flat,Cursor=Cursors.Hand,BackColor=washColor,ForeColor=ink,Font=Face(13,true)};
            b.SetBounds(S(x),S(y),S(w),S(34));b.FlatAppearance.BorderSize=0;b.Click+=click;Controls.Add(b);return b;
        }
        readonly Color washColor=Hex("283648"),onColor=Hex("21453F");
        public SoundPanel(Dashboard parent){
            root=parent;Text="BTD 700 Studio   •   Звук TW 4";
            Icon=parent.Icon;BackColor=paper;DoubleBuffered=true;AutoScaleMode=AutoScaleMode.None;
            ClientSize=new Size(S(574),S(588));StartPosition=FormStartPosition.CenterParent;
            MinimizeBox=MaximizeBox=false;FormBorderStyle=FormBorderStyle.FixedDialog;ShowInTaskbar=false;
            Caption("MOMENTUM TW 4",21,13,330,32,21,ink,true);
            refresh=ActionKey("Обновить",440,15,114,delegate{Send("status");});
            string[] ids={"Левый","Правый","Кейс  ·  последнее"};
            for(int i=0;i<3;i++){
                Caption(ids[i],34+i*181,68,151,22,12,muted,true);
                batteries[i]=Caption("—",34+i*181,89,146,29,21,ink,true);
            }
            Caption("Управление наушниками",20,147,350,23,14,ink,true);
            anc=ActionKey("ANC",20,178,172,delegate{if(state!=null)Send("anc "+(1-state.anc));});
            wind=ActionKey("Anti-Wind",201,178,172,delegate{if(state!=null)Send("wind "+(1-state.wind));});
            bass=ActionKey("Bass Boost",382,178,172,delegate{if(state!=null)Send("bass "+(1-state.bass));});
            Caption("Режим звука",35,237,138,26,13,muted,true);
            profile=Caption("—",170,237,370,26,15,mint,true);
            hint=Caption("",35,265,504,43,13,muted,false);
            string[] names={"Бас","Низ / ср.","Середина","Верх / ср.","Верх"};
            for(int i=0;i<5;i++){
                int x=36+i*102;
                Label title=Caption(names[i],x,313,93,21,12,muted,true);
                title.TextAlign=ContentAlignment.MiddleCenter;
                var k=new NumericUpDown{Minimum=-6,Maximum=6,Increment=0.1M,DecimalPlaces=1,TextAlign=HorizontalAlignment.Center,
                    BackColor=washColor,ForeColor=ink,BorderStyle=BorderStyle.FixedSingle,Font=Face(15,true),AccessibleName=names[i]+" в децибелах"};
                k.SetBounds(S(x+4),S(419),S(85),S(29));knobs[i]=k;
                k.ValueChanged+=delegate{if(!loading){UpdateButtons();Invalidate();}};Controls.Add(k);
            }
            flat=ActionKey("По нулям",35,460,114,delegate{ShowValues(true);});
            undo=ActionKey("Отменить",158,460,115,delegate{ShowValues(false);});
            apply=ActionKey("Применить EQ",348,460,190,delegate{
                if(state==null||!state.CanEq||!dirty)return;
                var request=new StringBuilder("eq");
                foreach(var k in knobs)request.Append(" ").Append(((int)Math.Round(k.Value*10)).ToString(CultureInfo.InvariantCulture));
                Send(request.ToString());
            });
            result=Caption("",20,515,536,40,13,muted,false);
            Caption("Изменения сохраняются в наушниках. Диапазон EQ от −6 до +6 дБ.",20,554,537,23,12,muted,false);
            Shown+=delegate{Send("status");};
            FormClosing+=delegate(object s, FormClosingEventArgs e){
                if(writing && e.CloseReason==CloseReason.UserClosing){e.Cancel=true;result.Text="Дождитесь проверки настройки…";}
            };
            UpdateButtons();
        }
        void ToggleLabel(Button b,string title,int v,bool allow){
            b.Text=title+"   "+(v==1?"Вкл.":v==0?"Выкл.":"—");
            b.Enabled=!busy && !dirty && allow && v>=0;
            b.BackColor=b.Enabled && v==1?onColor:washColor;b.ForeColor=v==1?mint:ink;
        }
        void ShowValues(bool zero){
            loading=true;
            for(int i=0;i<5;i++){
                bool known=state!=null && state.eq[i]!=999;
                knobs[i].Visible=known;
                knobs[i].Value=known && !zero ? state.eq[i]/10M : 0;
            }
            loading=false;UpdateButtons();Invalidate();
        }
        void UpdateButtons(){
            bool have=state!=null;
            bool edit=have && state.CanEq && !busy;
            dirty=false;
            for(int i=0;i<5;i++){
                var k=knobs[i];
                if(edit && Math.Round(k.Value*10)!=state.eq[i])dirty=true;
                k.ReadOnly=!edit;k.Enabled=edit;
                k.Visible=edit;
            }
            flat.Enabled=edit;apply.Enabled=undo.Enabled=edit&&dirty;
            apply.BackColor=apply.Enabled?onColor:washColor;apply.ForeColor=mint;
            refresh.Enabled=!busy && !dirty;
            ToggleLabel(anc,"ANC",have?state.anc:-1,have&&state.transparency==0);
            ToggleLabel(wind,"Anti-Wind",have?state.wind:-1,have);
            ToggleLabel(bass,"Bass Boost",have&&state.mode==1?state.bass:-1,have&&state.mode==1);
            profile.Text=have?state.Profile:"—";
            hint.Text=!have?"Для связи нужен Bluetooth Windows и сопряжённые TW 4.":
                state.mode!=1?"Сохранённый EQ показан для справки. Чтобы менять EQ и бас, выберите обычный эквалайзер в Smart Control и обновите данные.":
                !state.CanEq?"Наушники не сообщили параметры всех пяти полос.":
                dirty?"Изменения пока не записаны. Нажмите «Применить EQ» или «Отменить».":"Меняйте полосы шагом 0,1 дБ. Кнопка «По нулям» меняет только предпросмотр.";
            if(have && state.transparency!=0 && !busy)
                result.Text=state.transparency==1?"Прозрачность включена. Для управления ANC выключите её в Smart Control.":"Статус прозрачности неизвестен. Управление ANC недоступно.";
        }
        void Send(string request){
            if(busy)return;
            busy=true;writing=request!="status";UpdateButtons();
            result.ForeColor=muted;result.Text=writing?"Применяю и проверяю настройку…":"Запрашиваю данные TW 4…";
            ThreadPool.QueueUserWorkItem(delegate{
                string row=Execute(request);
                try{if(!IsDisposed && IsHandleCreated)BeginInvoke((Action)delegate{
                    if(IsDisposed)return;
                    bool set=writing;busy=writing=false;
                    state=EarStatus.Parse(row);
                    for(int i=0;i<3;i++){
                        int n=state==null?-1:state.battery[i];
                        batteries[i].Text=n>=0?n+" %":"—";
                        batteries[i].ForeColor=n>=0&&n<=20?root.amber:ink;
                    }
                    if(state!=null)root.NewCharge(state.battery);
                    result.ForeColor=state!=null?mint:root.amber;
                    result.Text=state==null?EarStatus.Error(row):
                        (set?"Наушники подтвердили изменение":"Получено от TW 4")+"   ·   "+DateTime.Now.ToString("HH:mm:ss");
                    ShowValues(false);
                });}catch(InvalidOperationException){}
            });
        }
        static string Execute(string request){
            string py=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles),@"Python313\python.exe");
            string file=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,@"windows\tw4_control.py");
            if(!File.Exists(file)||!File.Exists(py))return "ERROR PYTHON";
            try{
                var si=new ProcessStartInfo(py,"-I -B -u \""+file+"\" "+request){
                    WorkingDirectory=Path.GetDirectoryName(file),UseShellExecute=false,CreateNoWindow=true,RedirectStandardOutput=true};
                using(var p=Process.Start(si)){
                    // The helper emits one small line. Allow time for verification and rollback.
                    if(!p.WaitForExit(request=="status"?16000:90000)){
                        try{p.Kill();}catch(Exception){}
                        return "ERROR TIMEOUT";
                    }
                    string text=p.StandardOutput.ReadToEnd().Trim();
                    if(p.ExitCode!=0 && !text.StartsWith("ERROR "))return "ERROR NO_LINK";
                    return text;
                }
            }catch(Exception){return "ERROR NO_LINK";}
        }
        protected override void OnPaint(PaintEventArgs e){
            base.OnPaint(e);
            if(root==null||knobs[4]==null)return;
            var g=e.Graphics;g.ScaleTransform(root.scale,root.scale);g.SmoothingMode=SmoothingMode.AntiAlias;
            g.TextRenderingHint=System.Drawing.Text.TextRenderingHint.ClearTypeGridFit;
            for(int i=0;i<3;i++){
                int x=20+i*181;root.Panel(g,x,60,172,76,tile);
                root.Rect(g,x+14,120,144,4,rule);
                int n=state==null?-1:state.battery[i];
                if(n>=0)root.Rect(g,x+14,120,144*n/100f,4,n<=20?root.amber:mint);
            }
            root.Panel(g,20,226,534,282,tile);
            using(var pen=new Pen(rule,1)){
                for(int i=0;i<3;i++)g.DrawLine(pen,43,342+i*33,530,342+i*33);
            }
            PointF? last=null;
            for(int i=0;i<5;i++){
                float x=82+i*102;
                if(state==null||state.eq[i]==999){last=null;root.T(g,"—",x-6,423,14,muted);continue;}
                decimal db=knobs[i].Value;
                float y=375-5.5f*(float)db;
                Color c=state.CanEq?mint:root.blue;
                var point=new PointF(x,y);
                if(last.HasValue)using(var pen=new Pen(c,2.0f))g.DrawLine(pen,last.Value,point);
                using(var b=new SolidBrush(c))g.FillEllipse(b,x-4,y-4,8,8);
                last=point;
                if(!knobs[i].Enabled){
                    string s=db.ToString("+0.0;-0.0;0.0",ru)+" дБ";
                    root.T(g,s,x-24,422,13,ink,true);
                }
            }
        }
    }
}
}
