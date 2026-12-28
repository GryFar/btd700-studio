"""Single-command MTW4 controls for Studio. Status is read only. LGPL-2.1.

Protocol reference: https://github.com/gabors0/smartcontrol-linux/blob/main/docs/PROTOCOL.md
The GUI uses signed tenths of a dB and five bands in device index order.
"""
import os
import re
import socket
import struct
import sys
from dataclasses import dataclass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mtw4 import paired, query, read_response

VENDOR = 0x0495
MODELS = (b'MOMENTUM TW 4', b'MTW4', b'MOMENTUM TRUE WIRELESS 4')
GET = {'battery': 0x0603, 'mode': 0x0804, 'config': 0x1000, 'eq': 0x1002,
       'bass': 0x1009, 'anc': 0x1A05, 'wind': 0x1A01, 'transparency': 0x1805}
SET = {'eq': 0x1001, 'bass': 0x1008, 'anc': 0x1A04, 'wind': 0x1A00}
UNKNOWN_EQ = (999,) * 5


class Error(Exception):
    pass


def battery(s):
    """Read levels over the already model-checked GAIA socket."""
    cmd = GET['battery']
    s.settimeout(2.2)
    s.sendall(struct.pack('>BBBBHH', 255, 3, 0, 0, VENDOR, cmd))
    status, data = read_response(s, VENDOR, cmd)
    if status != 'ok' or len(data) != 3:
        return (-1,) * 3
    return tuple(v if v <= 100 else -1 for v in data)


@dataclass(frozen=True)
class State:
    battery: tuple
    anc: int
    wind: int
    bass: int
    transparency: int
    mode: int
    eq: tuple

    def line(self):
        values = (*self.battery, self.anc, self.wind, self.bass,
                  self.transparency, self.mode, *self.eq)
        return "OK " + " ".join(map(str, values))


def arguments(args):
    if not args or args == ['status']:
        return 'status', None
    name = args[0]
    if name in ('wind', 'anc', 'bass') and len(args) == 2 and args[1] in ('0', '1'):
        return name, int(args[1])
    if name == 'eq' and len(args) == 6 and all(re.fullmatch(r'-?[0-9]{1,2}', s)
                                              for s in args[1:]):
        values = tuple(map(int, args[1:]))
        if all(-60 <= v <= 60 for v in values):
            return name, values
    raise Error('ARGUMENT')


class Controls:
    def __init__(self, sock):
        self.sock = sock
        status, model = query(sock, 29, 4)
        if status != 'ok' or model.rstrip(b'\0').upper() not in MODELS:
            raise Error('MODEL')

    def _request(self, name, index=None, value=None):
        data = b''
        if name == 'eq':
            if type(index) is not int or not 0 <= index < 5:
                raise Error('ARGUMENT')
            data = bytes([index])
        elif index is not None:
            raise Error('ARGUMENT')
        if value is None:
            cmd = GET[name]
        else:
            if name not in SET or type(value) is not int:
                raise Error('ARGUMENT')
            cmd = SET[name]
            if name == 'eq' and -60 <= value <= 60:
                data += struct.pack('b', value)
            elif name != 'eq' and value in (0, 1):
                data = bytes([1, value]) if name == 'wind' else bytes([value])
            else:
                raise Error('ARGUMENT')
        self.sock.settimeout(2.2)
        self.sock.sendall(struct.pack('>BBBBHH', 255, 3, 0, len(data), VENDOR, cmd) + data)
        status, reply = read_response(self.sock, VENDOR, cmd)
        if status == 'ok':
            return reply
        if value is not None:
            raise Error('REJECTED')
        return b''

    def _switch(self, name):
        data = self._request(name)
        if name == 'wind':
            if len(data) != 6 or set(data[::2]) != {1, 2, 3}:
                return -1
            wind = dict(zip(data[::2], data[1::2]))[1]
            return wind if wind in (0, 1) else -1
        return data[0] if data in (b'\0', b'\1') else -1

    def _mode(self):
        data = self._request('mode')
        return data[1] if len(data) == 2 and not data[0] and data[1] in range(1, 5) else -1

    def _band(self, index):
        data = self._request('eq', index)
        if len(data) == 1:
            gain, = struct.unpack('b', data)
            if -60 <= gain <= 60:
                return gain
        return 999

    def read(self):
        levels = battery(self.sock)
        eq = UNKNOWN_EQ
        if self._request('config')[:3] == struct.pack('Bbb', 5, -60, 60):
            eq = tuple(self._band(i) for i in range(5))
        return State(levels, self._switch('anc'), self._switch('wind'),
                     self._switch('bass'), self._switch('transparency'), self._mode(), eq)

    def _check(self, name):
        if name in ('eq', 'bass') and self._mode() != 1:
            raise Error('MODE')
        if name == 'anc':
            transparency = self._switch('transparency')
            if transparency == 1:
                raise Error('TRANSPARENCY')
            if transparency != 0:
                raise Error('UNSUPPORTED')

    def _restore(self, name, attempted):
        # The last packet may have taken effect even if the reply was lost.
        for index, previous in reversed(attempted):
            try:
                self._check(name)
                current = self._band(index) if name == 'eq' else self._switch(name)
                if current != previous:
                    self._request(name, index, previous)
            except (Error, OSError, ValueError, struct.error):
                pass  # Continue with earlier bands. Read back the entire state below.

    def apply(self, name, value):
        before = self.read()
        if name == 'status':
            return before
        if name not in SET:
            raise Error('ARGUMENT')
        self._check(name)
        old = getattr(before, name)
        if old == -1 or (name == 'eq' and 999 in old):
            raise Error('UNSUPPORTED')
        if old == value:
            return before
        if name == 'eq':
            changes = [(i, prev, value[i]) for i, prev in enumerate(old) if value[i] != prev]
        else:
            changes = [(None, old, value)]
        attempted = []
        try:
            for index, prev, new in changes:
                self._check(name)
                attempted.append((index, prev))
                self._request(name, index, new)
            after = self.read()
            if getattr(after, name) != value or (name == 'anc' and after.transparency != 0):
                raise Error('VERIFY')
            if name in ('eq', 'bass') and after.mode != 1:
                raise Error('MODE')
            return after
        except (Error, OSError, ValueError, struct.error) as exc:
            if not attempted:
                raise
            self._restore(name, attempted)
            try:
                restored = self.read()
                if (getattr(restored, name) != old or
                        (name == 'anc' and restored.transparency != before.transparency)):
                    raise Error('VERIFY')
            except (Error, OSError, ValueError, struct.error):
                raise Error('ROLLBACK_FAILED') from exc
            if isinstance(exc, Error) and str(exc) == 'REJECTED' and len(attempted) == 1:
                raise
            raise Error('RESTORED') from exc


def run(args):
    name, value = arguments(args)
    devices = list(paired())
    if len(devices) != 1:
        raise Error('NOT_PAIRED')
    addr, available = devices[0]
    for channel in (12, 11):
        if channel not in available:
            continue
        with socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM) as s:
            s.settimeout(3)
            try:
                s.connect((addr, channel))
                control = Controls(s)
            except OSError:
                continue
            # Never retry a possible write on the other channel.
            return control.apply(name, value).line()
    raise Error('NO_LINK')


def main(args):
    try:
        print(run(args), flush=True)
        return 0
    except Error as exc:
        print("ERROR", str(exc), flush=True)
    except (OSError, ValueError, IndexError, struct.error):
        print("ERROR NO_LINK", flush=True)
    return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
