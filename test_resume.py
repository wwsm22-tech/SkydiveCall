"""Recovery and unused-session tests. No real app, microphone, approval or user files."""
import json,sqlite3,tempfile,unittest
from collections import deque
from dataclasses import replace
from pathlib import Path
from threading import Event
from unittest.mock import Mock,patch
import numpy as np
import client_ui as ui
import control
import voice_bridge
import windows_host as win
from control import Controller
from listener import Audio,AudioInterrupted
from task_watch import Guard,Snapshot,Store

BASE=Snapshot(5,5,'done','success',100,False)
DONE=Snapshot(6,6,'done','success',110,False)

class Session(unittest.TestCase):
    """Runs the real monitor on a simulated clock, 50 frames per second."""
    def play(self,snap,*,seconds=200,talk=lambda t:False,echo=False,owner=1.,lost=lambda t:False,
             reopen=True,unlocked=lambda t:True,limit=10.,quick=False,closes=True,typed=lambda t:None,mic=lambda t:True):
        c=Controller(); c.first_wait=limit; c.quick=quick
        clock=[0.]
        a=Mock(); a.level=0; a.voices=deque(maxlen=60); a.devices='test'
        a.samples.return_value=np.random.default_rng(1).normal(0,.1,14400).astype('float32')
        a.reference.return_value=np.zeros(48000,dtype='float32')
        c.models=Mock(); c.models.embedding.return_value=np.array([owner])
        def frame():
            clock[0]+=.02
            if clock[0]>seconds: c.cancel.set()
            if lost(clock[0]): raise AudioInterrupted('gone')
            a.voices.append(talk(clock[0])); return 1
        a.frame.side_effect=frame
        def opening():
            if not reopen or lost(clock[0]): raise OSError('no device')
        a.reopen.side_effect=opening
        def wait(t):
            clock[0]+=t
            if clock[0]>seconds: c.cancel.set()
            return c.cancel.is_set()
        db=Mock(); db.read.side_effect=lambda force=False:snap(clock[0])
        self.closed=[]
        def close(p,confirm,cancel,verify=None):
            self.assertTrue(confirm()); self.closed.append((round(clock[0],1),verify is not None)); return closes
        with patch('control.trace'),patch('time.monotonic',lambda:clock[0]),patch.object(c.cancel,'wait',wait), \
             patch.object(win,'close_owned',side_effect=close),patch.object(win,'unlocked',lambda:unlocked(clock[0])), \
             patch.object(win,'typing_stamp',lambda p:typed(clock[0])),patch.object(win,'recording',lambda p:mic(clock[0])),patch('listener.echo_score',return_value=.9 if echo else 0.), \
             patch.object(c,'await_exit',return_value=False),patch.object(c.idle,'manually_parked',return_value=False), \
             patch.object(c.idle,'park',side_effect=lambda p,ok,x:(self.assertTrue(ok()),self.closed.append((round(clock[0],1),'park')))[0] is None):
            c.monitor(Mock(),db,Guard(BASE,start=100),a,np.array([1.]))
        self.end=clock[0]
        self.kinds=[]
        while not c.messages.empty(): self.kinds.append(c.messages.get()[:2])

    def one_close(self,low,high,forced=False):
        self.assertEqual(len(self.closed),1,self.closed)
        self.assertTrue(low<=self.closed[0][0]<=high,self.closed)
        self.assertEqual(self.closed[0][1],forced)

    def test_unused_closes_after_ten_seconds(self):
        self.play(lambda t:BASE); self.one_close(10,10.3)
    def test_limit_notice_stays_visible(self):
        # Skydive turned its microphone off after one second to show a usage notice.
        self.play(lambda t:BASE,mic=lambda t:t<1); self.one_close(60.5,62)
        self.assertEqual(self.kinds.count(('warn','스카이다이브 확인 필요')),1)
    def test_continue_after_notice(self):
        self.play(lambda t:BASE,mic=lambda t:t<1 or t>30); self.one_close(40,40.6)
        self.assertIn(('state','스카이다이브 연결됨'),self.kinds)
    def test_task_after_notice(self):
        self.play(lambda t:BASE if t<35 else DONE,mic=lambda t:t>30); self.one_close(36,36.3,True)
    def test_short_mic_gap_is_silent(self):
        self.play(lambda t:BASE,mic=lambda t:not 3<t<3.6)
        self.assertNotIn(('warn','스카이다이브 확인 필요'),self.kinds); self.one_close(13,14)
    def test_unknown_mic_state_still_closes(self):
        self.play(lambda t:BASE,mic=lambda t:None); self.one_close(10,10.3)
    def test_longer_wait(self):
        self.play(lambda t:BASE,limit=30.); self.one_close(30,30.3)
    def test_unused_taskbar_mode(self):
        self.play(lambda t:BASE,quick=True); self.one_close(10,10.3,'park')
    def test_long_command_is_not_cut(self):
        self.play(lambda t:BASE,talk=lambda t:2<t<25); self.one_close(34.5,36)
    def test_slow_task_after_speech(self):
        # Real logs show a first task up to 16 seconds after the connection sound.
        self.play(lambda t:BASE if t<16 else replace(DONE,status='active',reason=''),talk=lambda t:1<t<9,seconds=60)
        self.assertEqual(self.closed,[])
    def test_running_task_is_never_unused(self):
        self.play(lambda t:BASE if t<3 else replace(DONE,status='active',reason=''),seconds=120)
        self.assertEqual(self.closed,[])
    def test_pending_question_is_never_unused(self):
        self.play(lambda t:replace(BASE,blocked=True),seconds=60); self.assertEqual(self.closed,[])
    def test_video_sound_does_not_hold(self):
        self.play(lambda t:BASE,talk=lambda t:True,echo=True,owner=0.); self.one_close(10,10.3)
    def test_owner_over_video_holds(self):
        self.play(lambda t:BASE,talk=lambda t:t<20,echo=True); self.one_close(29.5,31)
    def test_other_people_cannot_hold_forever(self):
        self.play(lambda t:BASE,talk=lambda t:True,owner=0.); self.one_close(69,72)
    def test_typing_in_skydive_holds(self):
        self.play(lambda t:BASE,typed=lambda t:int(t) if t<15 else 15); self.one_close(24.5,26)
    def test_refused_close_warns_once(self):
        self.play(lambda t:BASE,closes=False,seconds=60)
        self.assertEqual(len(self.closed),1); self.assertIn(('warn','직접 닫아 주세요'),self.kinds)
    def test_success_timing_unchanged(self):
        self.play(lambda t:BASE if t<3 else DONE); self.one_close(4,4.2,True)
    def test_mic_returns_during_work(self):
        self.play(lambda t:BASE if t<2 else DONE if t>8 else replace(DONE,status='active',reason=''),lost=lambda t:3<t<5)
        self.one_close(9,9.4,True); self.assertIn(('state','마이크 다시 연결됨'),self.kinds)
    def test_mic_never_returns(self):
        self.play(lambda t:BASE if t<2 else DONE if t>8 else replace(DONE,status='active',reason=''),lost=lambda t:t>3,reopen=False)
        self.one_close(9,10.5,True)
    def test_mic_lost_near_deadline_waits(self):
        self.play(lambda t:BASE if t<2 else DONE,lost=lambda t:2.5<t<4); self.assertGreaterEqual(self.closed[0][0],5)
    def test_locked_screen_closes_after_unlock(self):
        self.play(lambda t:BASE if t<2 else DONE,unlocked=lambda t:t>40); self.one_close(41,41.4,True)
        self.assertEqual(self.kinds.count(('state','화면 잠김 · 종료 대기')),1)
    def test_pause_notice(self):
        self.play(lambda t:BASE if t<2 else replace(DONE,reason='paused'),seconds=30)
        self.assertEqual(self.closed,[]); self.assertEqual(self.kinds.count(('notice','작업 일시정지')),1)

