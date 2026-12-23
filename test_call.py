import json
from dataclasses import replace
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch, Mock
from threading import Event
import numpy as np
import soundfile as sf

from task_watch import Store, Guard, Snapshot
from listener import Models, verify, norm, Followup, Audio
import windows_host as win

BASE = Snapshot(5,5,'done','success',100,False)
DONE = Snapshot(6,6,'done','success',110,False)


class TestTasks(unittest.TestCase):
    def setUp(self):
        self.g = Guard(BASE,start=105)

    def test_old_success_not_reused(self):
        for i in range(31):
            self.assertFalse(self.g.observe(BASE,i/10))

    def test_new_fast_success_and_exact_deadline(self):
        for i in range(100):
            self.assertFalse(self.g.observe(DONE,i/100))
        self.assertTrue(self.g.observe(DONE,1.0))

    def test_human_followup_retires_previous(self):
        for i in range(27):
            self.assertFalse(self.g.observe(DONE,i/10, mine=i==9))
        new=replace(DONE,task=8,newest=8,changed=200)
        for i in range(30,40):
            self.assertFalse(self.g.observe(new,i/10))
        self.assertTrue(self.g.observe(new,4.0))

    def test_changed_timestamp_cannot_reuse_retired_task(self):
        self.g.observe(DONE,0,mine=True)
        for i in range(1,25):
            self.assertFalse(self.g.observe(replace(DONE,changed=200),i/10))

    def test_unknown_newer_task_blocks_old_success(self):
        for i in range(30):
            self.assertFalse(self.g.observe(replace(DONE,newest=7),i/10))

    def test_noise_does_not_reset(self):
        for i in range(18):
            go=self.g.observe(DONE,i/10,candidate=True)
        self.assertTrue(go)

    def test_late_onset(self):
        for i in range(28):
            self.assertFalse(self.g.observe(DONE,i/10,candidate=i>=9,mine=i==14))

    def test_pause_blocked_unknown(self):
        for item in (None,replace(DONE,reason="paused"),replace(DONE,status="waiting"),
                     replace(DONE,blocked=True),replace(DONE,reason=""),replace(DONE,changed=93)):
            for i in range(30):
                self.assertFalse(self.g.observe(item,i/10))

    def test_sleep_gap(self):
        self.g.observe(DONE,0)
        self.assertFalse(self.g.observe(DONE,3))

    def test_last_check(self):
        self.g.observe(DONE,0)
        self.assertTrue(self.g.confirm(DONE))
        self.assertFalse(self.g.confirm(replace(DONE,blocked=True)))
        self.assertFalse(self.g.confirm(replace(DONE,changed=115)))
        self.assertFalse(self.g.confirm(replace(DONE,newest=9)))

    def test_observed_voice_end_only(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'primary.sqlite3'
            conn=sqlite3.connect(path,isolation_level=None)
            conn.executescript("create table tasks(id integer,record blob);create table pending(id int);")
            store=Store(path)
            try:
                def save(i,state,source="spoken_summary",reason=None,stop=110):
                    row=dict(state=state,source=source,reason=reason,changed=110,hidden=True,
                             activated=105,deactivated=stop)
                    conn.execute("delete from tasks")
                    conn.execute("insert into tasks values (?,?)",(i,json.dumps(row).encode()))
                    return store.read(force=True)
                self.assertFalse(save(1,"done").finished)
                self.assertFalse(save(2,"active").finished)
                self.assertFalse(save(2,"done",reason="paused").finished)
                self.assertFalse(save(2,"done",source="typed").finished)
                self.assertFalse(save(2,"done",stop=None).finished)
                self.assertFalse(save(3,"done").finished)
                self.assertFalse(save(4,"active").finished)
                conn.execute("insert into pending values (1)")
                self.assertFalse(save(4,"done").finished)
                conn.execute("delete from pending")
                snap=save(4,"done")
                self.assertTrue(snap.finished)
                self.assertFalse(snap.success)
                self.assertTrue(store.read(force=True).spoken_end)
            finally:
                store.close()
                conn.close()

    def test_voice_summary_closed_with_active_task(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'primary.sqlite3'
            conn=sqlite3.connect(path,isolation_level=None)
            conn.executescript("create table tasks(id integer primary key,record blob);create table pending(id int);")
            store=Store(path)
            try:
                def save(i,state,start,end):
                    row=dict(state=state,source="spoken_summary",changed=110,hidden=True,
                             activated=start,deactivated=end)
                    conn.execute("insert or replace into tasks values (?,?)",(i,json.dumps(row).encode()))
                save(45,"active",105,None)
                store.read()
                save(46,"queued",None,None)
                self.assertFalse(store.read().finished)
                # Simulate a first poll that sees the already queued summary.
                store.close()
                store=Store(path)
                self.assertFalse(store.read().finished)
                save(45,"done",105,110)
                save(46,"done",109,109)
                self.assertFalse(store.read().finished)
                save(46,"done",109,110)
                self.assertTrue(store.read().finished)
                save(46,"done",110,110)
                self.assertTrue(store.read().finished)
                self.assertTrue(store.read(force=True).finished)
                conn.execute("insert into pending values (1)")
                self.assertFalse(store.read().finished)
            finally:
                store.close()
                conn.close()

    def test_real_sql_format(self):
        with tempfile.TemporaryDirectory() as folder:
            f=Path(folder)/'primary.sqlite3'
            c=sqlite3.connect(f,isolation_level=None)
            c.executescript("pragma journal_mode=wal; create table tasks(id integer,record blob);create table pending(id int);")
            st=Store(f)
            try:
                self.assertFalse(st.read().success)
                def add(i,status,reason,hidden):
                    blob=json.dumps(dict(state=status,reason=reason,changed=110,hidden=hidden)).encode()
                    c.execute('insert into tasks values (?,?)',(i,blob))
                add(6,'done','success',False)
                add(7,'done',None,True)
                self.assertEqual(st.read(),replace(DONE,newest=7))
                self.assertFalse(st.read().finished)
                c.execute("insert into pending values (1)")
                self.assertFalse(st.read().success)
                c.execute("delete from pending")
                add(8,'active',None,True)
                self.assertFalse(st.read().success)
                with self.assertRaises(sqlite3.OperationalError):
                    st.conn.execute('delete from tasks')
            finally:
                st.close()
                c.close()


class TestHost(unittest.TestCase):
    def test_profile_temp_cleanup(self):
        with tempfile.TemporaryDirectory() as folder:
            base=Path(folder)
            with patch.object(win,'LOCATION',base),patch.object(win,'PROFILE',base/'test.bin'):
                win.save_owner(np.ones(192,dtype='float32'))
                with patch.object(Path,'replace',side_effect=PermissionError):
                    with self.assertRaises(PermissionError):
                        win.save_owner(np.ones(192,dtype='float32'))
                self.assertFalse((base/'test.new').exists())
                (base/'test.new').write_bytes(b'temp')
                win.clear_profile()
                self.assertEqual(list(base.iterdir()),[])

    def test_active_audio_not_toggled(self):
        with patch.object(win,'legitimate',return_value=True),patch.object(win,'unlocked',return_value=True),patch.object(win,'recording',return_value=True),patch.object(win,'button_request') as call:
            self.assertEqual(win.enable_voice(Mock(pid=3),Event()),'이미 연결됨')
            call.assert_not_called()

    @patch.object(win,'input_stamp',return_value=901)
    @patch.object(win,'package_parent',return_value=True)
    def test_new_instance(self,parent,stamps):
        p=Mock(pid=72)
        p.create_time.return_value=11
        stop=Event()
        with patch.object(win.os,'startfile') as run,patch.object(win.subprocess,'Popen') as other,patch.object(win,'mic_in_use',return_value=False),patch.object(win,'process_list',side_effect=[[],[p],[p]]),patch.object(win,'legitimate',return_value=True),patch.object(win,'unlocked',return_value=True),patch.object(win,'top_windows',return_value=[1]),patch.object(win.psutil,'pids',return_value=[71]),patch.object(win,'session_id',return_value=1),patch.object(win.time,'time',return_value=10):
            self.assertIs(win.start(stop,Mock()),p)
            run.assert_called_once_with(win.SHELL_ID)
            other.assert_not_called()

    def test_740_shell_fallback(self):
        exc=OSError()
        exc.winerror=740
        with patch.object(win.os,'startfile',side_effect=exc),patch.object(win,'process_list',return_value=[]),patch.object(win,'unlocked',return_value=True),patch.object(win.subprocess,'Popen') as launch:
            self.assertTrue(win._open_registered(Event(),Mock()))
            path, target=launch.call_args.args[0]
            self.assertEqual(Path(path).name,'explorer.exe')
            self.assertEqual(target,win.SHELL_ID)

    def test_no_retry_after_opt_out(self):
        for n in (5,1223):
            exc=OSError()
            exc.winerror=n
            with patch.object(win.os,'startfile',side_effect=exc),patch.object(win.subprocess,'Popen') as launch:
                with self.assertRaises(win.LaunchError):
                    win._open_registered(Event(),Mock())
                launch.assert_not_called()

    @patch.object(win,'input_stamp',return_value=901)
    @patch.object(win,'package_parent',return_value=True)
    def test_740_through_window_detection(self,parent,stamps):
        proc=Mock(pid=72)
        proc.create_time.return_value=11
        exc=OSError()
        exc.winerror=740
        with patch.object(win.os,'startfile',side_effect=exc),patch.object(win.subprocess,'Popen') as run,patch.object(win,'mic_in_use',return_value=False),patch.object(win,'process_list',side_effect=[[],[],[proc],[proc]]),patch.object(win,'legitimate',return_value=True),patch.object(win,'unlocked',return_value=True),patch.object(win,'top_windows',return_value=[1]),patch.object(win.psutil,'pids',return_value=[71]),patch.object(win,'session_id',return_value=1),patch.object(win.time,'time',return_value=10):
            self.assertIs(win.start(Event(),Mock()),proc)
            run.assert_called_once_with([str(Path(win.os.environ['WINDIR'])/'explorer.exe'),win.SHELL_ID],creationflags=win.subprocess.CREATE_NO_WINDOW)

    @patch.object(win.subprocess,'Popen')
    def test_competing_user_launch_or_wrong_package(self,popen):
        p=Mock(pid=72)
        p.create_time.return_value=11
        for stamps,parent in [([901,902],True),([901,901,902],True),([901,901,901],False),([901,901,901,902],True)]:
            with patch.object(win,'input_stamp',side_effect=stamps),patch.object(win,'top_windows',return_value=[1]),patch.object(win,'package_parent',return_value=parent),patch.object(win.os,'startfile') as opening,patch.object(win,'mic_in_use',return_value=False),patch.object(win,'process_list',side_effect=[[],[p],[p]]),patch.object(win,'legitimate',return_value=True),patch.object(win,'unlocked',return_value=True),patch.object(win.psutil,'pids',return_value=[71]),patch.object(win,'session_id',return_value=1),patch.object(win.time,'time',return_value=10):
                with self.assertRaises(RuntimeError):
                    win.start(Event(),Mock())
                if len(stamps)==2:
                    opening.assert_not_called()
        popen.assert_not_called()

    @patch.object(win,'input_stamp',return_value=901)
    @patch.object(win,'package_parent',return_value=True)
    def test_shell_cannot_adopt_unrelated_windows(self,parent,stamps):
        p=Mock(pid=70)
        p.create_time.return_value=11
        for ids,seen in [([70],[[p]]),([],[[p,p]]),([],[[p],[]]),([],[[p],[Mock(pid=71,create_time=Mock(return_value=11))]])]:
            with patch.object(win.os,'startfile'),patch.object(win,'mic_in_use',return_value=False),patch.object(win,'process_list',side_effect=[[]]+seen),patch.object(win,'legitimate',return_value=True),patch.object(win,'unlocked',return_value=True),patch.object(win,'top_windows',return_value=[1]),patch.object(win.psutil,'pids',return_value=ids),patch.object(win,'session_id',return_value=1),patch.object(win.time,'time',return_value=10):
                with self.assertRaises(RuntimeError):
                    win.start(Event(),Mock())

    def test_cancel_during_confirm(self):
        p=Mock(pid=91)
        stop=Event()
        def confirm():
            stop.set()
            return True
        with patch.object(win,'legitimate',return_value=True),patch.object(win,'unlocked',return_value=True),patch.object(win,'top_windows',return_value=[15]),patch.object(win,'pid',return_value=91),patch.object(win,'USER') as user:
            self.assertFalse(win.close_owned(p,confirm,stop))
            user.PostMessageW.assert_not_called()

    def test_no_key_after_possible_invocation_or_error(self):
        with patch.object(win,'recording',return_value=False),patch.object(win,'unlocked',return_value=True),patch.object(win,'legitimate',return_value=True),patch.object(win,'mic_in_use',return_value=False),patch.object(win,'button_request') as request,patch.object(win.USER,'SendInput') as fallback:
            for code in [0,10,20,21,22,23,24,25,30,31,32,33]:
                request.return_value=code
                win.enable_voice(Mock(pid=88),Event())
            fallback.assert_not_called()

    def test_stopped_before_start(self):
        stop=Event()
        stop.set()
        with patch.object(win.os,'startfile') as run:
            self.assertIsNone(win.start(stop,Mock()))
            run.assert_not_called()

    def test_onset_at_boundary(self):
        a=Audio()
        a.voices.append(True)
        self.assertEqual(Followup().update(3,a,None,None),(False,True))

    def test_preexisting(self):
        with patch.object(win,'process_list',return_value=[Mock()]),patch.object(win,'mic_in_use',return_value=False),patch.object(win,'unlocked',return_value=True),patch.object(win.os,'startfile') as launch,patch.object(win.subprocess,'Popen') as proc:
            with self.assertRaisesRegex(win.LaunchError, '이미 열린'):
                win.start(Event(),lambda *args:None)
            launch.assert_not_called()
            proc.assert_not_called()

    def test_impostor(self):
        p=Mock()
        p.exe.return_value=r'C:\Other\Skydive.exe'
        self.assertFalse(win.close_owned(p,lambda:True,Event()))

    def test_close_late_work_and_success(self):
        p=Mock(pid=91)
        with patch.object(win,'legitimate',return_value=True),patch.object(win,'unlocked',return_value=True),patch.object(win,'top_windows',return_value=[15]),patch.object(win,'pid',return_value=91),patch.object(win,'USER') as user:
            self.assertFalse(win.close_owned(p,lambda:False,Event()))
            user.PostMessageW.assert_not_called()
            self.assertTrue(win.close_owned(p,lambda:True,Event()))
            user.PostMessageW.assert_called_once_with(15,16,0,0)
            p.wait.assert_called_once()
