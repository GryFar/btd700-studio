// Read-only btd700ctl for Windows. LGPL-2.1.
using System;
using System.IO;
namespace Btd700Ctl {
internal sealed partial class Sample {
    public DateTime At = DateTime.Now;
    public string Error = null;
    public bool Audio {get {return Error==null && state==P.STATE_STREAMING_AUDIO;}}
    public string Codec { get {
        if(!Audio) return "—";
        switch(codec){
            case P.CODEC_SBC:return "SBC";
            case P.CODEC_APTX:return "aptX";
            case P.CODEC_APTX_ADAPTIVE:return "aptX Adaptive";
            case P.CODEC_APTX_LOSSLESS:return "aptX Lossless";
            case P.CODEC_APTX_LITE:return "aptX Lite";
            case P.CODEC_LC3:return "LC3";
            default: return "—";
        }
    }}
    public int Bits {get {return !Audio?0:resolution==P.RES_16BIT?16:resolution==P.RES_24BIT?24:0;}}
    public int Hz {get {return !Audio?0:frequency==P.FREQ_44100?44100:frequency==P.FREQ_48000?48000:frequency==P.FREQ_96000?96000:0;}}
    public string Mode {get {return Error!=null?"—":mode==P.AUDIO_MODE_HIGH_QUALITY?"Standard":mode==P.AUDIO_MODE_GAMING?"Gaming":mode==P.AUDIO_MODE_BROADCAST?"Broadcast":"—";}}
    public string Transport {get {return Error!=null||state<2?"—":transport==P.TRANSPORT_CLASSIC?"BT Classic":transport==P.TRANSPORT_LE_AUDIO?"LE Audio":transport==P.TRANSPORT_MULTIPOINT?"Multipoint":"—";}}
    public string Status {get {
        if(Error!=null)return Error;
        switch(state){case P.STATE_DISCONNECTED:return "Наушники отключены"; case P.STATE_CONNECTED:return "Ожидание звука"; case P.STATE_STREAMING_AUDIO:return "Передача звука"; case P.STATE_STREAMING_VOICE:return "Голосовой вызов"; default:return "Подключение";}
    }}
    public static Sample Read(HidLink link) {
        var s=new Sample();
        s.state_read(link);
        s.audio_config_read(link);
        if(s.Audio) {s.active_codec_read(link);s.audio_quality_read(link);s.state_read(link);}
        s.At=DateTime.Now;
        return s;
    }
}
}