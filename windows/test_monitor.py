"""Offline regressions for stream-field parser. No device or audio access."""
import unittest
from unittest.mock import patch
import tw4_stream as tw
from mtw4 import parse

def read(*pages):
    with patch('tw4_stream.query',side_effect=pages):
        return tw.stats(None)

class StatsTests(unittest.TestCase):
    def test_stream(self):
        data=bytes.fromhex("00 0001 01000105 02000101 030004000f4240")
        self.assertEqual(read(('ok',data)),'BPS 1000000 5')
    def test_empty(self):
        for val in ['030000','03000400000000','030104000f4240','0300020070','']:
            self.assertEqual(read(('ok',bytes.fromhex('00000101000105'+val))),'EMPTY')
    def test_nocodec(self):
        self.assertEqual(read(('ok',bytes.fromhex('000001030004000f4240'))),'NO_CODEC')
    def test_unknown(self):
        self.assertEqual(read(('error',b'\x05')),'UNSUPPORTED')
    def test_invalid(self):
        for raw in ['000100','0000010300040010','000001010000010000','00000102','000001040000010000']:
            with self.assertRaises(ValueError):parse(bytes.fromhex(raw))
    def test_paged(self):
        a=bytes.fromhex('01000101000105');b=bytes.fromhex('000001030004000f4240')
        self.assertEqual(read(('ok',a),('ok',b)),'BPS 1000000 5')

    def test_actual_mtw4_frame(self):
        data=bytes.fromhex('0000010100010502000101030000040002ffba050002fffe')
        with patch('tw4_stream.query',side_effect=[('ok',data),('ok',bytes.fromhex('000001030000'))]):
            self.assertEqual(tw.live(None,True),'LIVE - 5 1 -70 65534')
    def test_rate_receipt(self):
        data=bytes.fromhex('0000010100010502000101030000040002ffba050002fffe')
        with patch('tw4_stream.query',side_effect=[('ok',data),('ok',bytes.fromhex('000001030004000f4240'))]):
            self.assertEqual(tw.live(None,True),'LIVE 1000000 5 1 -70 65534')
    def test_incorrect_descriptors(self):
        for val in ['000001030000','00000103000400000000','000001040004000f4240','00000103000400']:
            with patch('tw4_stream.query',return_value=('ok',bytes.fromhex(val))):
                self.assertIsNone(tw.individual(None))

if __name__=='__main__':unittest.main()
