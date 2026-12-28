# Building BTD 700 Studio

Version 1.1.0 · Windows adaptation dated 2026-12-28

## Windows x64

Use Windows PowerShell or PowerShell 7 from the root of the source tree. The build uses Python 3.13, the .NET Framework compiler and the local copy of the C sources. It does not download a toolchain or install a driver.

```powershell
python -B windows/build.py
```

The Python interpreter used for the build can be on PATH. The GUI looks for its optional helpers under `C:\Program Files\Python313`. Install the packages into that interpreter if you use the audio analyzer. Package versions in requirements.txt are the ones used during testing.

## Offline tests

```powershell
python -m pip install -r requirements.txt
python -B -m unittest discover -s windows -p "test_*.py"
if ($LASTEXITCODE) { throw "Python tests failed" }

Push-Location windows
try {
    $test = Join-Path $env:TEMP ("BTD700-" + [Guid]::NewGuid().ToString("N") + ".exe")
    $sources = Get-ChildItem -File -Filter "*.cs" | Select-Object -ExpandProperty FullName
    & "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /codepage:65001 /platform:x64 /target:exe "/out:$test" /main:Btd700Ctl.TestWindow @sources
    if ($LASTEXITCODE) { throw "C# compilation failed" }
    & $test
    if ($LASTEXITCODE) { throw "C# tests failed" }
} finally {
    Pop-Location
}
```

The tests cover the GAIA field parser, route detection, mock routing changes, PCM formats, in-memory FLAC conversion, spectrum, stereo RMS, rolling counters and A/B slots. They do not play sound or require a headset.

## Protocol and changes

The [upstream snapshot](https://github.com/sobalap/btd700ctl/tree/747f3d6bcac91bdb36872038225e06eebc93f07a) is included unchanged. The Windows implementation in `windows/` is distributed under the [GNU Lesser General Public License version 2.1](LICENSE). The generator ports five GET replies into C# for the Windows HID client. The original Linux daemon and control functions are separate from the Windows monitor.

Both MTW4 helpers use Python 3.13’s standard library and the GAIA service on a single paired MTW4. The [community protocol notes](https://github.com/gabors0/smartcontrol-linux/blob/main/docs/PROTOCOL.md) describe the supported messages. Reading the panel is independent of USB status polling. The sound panel sends settings only on user action. The available controls depend on earbud mode and firmware.

The Windows analyzer reads the shared mix from one matching output, before any processing in the earbuds. Valid Lossless readings are sampled observations. A switch between polls can be missed. Signal quality readings in multipoint mode may refer to another connection.

## References

- [Microsoft, WASAPI loopback](https://learn.microsoft.com/en-us/windows/win32/coreaudio/loopback-recording)
- [Xiph.Org, FLAC](https://xiph.org/flac/faq.html)
- [btd700ctl](https://github.com/sobalap/btd700ctl)
- [GAIA streaming statistics field layout](https://github.com/boycechan/gaia-client-android/blob/e520ca78d178ae52e225154280739411584d2d59/app/src/main/java/com/qualcomm/qti/gaiaclient/ui/settings/statistics/definitions/StreamingStatistics.kt)
- [MTW4 protocol notes](https://github.com/gabors0/smartcontrol-linux/blob/main/docs/PROTOCOL.md)
- [GAIA statistics on another headset](https://github.com/steph4n-gh/signal-deck/blob/main/docs/08-statistics.md)
