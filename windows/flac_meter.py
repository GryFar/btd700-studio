"""BTD 700 shared render mix -> local FLAC comparison. No recording or output audio.

The sample peak is measured on the original float mix. FLAC sizes are packet
lengths for a separate stereo 16-bit, 44.1 kHz encode in memory. They cannot
recover the aptX data rate or verify what reached the headphones.
"""
import argparse
from collections import deque
from contextlib import contextmanager
import ctypes as c
import math
import os
import struct
import sys
import time
import uuid

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def load_modules():
    global av, np, ca
    import av
    import numpy as np
    import coreaudio as ca


RATE = 44100
GAP = 0.35
LOOPBACK = 0x00020000
DISCONTINUITY = 1
SILENT = 2
EMPTY = 0x08890001
P, U, I, Q = c.c_void_p, c.c_uint32, c.c_int32, c.c_int64
ptr, by = c.POINTER, c.byref


class SourceError(Exception):
    pass


def to_cd(mix, hz):
    """Resample a whole second using libswresample. Preserve LR ordering."""
    pcm = np.ascontiguousarray(mix, dtype=np.float32).reshape(1, -1)
    frame = av.AudioFrame.from_ndarray(pcm, format="flt", layout="stereo")
    frame.sample_rate = hz
    convert = av.AudioResampler(format="s16", layout="stereo", rate=RATE)
    frames = convert.resample(frame) + convert.resample(None)
    if sum(f.samples for f in frames) != RATE:
        raise SourceError("RESAMPLE")
    return frames


def flac_frames(frames):
    """Encode raw FLAC packets; do not include file headers or padding."""
    enc = av.CodecContext.create("flac", "w")
    enc.sample_rate = RATE
    enc.format = "s16"
    enc.layout = "stereo"
    enc.open()
    for frame in frames:
        yield from enc.encode(frame)
    yield from enc.encode(None)


class Meter:
    """Keep a one-second PCM work area and only aggregate counts for past intervals."""
    def __init__(self, hz, *, rms=False):
        self.rms = rms
        self.hz = hz
        self.data = np.zeros((hz, 2), dtype=np.float32)
        self.sizes = deque(maxlen=3)
        self.reset()

    def reset(self):
        self.sizes.clear()
        self.data.fill(0)
        self.used = 0
        self.quiet = 0

    def measure(self):
        peak = float(np.max(np.abs(self.data)))
        if not math.isfinite(peak) or peak <= 1.0 / 32768:
            self.reset()
            return "IDLE"
        size = sum(p.size for p in flac_frames(to_cd(self.data, self.hz)))
        if size <= 0:
            raise SourceError("FLAC")
        self.sizes.append(size)
        # Unweighted RMS of both channels in the original, unresampled mix.
        if self.rms:
            energy = np.mean(np.square(self.data, dtype=np.float64))
        self.data.fill(0)
        self.used = 0
        kbps = round(sum(self.sizes) * 8 / (len(self.sizes) * 1000))
        row = "PCM %d %d %.2f" % (self.hz, kbps, 20 * math.log10(peak))
        return row + (" RMS %.3f" % (10 * math.log10(energy)) if self.rms else "")

    def feed(self, samples):
        # Short inter-packet silences remain part of the input. Longer gaps
        # invalidate both the pending block and the rolling comparison.
        if not np.any(np.abs(samples) > 1.0 / 32768):
            self.quiet += len(samples)
            if self.quiet >= self.hz * GAP:
                if self.sizes or self.used:
                    self.reset()
                    yield "IDLE"
                self.quiet = self.hz
                return
        else:
            self.quiet = 0
        while len(samples):
            n = min(len(samples), self.hz - self.used)
            self.data[self.used:self.used + n] = samples[:n]
            self.used += n
            samples = samples[n:]
            if self.used == self.hz:
                yield self.measure()


def format_of(fmt):
    tag, channels, hz, _, align, bits, extra = struct.unpack("<HHIIHHH", c.string_at(fmt, 18))
    if tag == 0xFFFE and extra >= 22:
        subtype = uuid.UUID(bytes_le=c.string_at(fmt.value + 24, 16))
        if subtype == uuid.UUID("00000003-0000-0010-8000-00aa00389b71"):
            tag = 3
        elif subtype == uuid.UUID("00000001-0000-0010-8000-00aa00389b71"):
            tag = 1
    if channels != 2 or hz < 8000 or hz > 192000 or align * 8 != 2 * bits:
        raise SourceError("FORMAT")
    if (tag, bits) not in ((3, 32), (1, 16), (1, 24), (1, 32)):
        raise SourceError("FORMAT")
    return hz, align, tag


def samples_from(data, count, align, tag):
    buf = c.string_at(data, count * align)
    if tag == 3:
        return np.frombuffer(buf, "<f4").reshape(-1, 2)
    if align == 6:
        a = np.frombuffer(buf, "u1").reshape(-1, 3).astype(np.int32)
        v = (a[:, 0] << 8) | (a[:, 1] << 16) | (a[:, 2] << 24)
    else:
        v = np.frombuffer(buf, "<i2" if align == 4 else "<i4")
    return v.reshape(-1, 2).astype(np.float32) / float(1 << (v.itemsize * 8 - 1))