class Listening(unittest.TestCase):
    def call(self,errors,ready=True):
        c=Controller(); c.models=Mock(); a=Mock(voices=[False]); a.frame.return_value=1; a.level=0
        runs=[]
        def session(*args):
            runs.append(1)
            if len(runs)<=len(errors): raise errors[len(runs)-1]
            c.cancel.set()
        def frame():
            if c.ready: c.manual.set()
            return 1
        a.frame.side_effect=frame
        with patch('control.trace'),patch.object(c,'note_error'),patch.object(c,'run_session',side_effect=session), \
             patch.object(c.cancel,'wait',side_effect=lambda t:c.cancel.is_set()),patch.object(win,'voice_ready',return_value=ready):
            c.listen('live',a,None)
        return runs,[c.messages.get()[:2] for _ in range(c.messages.qsize())]
    def test_failed_calls_keep_listening(self):
        runs,said=self.call([RuntimeError('input'),win.LaunchError('open'),sqlite3.OperationalError(),OSError()])
        self.assertEqual(len(runs),5); self.assertEqual([k for k,_ in said].count('warn'),4)
    def test_lost_component_still_stops_portable(self):
        with self.assertRaises(RuntimeError): self.call([RuntimeError('pipe')],ready=False)
    def test_reopen_replaces_streams(self):
        a=Audio(); old=Mock(); a.streams=[old]; a.pa=Mock()
        with patch.object(Audio,'__enter__',side_effect=OSError):
            with self.assertRaises(OSError): a.reopen()
        old.close.assert_called_once(); self.assertEqual(a.streams,[]); self.assertIsNone(a.pa)

