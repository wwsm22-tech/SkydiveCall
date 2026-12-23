"""Client and sign-in tests. No real mic, production registry key or voice data."""
import sys
import tempfile
from pathlib import Path
import time
import unittest
import tkinter as tk
import uuid,winreg
from unittest.mock import Mock,patch
import numpy as np
import client_ui as ui
from call_app import App
from control import Controller
import wake_slots as slots
from design import View,Page
from task_watch import Guard,Snapshot
import login_start
import windows_host as host

class Preferences(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp=Path(tmp.name)
        for obj,key,value in [(host,'LOCATION',self.tmp),(host,'PROFILE',self.tmp/'owner.bin'),(ui,'DELAY',self.tmp/'seconds'),(ui,'PREF',self.tmp/'style')]:
            ch=patch.object(obj,key,value)
            ch.start()
            self.addCleanup(ch.stop)
    def test_timer_preferences(self):
        self.assertEqual(ui.read_delay(),1)
        for value in ('0','-1','NaN','infinity','1.22','abc',''):
            with self.assertRaises(ValueError):ui.seconds(value)
        for value in (0.5,1,2.5,5,30):
            ui.DELAY.write_text(str(value))
            self.assertEqual(ui.read_delay(),value)
    def test_custom_deadline(self):
        for seconds in (.5,1,2.5,5,30):
            guard=Guard(Snapshot(1,1,'done','success',5,False),start=6,delay=seconds)
            done=Snapshot(2,2,'done','success',7,False)
            for k in range(int(10*seconds)):
                self.assertFalse(guard.observe(done,k/10))
            self.assertTrue(guard.observe(done,seconds))
    def test_run_isolated(self):
        # A temporary *non-startup* registry path only.
        name='Software\\SkydiveCallKR-Test-'+uuid.uuid4().hex
        with patch.object(login_start,'RUN',name),patch.object(sys,'frozen',True,create=True),patch.object(sys,'executable',str(self.tmp/'한 글'/'SkydiveCall.exe')):
            self.assertFalse(login_start.enabled())
            try:
                login_start.set_enabled(True)
                self.assertTrue(login_start.enabled())
                self.assertEqual(login_start.read()[0],'"'+sys.executable+'" --login')
                login_start.set_enabled(False)
                self.assertFalse(login_start.enabled())
                with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,name,0,winreg.KEY_SET_VALUE) as key:
                    winreg.SetValueEx(key,login_start.NAME,0,winreg.REG_SZ,'foreign')
                with self.assertRaises(ValueError):login_start.set_enabled(False)
                self.assertEqual(login_start.read()[0],'foreign')
            finally:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER,name)
    def test_desktop_events(self):
        r=tk.Tk();r.withdraw()
        self.addCleanup(r.destroy)
        with patch('client_ui.login_start.enabled',return_value=False),patch('call_app.devices_ready',return_value=True):
            a=App(r)
            self.assertEqual(a.theme,1)
            a.action('mode1')
            self.assertTrue(a.taskbar.get())
            a.set_delay(2.5)
            self.assertEqual(ui.read_delay(),2.5)
            with patch('client_ui.messagebox.askyesno',return_value=False),patch('client_ui.login_start.set_enabled') as change:
                a.toggle_login();change.assert_not_called()
            with patch.object(a,'begin') as begin:
                a.on_login()
                begin.assert_not_called()
                a.known=True
                a.on_login()
                begin.assert_not_called()
                with patch('voice_bridge.installed',return_value=True):
                    a.on_login()
                    begin.assert_called_once_with('live')
            for n in range(5):
                a.change(n)
                self.assertIn('timer',a.page.hit)
                self.assertEqual(ui.preference(),n)
            a.mode=(2,'테스트')
            a.logic.cancel.clear()
            a.paint()
            self.assertNotIn('finish',a.page.hit)
            a.logic.accepted=6
            a.paint()
            a.action('finish')
            self.assertTrue(a.logic.finish.is_set())
            self.assertEqual(a.logic.save_count,6)
    def test_themes(self):
        for i in range(5):
            for count in [0,1,7]:
                a=Page(View(theme=i,training='다이브',accepted=count)).render()
                self.assertEqual('finish' in a.hit,bool(count))
                self.assertFalse(a.overflow,a.overflow)
                self.assertNotIn('direct',a.hit)
            b=Page(View(theme=i)).render()
            self.assertFalse(b.overflow,b.overflow)
            for k in ['direct','timer','stop','mode0','mode1','auto','more','slot0','slot1','slot2']:
                x,y,w,h=b.hit[k]
                self.assertTrue(x>=0 and y>=0 and x+w<=b.w and y+h<=b.h)
    def test_variable_enroll(self):
        for n in (1,2,3,5,8,19):
            self.simulate(n)
            self.assertEqual(len(slots.read(0)[1]),n)
            self.assertTrue(np.isfinite(slots.Personal().limits[0]))
    def test_cancel_preserves_old(self):
        self.simulate(3)
        old=slots.path(0).read_bytes()
        self.simulate(7,cancel=True)
        self.assertEqual(old,slots.path(0).read_bytes())
    def simulate(self,n,cancel=False):
        ctrl=Controller()
        ctrl.models=Mock()
        ctrl.models.embedding.return_value=np.ones(192)/np.sqrt(192)
        a=Mock()
        a.samples.return_value=np.ones(8000,dtype=np.float32)
        frames=iter(([True]*12+[False]*9)*n)
        def frame():
            a.voices=[next(frames)]
            return 1
        a.frame.side_effect=frame
        def info(title,detail):
            if ctrl.accepted==n:
                if cancel:ctrl.cancel.set()
                else:ctrl.finish_enrollment()
        ctrl.info=info
        with patch.object(ctrl.cancel,'wait',side_effect=lambda t:ctrl.cancel.is_set()),patch.object(slots,'features',return_value=np.ones((32,24))/np.sqrt(24)),patch.object(slots,'echo_score',return_value=0):
            slots.enroll(ctrl,a,0,'하늘')
    def test_basic_manual_finish(self):
        c=Controller()
        c.models=Mock()
        c.models.keyword.return_value=True
        a=Mock(voices=[True])
        a.frame.return_value=1
        c.finish_enrollment()
        self.assertFalse(c.finish.is_set())
        def info(t,d):
            if c.accepted==7:c.finish_enrollment()
        c.info=info
        with patch.object(c.cancel,'wait',return_value=False),patch('control.verify',return_value=('mine',np.ones(192)/np.sqrt(192))),patch.object(host,'save_owner') as save,patch('control.trace'):
            c.listen('enroll',a,None)
            save.assert_called_once()
            self.assertEqual(c.accepted,7)