@contextmanager
def btd_render():
    """Use only one unambiguous active BTD 700 render endpoint, never a default."""
    with ca.endpoints() as (_, eps):
        candidates = []
        for ep in eps:
            try:
                if ca.name(ca.getid(ep))[0].strip().upper() == "BTD 700":
                    candidates.append(ep)
            except OSError:
                continue
        if len(candidates) != 1:
            raise SourceError("NO_BTD700" if not candidates else "MULTIPLE_BTD700")
        client = ca.api(candidates[0], "1cb9ad4c-dbfa-4c32-b178-c2f568a703b2")
        fmt, reader = P(), P()
        started = False
        try:
            ca.invoke(client, 8, [ptr(P)], by(fmt))
            hz, align, tag = format_of(fmt)
            ca.invoke(client, 3, [I, U, Q, Q, P, P], 0, LOOPBACK, 2_000_000, 0, fmt, None)
            ca.invoke(client, 14, [P, ptr(P)], ca.guid("c8adbd64-e71e-48a0-a4de-185c395cd317"), by(reader))
            ca.invoke(client, 10, ())
            started = True
            yield reader, hz, align, tag, candidates[0], eps
        finally:
            if started:
                try:
                    ca.invoke(client, 11, ())
                except OSError:
                    pass
            ca.release(reader)
            if fmt:
                ca.com.CoTaskMemFree(fmt)
            ca.release(client)


def packet(reader, align, tag):
    n, flags, buf = U(), U(), P()
    status = ca.invoke(reader, 3, [ptr(P), ptr(U), ptr(U), P, P], by(buf), by(n), by(flags), None, None)
    if status == EMPTY:
        return None
    try:
        if not n.value:
            return None
        if flags.value & SILENT or not buf:
            block = np.zeros((n.value, 2), dtype=np.float32)
        else:
            block = samples_from(buf, n.value, align, tag)
        return block, bool(flags.value & DISCONTINUITY)
    finally:
        ca.invoke(reader, 4, [U], n.value)


@contextmanager
def parent_alive(pid):
    if not pid:
        yield lambda: True
        return
    kernel = c.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [U, I, U]
    kernel.OpenProcess.restype = P
    kernel.WaitForSingleObject.argtypes = [P, U]
    kernel.WaitForSingleObject.restype = U
    kernel.CloseHandle.argtypes = [P]
    handle = kernel.OpenProcess(0x00100000, 0, pid)  # SYNCHRONIZE only
    if not handle:
        yield lambda: False
        return
    try:
        yield lambda: kernel.WaitForSingleObject(handle, 0) == 258
    finally:
        kernel.CloseHandle(handle)


def emit(line):
    print(line, flush=True)


class Levels:
    """100 ms stereo peaks and a 16-band spectrum, never persist samples."""
    def __init__(self,hz):
        self.n=max(800,round(hz/10))
        self.window=np.hanning(self.n).astype(np.float32)
        self.data=np.zeros((self.n,2), np.float32)
        self.edges=np.clip(np.rint(np.geomspace(25,18000,17)*self.n/hz).astype(int),1,self.n//2+1)
        self.used=0
    def reset(self):
        self.data.fill(0)
        self.used=0
    def feed(self,block):
        while len(block):
            count=min(len(block),self.n-self.used)
            self.data[self.used:self.used+count]=block[:count]
            self.used+=count
            block=block[count:]
            if self.used!=self.n:continue
            peak=np.abs(self.data).max(axis=0)
            if np.isfinite(peak).all() and max(peak)>1.0/32768:
                # Mean power across ears avoids cancelling out-of-phase channels.
                power=np.abs(np.fft.rfft(self.data*self.window[:,None],axis=0))**2
                bins=np.r_[0,np.cumsum(power.mean(axis=1))][self.edges]
                bands=10*np.log10(np.maximum(np.diff(bins)*4.0/self.window.sum()**2,1e-10))
                db=20*np.log10(np.maximum(peak,1e-5))
                yield 'LV %.1f %.1f '%tuple(db)+' '.join(str(round(float(n))) for n in bands)
            self.reset()


def run(seconds, alive, *, rms=False):
    with btd_render() as (reader, hz, align, tag, ep, eps):
        meter = Meter(hz, rms=rms)
        levels=Levels(hz)
        route_at=0
        start = last = time.monotonic()
        idle_at = start + 1
        try:
            while alive() and (not seconds or time.monotonic() - start < seconds):
                if time.monotonic()>=route_at:
                    emit("ROUTE %d %s" % (hz,ca.spotify_route(ep,eps)))
                    route_at=time.monotonic()+1.5
                item = packet(reader, align, tag)
                now = time.monotonic()
                if item is None:
                    if now - last >= GAP and (meter.used or meter.sizes):
                        meter.reset()
                        levels.reset()
                        idle_at = now
                    if not meter.sizes and not meter.used and now >= idle_at:
                        emit("IDLE")
                        idle_at = now + 1
                    time.sleep(0.012)
                    continue
                block, gap = item
                if gap or now - last >= GAP:
                    if meter.sizes:
                        emit("IDLE")
                        idle_at = now + 1
                    meter.reset()
                    levels.reset()
                last = now
                for line in levels.feed(block):
                    emit(line)
                for line in meter.feed(block):
                    emit(line)
                    idle_at = now + 1
                del item, block
        finally:
            levels.reset()
            meter.reset()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=float, default=0.0)
    parser.add_argument("--parent", type=int, default=0)
    parser.add_argument("--rms", action="store_true")
    args = parser.parse_args()
    try:
        with parent_alive(args.parent) as alive:
            if alive():
                load_modules()
                if alive():
                    run(args.seconds, alive, rms=args.rms)
    except (BrokenPipeError, KeyboardInterrupt):
        return 0
    except SourceError as e:
        emit("ERROR " + str(e))
        return 1
    except ImportError:
        emit("ERROR DEPENDENCY")
        return 1
    except OSError:
        emit("ERROR WASAPI")
        return 1
    except Exception:
        emit("ERROR ANALYSIS")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