class History(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory(); self.addCleanup(d.cleanup)
        self.q=sqlite3.connect(Path(d.name)/'p.sqlite3',isolation_level=None)
        self.q.executescript('create table tasks(id integer primary key,record blob);create table pending(id int);')
        self.s=Store(Path(d.name)/'p.sqlite3'); self.addCleanup(self.q.close); self.addCleanup(self.s.close)
    def put(self,i,state,changed,**k):
        row=dict(state=state,changed=changed,hidden=False); row.update(k)
        self.q.execute('insert or replace into tasks values(?,?)',(i,json.dumps(row).encode()))
    def test_leftover_does_not_block(self):
        self.put(1,'active',500); self.put(2,'done',1010,reason='success')
        self.assertFalse(self.s.read().finished)
        self.s.owned_by(1000)
        self.assertTrue(self.s.read().finished)
    def test_live_or_unknown_rows_still_block(self):
        self.s.owned_by(1000); self.put(2,'done',1010,reason='success')
        for changed in (1005,999,None,0):
            self.put(1,'active',changed); self.assertFalse(self.s.read(force=True).finished,changed)
        self.put(1,'active',500); self.assertTrue(self.s.read(force=True).finished)
        self.q.execute('insert into pending values(1)'); self.assertFalse(self.s.read(force=True).finished)
    def test_voice_ending_beside_leftover(self):
        self.put(1,'active',500); self.s.owned_by(1000); self.s.read()
        voice=dict(source='spoken_summary',hidden=True,activated=1002)
        self.put(2,'active',1002,**voice); self.assertFalse(self.s.read(force=True).finished)
        self.put(2,'done',1010,deactivated=1010,**voice); self.assertTrue(self.s.read(force=True).finished)

class Settings(unittest.TestCase):
    def test_wait_only_grows(self):
        with tempfile.TemporaryDirectory() as d,patch.object(ui,'FIRST',Path(d)/'first'):
            self.assertEqual(ui.read_first_wait(),10)
            for v in ('5','9.9','0','-3','abc','nan'):
                with self.assertRaises(ValueError): ui.first_seconds(v)
                ui.FIRST.write_text(v); self.assertEqual(ui.read_first_wait(),10)
            ui.FIRST.write_text('45'); self.assertEqual(ui.read_first_wait(),45)
    def test_only_registered_copy_is_installed(self):
        with tempfile.TemporaryDirectory() as d,patch.object(voice_bridge,'LOCATION',Path(d)), \
             patch.object(voice_bridge.sys,'frozen',True,create=True),patch.object(voice_bridge.sys,'executable',r'C:\A\SkydiveCall.exe'):
            self.assertFalse(voice_bridge.installed())
            for path,ok in ((r'C:\A\SkydiveCall.exe',True),(r'C:\B\SkydiveCall.exe',False)):
                (Path(d)/'host.txt').write_text('user\n'+path+'\nhash\n',encoding='utf-8'); self.assertIs(voice_bridge.installed(),ok)

if __name__=='__main__':unittest.main()
