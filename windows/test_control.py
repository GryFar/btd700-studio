"""Offline GAIA control regressions. No network, audio or Bluetooth device needed."""
import contextlib
import io
import os
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tw4_control as tw


class SimulatedEarbuds:
    def __init__(self):
        self.replies = {
            0x0603: bytes([30, 40, 100]),
            0x0804: b'\x00\x01',
            0x1000: b'\x05\xc4\x3c\x00\x00',
            0x1009: b'\x01',
            0x1a05: b'\x01',
            0x1a01: b'\x01\x01\x02\x00\x03\x00',
            0x1805: b'\0',
        }
        self.eq = [30, -10, -20, 0, 10]
        self.model = b'MOMENTUM TW 4\0'
        self.pending = bytearray()
        self.connections = []
        self.writes = []
        self.blocked = []
        self.reject = set()
        self.ignored = set()
        self.lost = set()
        self.incomplete = set()

    def settimeout(self, timeout):
        assert timeout > 0

    def recv(self, count):
        out = self.pending[:count]
        del self.pending[:count]
        return bytes(out)

    def sendall(self, frame):
        marker, ver, flags, size, vendor, cmd = struct.unpack('>BBBBHH', frame[:8])
        payload = frame[8:]
        assert (marker, ver, flags, size) == (255, 3, 0, len(payload))
        response = cmd | 0x100
        if (vendor, cmd) == (29, 4):
            assert not payload
            reply = self.model
        else:
            assert vendor == 0x0495
            if cmd in self.replies:
                assert payload == b''
                reply = self.replies[cmd]
            elif cmd == 0x1002:
                band, = payload
                reply = (b'' if band in self.incomplete else struct.pack('b', self.eq[band]))
            else:
                assert cmd in (0x1001, 0x1008, 0x1a04, 0x1a00)
                self.writes.append((cmd, payload))
                number = len(self.writes)
                reply = b''
                if number in self.reject:
                    response = cmd | 0x180
                    reply = b'\x05'
                elif number not in self.ignored:
                    if cmd == 0x1001:
                        index, gain = struct.unpack('Bb', payload)
                        self.eq[index] = gain
                    elif cmd == 0x1a00:
                        assert len(payload) == 2 and payload[0] == 1
                        self.replies[0x1a01] = payload + self.replies[0x1a01][2:]
                    else:
                        assert payload in (b'\0', b'\1')
                        self.replies[cmd + 1] = payload
                if number in self.lost:
                    raise TimeoutError()
        self.pending += struct.pack('>BBBBHH', 255, 3, 0, len(reply), vendor, response) + reply

    def connect(self, target):
        self.connections.append(target)
        if target[1] in self.blocked:
            raise OSError('busy')

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass


