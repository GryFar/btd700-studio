// Generated from upstream btd700ctl. LGPL-2.1. See build.py.
namespace Btd700Ctl { internal static class P {
public const ushort VENDOR_ID=0x3542;
public const ushort PID=0x3001;
public const ushort USAGE_PAGE=0xFFA2;
public const byte USAGE=0x01;
public const byte REPORT_ID=0x34;
public const byte MARKER_HOST_CMD=0xFE;
public const byte MARKER_DONGLE_RSP=0xFF;
public const int AUDIO_MODE_HIGH_QUALITY=0;
public const int AUDIO_MODE_GAMING=1;
public const int AUDIO_MODE_BROADCAST=2;
public const int TRANSPORT_DISCONNECTED=0;
public const int TRANSPORT_CLASSIC=1;
public const int TRANSPORT_LE_AUDIO=2;
public const int TRANSPORT_MULTIPOINT=3;
public const int FREQ_44100=1;
public const int FREQ_48000=2;
public const int FREQ_96000=3;
public const int RES_16BIT=1;
public const int RES_24BIT=2;
public const int STATE_NONE=0;
public const int STATE_DISCONNECTED=1;
public const int STATE_CONNECTED=2;
public const int STATE_STREAMING_AUDIO=3;
public const int STATE_STREAMING_VOICE=4;
public const int CODEC_SBC=1 << 0;
public const int CODEC_APTX=1 << 1;
public const int CODEC_APTX_ADAPTIVE=1 << 2;
public const int CODEC_APTX_LOSSLESS=1 << 3;
public const int CODEC_APTX_LITE=1 << 4;
public const int CODEC_LC3=1 << 5;
}
internal sealed partial class Sample {
public int major,minor,build;
public void firmware_version_read(HidLink dev){byte[] resp=dev.Query(18,3);
if(resp[3]==3) resp[7]=0;
major=resp[4];
minor=resp[5];
build=(resp[6] | (resp[7] << 8));
}
public int state;
public void state_read(HidLink dev){byte[] resp=dev.Query(6,1);
state=resp[4];
}
public int mode,transport;
public void audio_config_read(HidLink dev){byte[] resp=dev.Query(1,2);
mode=resp[4];
transport=resp[5];
if(resp[3]>=3 && resp[6]>=1 && resp[6]<=2) transport=resp[6];
}
public int codec;
public void active_codec_read(HidLink dev){byte[] resp=dev.Query(5,1);
if(resp[3]==1) resp[5]=0;
codec=(resp[4] | (resp[5] << 8));
}
public int resolution,frequency;
public void audio_quality_read(HidLink dev){byte[] resp=dev.Query(8,2);
resolution=resp[4];
frequency=resp[5];
}
}}
