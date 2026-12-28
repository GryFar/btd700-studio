"""Offline tests. Never call native route mutation functions."""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
import spotify_output as so


class Process:
    pid=303
    def name(self): return 'Spotify.exe'
    def is_running(self): return True


class Store:
    """In-memory stand-in for both persisted render roles."""
    def __init__(self):
        self.values={0:'old_console',1:''}
        self.writes=[]

    def get(self,pid,role):
        assert pid==303 and role in (0,1)
        return self.values[role]

    def set(self,pid,role,value):
        assert pid==303 and role in (0,1)
        self.writes.append((role,value))
        self.values[role]=value


class TestOutput(unittest.TestCase):
    def setUp(self):
        self.proc=Process()
        self.store=Store()
        self.devices={'DIRECT':['adapter'],'SONAR':['media']}

    def call(self,mode):
        return so.apply(self.store,self.proc,self.devices,mode)

    def test_status_only(self):
        self.assertEqual(self.call('STATUS'),'MIXED MEDIA_DEFAULT CONSOLE_OTHER')
        for key,value in [('DEFAULT',''),('DIRECT','Adapter'),('SONAR','MEDIA'),('OTHER','unused')]:
            self.store.values={0:value,1:value}
            self.assertEqual(self.call('STATUS'),key)
        self.assertFalse(self.store.writes)

    def test_success_and_noop(self):
        for key,target in [('DIRECT','adapter'),('SONAR','media')]:
            self.store.writes.clear()
            self.assertEqual(self.call(key),key)
            self.assertEqual(self.call(key),key)
            self.assertEqual(self.store.writes,[(1,target),(0,target)])

    def test_failed_second_role_restores_both(self):
        original=self.store.values.copy()
        mutate=self.store.set
        def fail(pid,role,value):
            mutate(pid,role,value)
            if role==0 and value=='adapter':
                raise so.RouteError('DEVICE')
        self.store.set=fail
        with self.assertRaisesRegex(so.RouteError,'RESTORED_DEVICE'):
            self.call('DIRECT')
        self.assertEqual(self.store.values,original)

    def test_readback_failure_restores_both(self):
        original=self.store.values.copy()
        mutate=self.store.set
        def ignore(pid,role,value):
            if role==1 and value=='media':return
            mutate(pid,role,value)
        self.store.set=ignore
        with self.assertRaisesRegex(so.RouteError,'RESTORED_VERIFY'):
            self.call('SONAR')
        self.assertEqual(self.store.values,original)

    def test_denied_write_does_not_touch_original(self):
        original=self.store.values.copy()
        def fail(*args):raise so.RouteError('NATIVE')
        self.store.set=fail
        with self.assertRaisesRegex(so.RouteError,'RESTORED_NATIVE'):
            self.call('DIRECT')
        self.assertEqual(self.store.values,original)

    def test_failed_rollback_reported(self):
        mutate=self.store.set
        def fail(pid,role,value):
            if value=='adapter':mutate(pid,role,value)
            raise so.RouteError('NATIVE')
        self.store.set=fail
        with self.assertRaisesRegex(so.RouteError,'ROLLBACK_FAILED'):
            self.call('DIRECT')

    def test_no_write_on_ambiguous_or_absent(self):
        for ids in ([],['x','y']):
            self.devices['DIRECT']=ids
            with self.assertRaises(so.RouteError):
                self.call('DIRECT')
        self.assertFalse(self.store.writes)

    def test_wrong_process(self):
        self.proc.name=lambda:'different.exe'
        with self.assertRaises(so.RouteError):
            self.call('SONAR')
        self.assertFalse(self.store.writes)

    def test_exited_process(self):
        self.proc.is_running=lambda:False
        with self.assertRaises(so.RouteError):
            self.call('DIRECT')
        self.assertFalse(self.store.writes)

    def test_exact_targets_only(self):
        names={'1':('BTD 700','Headset Earphone'),
               '2':('SteelSeries Sonar Virtual Audio Device','SteelSeries Sonar - Media'),
               '3':('SteelSeries Sonar Virtual Audio Device','SteelSeries Sonar - Gaming'),
               '4':('BTD 700 (unverified)','Headset Earphone')}
        with patch.object(so.ca,'getid',side_effect=str),patch.object(so.ca,'name',side_effect=names.__getitem__):
            out=so.targets([1,2,3,4])
        self.assertEqual(out,{'DIRECT':[so.PREFIX+'1'+so.RENDER],'SONAR':[so.PREFIX+'2'+so.RENDER]})

    def test_reject_mixed_command(self):
        with patch('builtins.print'),patch.object(so.ca,'endpoints') as en:
            self.assertEqual(so.main(['--status','--direct']),2)
            en.assert_not_called()


if __name__=='__main__':
    unittest.main()