class TestControl(unittest.TestCase):
    def setUp(self):
        self.socket = SimulatedEarbuds()
        self.devices = [('test', [11, 12, 14])]
        self.fake_pair = patch.object(tw, 'paired', return_value=self.devices)
        self.fake_socket = patch.object(tw.socket, 'socket', return_value=self.socket)
        self.pair = self.fake_pair.start()
        self.link = self.fake_socket.start()
        self.addCleanup(self.fake_pair.stop)
        self.addCleanup(self.fake_socket.stop)

    def call(self, *args):
        return tw.run(list(args))

    def test_status_is_read_only_and_preserves_sign(self):
        expected = 'OK 30 40 100 1 1 1 0 1 30 -10 -20 0 10'
        self.assertEqual(self.call(), expected)
        self.assertEqual(self.call('status'), expected)
        self.assertEqual(self.socket.connections, [('test', 12), ('test', 12)])
        self.assertEqual(self.socket.writes, [])

    def test_fallback_channel(self):
        self.socket.blocked = [12]
        self.assertTrue(self.call().startswith('OK '))
        self.assertEqual(self.socket.connections, [('test', 12), ('test', 11)])

    def test_unknown_channel_blocked(self):
        self.devices[0] = ('test', [14])
        with self.assertRaisesRegex(tw.Error, 'NO_LINK'):
            self.call('wind', '0')
        self.link.assert_not_called()

    def test_no_link_and_no_other_services_used(self):
        self.socket.blocked = [12, 11]
        with self.assertRaisesRegex(tw.Error, 'NO_LINK'):
            self.call('anc', '0')
        self.assertEqual(self.socket.connections, [('test', 12), ('test', 11)])
        self.assertFalse(self.socket.writes)

    def test_zero_or_multiple_matches(self):
        for n in (0, 2):
            self.pair.return_value = self.devices * n
            with self.assertRaisesRegex(tw.Error, 'NOT_PAIRED'):
                self.call('wind', '1')
        self.link.assert_not_called()

    def test_model_guard(self):
        for name in (b'MOMENTUM TW 40', b'MTW4 other', b'', b'MOMENTUM TW 3'):
            self.socket.model = name
            with self.assertRaisesRegex(tw.Error, 'MODEL'):
                self.call('wind', '0')
        self.assertFalse(self.socket.writes)

    def test_battery_can_be_called_directly(self):
        self.assertEqual(tw.battery(self.socket), (30, 40, 100))
        self.socket.replies[0x0603] = bytes([0, 101, 255])
        self.assertEqual(tw.battery(self.socket), (0, -1, -1))
        self.socket.replies[0x0603] = bytes([50, 60])
        self.assertEqual(tw.battery(self.socket), (-1, -1, -1))
        self.assertFalse(self.socket.writes)

    def test_parse_errors_are_local(self):
        for args in [('status', '1'), ('raw', '0'), ('anc',), ('anc', '01'), ('wind', '2'),
                     ('wind', '0', '1'), ('eq', '3'), ('eq', '0', '0', '-61', '0', '0'),
                     ('eq', '61', '0', '-60', '0', '0'), ('eq', '0', '1.0', '0', '0', '0')]:
            with self.assertRaisesRegex(tw.Error, 'ARGUMENT'):
                self.call(*args)
        self.pair.assert_not_called()
        self.link.assert_not_called()

    def test_unknowns_are_not_misreported_as_off_or_flat(self):
        self.socket.replies.update({0x0804: b'\x01\x00', 0x1a05: b'\x05',
                                    0x1009: b'', 0x1a01: bytes([1, 1, 1, 0, 3, 0])})
        self.socket.incomplete.add(0)
        self.assertEqual(self.call(), 'OK 30 40 100 -1 -1 -1 0 -1 999 -10 -20 0 10')
        self.assertFalse(self.socket.writes)

    def test_protect_personalization(self):
        self.socket.replies[0x0804] = b'\0\x03'
        self.assertEqual(self.call().split()[8], '3')
        for args in [('eq', '0', '0', '0', '0', '0'), ('bass', '0')]:
            with self.assertRaisesRegex(tw.Error, 'MODE'):
                self.call(*args)
        self.assertFalse(self.socket.writes)
        self.assertEqual(self.call('wind', '0'), 'OK 30 40 100 1 0 1 0 3 30 -10 -20 0 10')
        self.assertEqual(self.socket.writes, [(0x1a00, b'\x01\0')])

    def test_anc_protects_transparency(self):
        for value, code in [(b'\1', 'TRANSPARENCY'), (b'', 'UNSUPPORTED')]:
            self.socket.replies[0x1805] = value
            with self.assertRaisesRegex(tw.Error, code):
                self.call('anc', '0')
        self.assertFalse(self.socket.writes)

    def test_wind_uses_mode_id(self):
        self.socket.replies[0x1a01] = bytes([3, 0, 1, 1, 2, 0])
        self.assertEqual(self.call().split()[5], '1')
        self.socket.replies[0x1a01] = bytes([3, 0, 1, 2, 2, 0])
        with self.assertRaisesRegex(tw.Error, 'UNSUPPORTED'):
            self.call('wind', '0')
        self.assertFalse(self.socket.writes)

    def test_anc_and_bass_round_trip_and_skip_duplicate(self):
        self.call('anc', '1')
        self.assertFalse(self.socket.writes)
        self.assertEqual(self.call('anc', '0').split()[4], '0')
        self.assertEqual(self.call('bass', '0').split()[6], '0')
        self.assertEqual(self.socket.writes, [(0x1a04, b'\0'), (0x1008, b'\0')])

    def test_eq_write_signed_and_only_changes(self):
        self.assertEqual(self.call('eq', '-60', '-10', '-20', '60', '10'),
                         'OK 30 40 100 1 1 1 0 1 -60 -10 -20 60 10')
        self.assertEqual(self.socket.writes, [(0x1001, bytes([0, 196])), (0x1001, bytes([3, 60]))])

    def test_no_writing_without_exact_firmware_support(self):
        for cfg in (b'', b'\x04\xc4\x3c', b'\x05\xd8\x3c', b'\x05\xc4\x32'):
            self.socket.replies[0x1000] = cfg
            with self.assertRaisesRegex(tw.Error, 'UNSUPPORTED'):
                self.call('eq', '0', '0', '0', '0', '0')
        self.assertFalse(self.socket.writes)

    def test_no_writing_unreadable_or_out_of_range_band(self):
        self.socket.eq[0] = 61
        with self.assertRaisesRegex(tw.Error, 'UNSUPPORTED'):
            self.call('eq', '0', '0', '0', '0', '0')
        self.assertFalse(self.socket.writes)

    def test_partial_eq_rejected_rolls_back(self):
        old = self.socket.eq[:]
        self.socket.reject = {2}
        with self.assertRaisesRegex(tw.Error, 'RESTORED'):
            self.call('eq', '0', '0', '0', '0', '0')
        self.assertEqual(self.socket.eq, old)
        self.assertEqual(self.socket.writes[-1], (0x1001, bytes([0, 30])))

    def test_readback_detects_silent_failure_and_rolls_back(self):
        old = self.socket.eq[:]
        self.socket.ignored = {2}
        with self.assertRaisesRegex(tw.Error, 'RESTORED'):
            self.call('eq', '0', '0', '0', '0', '0')
        self.assertEqual(self.socket.eq, old)

    def test_lost_reply_does_not_repeat_write_on_another_channel(self):
        self.socket.lost = {1}
        with self.assertRaisesRegex(tw.Error, 'RESTORED'):
            self.call('wind', '0')
        self.assertEqual(self.socket.connections, [('test', 12)])
        self.assertEqual(self.socket.replies[0x1a01][1], 1)

    def test_rollback_failure_not_hidden(self):
        self.socket.reject = {2, 3}
        with self.assertRaisesRegex(tw.Error, 'ROLLBACK_FAILED'):
            self.call('eq', '0', '0', '0', '0', '0')
        self.assertEqual(self.socket.eq[0], 0)

    def test_cli_returns_one_ascii_line(self):
        for args, result, status in [(['unknown'], 'ERROR ARGUMENT', 1),
                                     (['status'], 'OK 30 40 100 1 1 1 0 1 30 -10 -20 0 10', 0)]:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(tw.main(args), status)
            self.assertEqual(out.getvalue(), result + '\n')


if __name__ == '__main__':
    unittest.main()
