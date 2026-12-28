"""Offline tests for BTD 700 endpoint detection and Spotify session labels."""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
import coreaudio as ca


class RouteTests(unittest.TestCase):
    physical=r'USB\VID_3542&PID_3001&MI_02\example'
    proxy=r'{1}.INTELAUDIO\CTLR_DEV_0000\0001'
    media=('SteelSeries Sonar Virtual Audio Device','SteelSeries Sonar - Media')

    def test_generic(self):
        self.assertTrue(ca.usb_btd700('{1}.'+self.physical.lower()))

    def test_intel(self):
        self.assertTrue(ca.usb_btd700(self.proxy,self.physical))

    def test_unrelated_usb_audio(self):
        for physical in ('',self.physical.replace('3542','1038'),
                         self.physical.replace('MI_02','MI_01'),
                         self.physical.replace('PID_3001','PID_30010')):
            self.assertFalse(ca.usb_btd700(self.proxy,physical))
        self.assertFalse(ca.usb_btd700(self.physical,'USB\\OTHER'))

    def test_registry_resolution(self):
        def value(key,item):
            n=int(item.rsplit(',',1)[1])
            if item.startswith('{a45c'):return 'Headset Earphone',1
            return reg[n],1
        reg={2:self.proxy,39:self.physical,6:'Intel Smart Sound Technology for USB Audio'}
        with patch.object(ca.winreg,'OpenKey'),patch.object(ca.winreg,'QueryValueEx',side_effect=value):
            self.assertEqual(ca.name('fake')[0],'BTD 700')
            reg[39]=self.physical.replace('3542','1038')
            self.assertEqual(ca.name('fake')[0],reg[6])
            reg[6]='BTD 700'
            self.assertNotEqual(ca.name('fake')[0],'BTD 700')

    def route(self,btd,secondary,info=None):
        with patch.object(ca,'getid',return_value='fake'),patch.object(ca,'name',return_value=info or self.media), \
             patch.object(ca,'_active_sources',side_effect=[btd,secondary]):
            return ca.spotify_route(1,[1,2])

    def test_direct_priority(self):
        self.assertEqual(self.route((True,True),(True,True)),'SPOTIFY')

    def test_sonar_media(self):
        self.assertEqual(self.route((True,False),(True,True)),'SONAR')

    def test_not_active(self):
        self.assertEqual(self.route((False,False),(True,True)),'OTHER')
        self.assertEqual(self.route((True,False),(True,False)),'OTHER')

    def test_other_output(self):
        gaming=(self.media[0],'SteelSeries Sonar - Gaming')
        self.assertEqual(self.route((True,False),(True,True),gaming),'OTHER')

    def test_missing_source(self):
        self.assertEqual(self.route(ImportError(),(True,True)),'UNKNOWN')
        self.assertEqual(self.route((True,False),OSError()),'UNKNOWN')

    def test_sst_meter_unavailable(self):
        with patch.object(ca,'api',side_effect=OSError('0x80070490')):
            self.assertEqual(ca._endpoint_level(1,'no meter',3),'n/a')


if __name__=='__main__':
    unittest.main()
