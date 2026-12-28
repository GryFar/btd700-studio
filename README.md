# BTD 700 Studio

[Русская инструкция](README-RU.md) · [Download for Windows x64](https://github.com/GryFar/btd700-studio/releases/latest)

Want to know whether your Sennheiser BTD 700 is still using aptX Lossless while a track plays? Open the monitor, start playback and watch the codec change. The counter shows how many valid readings reported Lossless over the last minute. A compact view can stay on top of your player.

## Quick start

1. Download **BTD700-Studio-v1.1.0-win-x64.zip** from [Releases](https://github.com/GryFar/btd700-studio/releases/latest) and extract the whole folder.
2. Plug in the BTD 700 and select it as the playback device. Start some audio.
3. Run **BTD700-Monitor.exe**. The USB view works without Python. The interface is in Russian. Click **Мини** for the small window or **Поверх окон** to pin it.

The USB monitor was tested on Windows 10 x64 with .NET Framework 4.x, a BTD 700 and MOMENTUM True Wireless 4. The executables are unsigned. Source and build instructions are included.

## Features

| View | What it shows | Requirements |
| --- | --- | --- |
| USB | Active codec, bit depth, sample rate, transport and mode | BTD 700 |
| Подключить TW 4 | Lossless flag, RSSI and link quality reported by the earbuds | Paired MTW4, Windows Bluetooth and Python 3.13 |
| Звук TW 4 | Left, right and case battery levels, sound mode, ANC, Anti-Wind, Bass Boost and five EQ bands | One paired MTW4, Windows Bluetooth and Python 3.13 |
| Включить анализ выхода | Left and right peaks, spectrum, Spotify session, local FLAC rate and A/B measurements | Python 3.13 and the packages below |

**Why is Bluetooth bitrate blank?** The dongle exposes codec status. The MTW4 tested here returned an empty bitrate field over GAIA, even while reporting Lossless. The display shows a dash unless the earbuds return a usable rate and the codec family matches. The FLAC number measures how the PC mix compresses locally at 16-bit/44.1 kHz. It cannot tell you the aptX radio bitrate.

## Earbud controls in 1.1.0

The monitor looks for `C:\Program Files\Python313\python.exe`. Earbud controls and statistics use only the Python standard library. Pair one supported MTW4 set with the PC’s built-in Bluetooth and leave its second connection free. Keep the BTD 700 selected for playback.

Open **Звук TW 4** to read settings. Startup and opening the panel leave the earbuds unchanged. Only a manual change in the panel writes to the earbuds. The case battery is the last reported value and may be out of date.

- **ANC and wind.** Turn off Transparency in the phone app before changing ANC. In a still room, try switching Anti-Wind off. Keep it available outdoors.
- **EQ and Bass Boost.** To edit the five bands (−6 to +6 dB) or Bass Boost, select the regular equalizer in the phone app. Studio locks these controls in Sound Personalization and other modes to protect your profile.
- **Fit.** Use the Fit Test in Sennheiser’s phone app to check the ear tips.

## Output analysis

To install the analyzer packages, run this command in PowerShell from the extracted folder.

```powershell
& "$env:ProgramFiles\Python313\python.exe" -m pip install -r requirements.txt
```

- **Compare two settings.** Click **Замер A**, play the same passage with another setting and click **Замер B**. Each slot keeps the peak and stereo RMS of ten full seconds in dBFS. Use your player to adjust EQ and replay the passage. The Windows meter measures the mix before the earbuds apply their own EQ and ANC.
- **Check routing.** The Spotify indicator reads active Windows audio sessions. Other apps playing through the same output also contribute to the measurements. Exclusive playback may prevent analysis.
- **Privacy.** Output analysis uses WASAPI loopback on the BTD 700. Audio stays in memory. The monitor does not record the microphone, write audio files or upload telemetry.

The USB monitor leaves dongle settings alone. Separate developer tools `windows/output_format.py` and `windows/spotify_output.py` can change Windows settings when explicitly invoked with write options. Their `--status` option only reads settings. Windows can decline these changes.

## Build and test

From the source folder on Windows x64, use Python 3.13 with the optional packages above and the .NET Framework 4.x compiler. Close any copy running from the build folder first.

```powershell
python -B windows/build.py
python -B -m unittest discover -s windows -p "test_*.py"
```

The build regenerates `windows/Protocol.cs` and produces the dashboard and a console tool. Run `.\btd700ctl.exe --watch` for live USB readings. See [the build notes](BUILD.md) for offline C# tests and protocol references.

If you try another headset, [open an issue](https://github.com/GryFar/btd700-studio/issues) with the model, Windows version and which readings worked. Please remove device addresses and personal details.

## Credits and license

The USB protocol comes from [sobalap/btd700ctl](https://github.com/sobalap/btd700ctl/tree/747f3d6bcac91bdb36872038225e06eebc93f07a). The original sources are in [upstream](upstream). The Windows adaptation adds a read-only HID client, dashboard, optional MTW4 controls, statistics and audio analysis. The earbud controls follow [community protocol notes](https://github.com/gabors0/smartcontrol-linux/blob/main/docs/PROTOCOL.md). See [LICENSE](LICENSE) for LGPL 2.1. This is an independent project, unaffiliated with Sennheiser.
