"""Taskbar mode regression tests. No real app, accounts, or microphone."""
from unittest import TestCase
from unittest.mock import patch,Mock
from threading import Event
import standby as st
import windows_host as win

class TestStandby(TestCase):
    def setUp(self):
        self.idle=st.Standby()
        self.cancel=Event()
        self.proc=Mock(pid=87)
        self.proc.is_running.return_value=True
        self.db=Mock()
        self.db.read.return_value.blocked=False
        for p in [patch.object(st,'Store',return_value=self.db),patch.object(st,'trusted',return_value=True),
                  patch.object(win,'process_list',return_value=[self.proc]),
                  patch.object(win,'mic_in_use',return_value=False)]:
            p.start()
            self.addCleanup(p.stop)

    def test_guard_checks(self):
        for bar,active in [(False,False),(True,True),(True,None)]:
            with patch.object(st,'only_taskbar',return_value=bar),patch.object(win,'recording',return_value=active):
                with self.assertRaises(RuntimeError):
                    self.idle.attach([self.proc])

    def test_pending_or_multiple(self):
        self.db.read.return_value.blocked=True
        with patch.object(st,'quiet',return_value=True):
            for items in [[self.proc],[self.proc,self.proc]]:
                with self.assertRaises(RuntimeError):
                    self.idle.attach(items)

    def test_reactivate_only_same_pid(self):
        with patch.object(st,'quiet',return_value=True),patch.object(win,'idle_action',return_value=0) as act, patch.object(win,'_open_registered',return_value=True) as launch, patch.object(win,'top_windows',return_value=[10]), patch.object(win.USER,'IsIconic',return_value=False):
            self.idle.attach([self.proc])
            self.assertIs(self.idle.take(self.cancel),self.proc)
            act.assert_called_once_with(6,self.proc,self.cancel)
            launch.assert_called_once()
            self.assertIsNone(self.idle.proc)

    def test_no_reopen_on_race(self):
        with patch.object(st,'quiet',side_effect=[True,True,False]),patch.object(win,'idle_action',return_value=0),patch.object(win,'_open_registered') as launch:
            self.idle.attach([self.proc])
            with self.assertRaises(RuntimeError):
                self.idle.take(self.cancel)
            launch.assert_not_called()

    def test_no_follow_replacement(self):
        with patch.object(st,'quiet',return_value=True),patch.object(win,'idle_action',return_value=0),patch.object(win,'_open_registered',return_value=True) as launch,patch.object(st,'trusted',return_value=False):
            self.idle.attach([self.proc])
            with self.assertRaises(RuntimeError):
                self.idle.take(self.cancel)
            launch.assert_called_once()
            self.assertIsNone(self.idle.proc)

    def test_no_change_after_user_takes_over(self):
        with patch.object(st,'quiet',return_value=True),patch.object(win,'idle_action') as act:
            self.idle.attach([self.proc])
            self.db.read.return_value=Mock()
            with self.assertRaises(RuntimeError):
                self.idle.take(self.cancel)
            act.assert_not_called()

    def test_park_only_after_mic_stops(self):
        with patch.object(st,'quiet',side_effect=[False,True,True,True,True]),patch.object(win,'idle_action',return_value=0) as act:
            self.assertTrue(self.idle.park(self.proc,lambda:True,self.cancel))
            act.assert_called_once_with(5,self.proc,self.cancel)
            self.assertIs(self.proc,self.idle.proc)

    def test_new_work_veto(self):
        with patch.object(win,'idle_action') as act:
            self.assertFalse(self.idle.park(self.proc,lambda:False,self.cancel))
            act.assert_not_called()

    def test_manual_pause_no_action(self):
        s=Mock(blocked=False,reason="paused",finished=False)
        with patch.object(st,'only_taskbar',return_value=True),patch.object(st,'quiet',return_value=True),patch.object(win,'idle_action') as act:
            self.assertFalse(self.idle.manually_parked(self.proc,1,s))
            self.assertTrue(self.idle.manually_parked(self.proc,1.7,s))
            self.assertIs(self.idle.proc,self.proc)
            act.assert_not_called()

    def test_manual_hide_must_be_stable(self):
        s=Mock(blocked=False)
        with patch.object(st,'only_taskbar',return_value=True),patch.object(st,'quiet',return_value=True) as check:
            for now,item,quiet in [(0,s,True),(.7,None,True),(1,s,True),(2,Mock(blocked=True),True),(3,s,True),(4,s,False),(5,s,True),(5.3,s,True)]:
                check.return_value=quiet
                self.assertFalse(self.idle.manually_parked(self.proc,now,item))
            self.assertIsNone(self.idle.proc)

    def test_manual_reopen_recovers(self):
        with patch.object(st,'quiet',return_value=True) as check,patch.object(st,'only_taskbar',return_value=True),patch.object(win,'idle_action') as act:
            self.idle.attach([self.proc])
            check.return_value=False
            t=self.idle.next_check
            self.assertIsNone(self.idle.poll(t))
            self.assertIsNone(self.idle.poll(t+.2))
            with self.assertRaises(RuntimeError):
                self.idle.take(self.cancel)
            check.return_value=True
            self.assertIsNone(self.idle.poll(t+1))
            self.assertTrue(self.idle.poll(t+2))
            self.assertFalse(self.idle.paused)
            act.assert_not_called()

    def test_manual_reopen_blocks_new_work(self):
        with patch.object(st,'quiet',return_value=True),patch.object(st,'only_taskbar',return_value=True):
            self.idle.attach([self.proc])
            self.db.read.return_value=Mock(blocked=True)
            self.assertIsNone(self.idle.poll(self.idle.next_check))
            self.assertIsNone(self.idle.poll(self.idle.next_check+3))
            self.proc.is_running.return_value=False
            self.assertFalse(self.idle.poll(self.idle.next_check+4))
            self.assertIsNone(self.idle.proc)

    def test_passive_delayed_exit(self):
        from control import Controller
        ctrl=Controller()
        self.proc.is_running.side_effect=[True,True,False]
        with patch.object(win,'close_owned') as close:
            self.assertTrue(ctrl.await_exit(self.proc))
            ctrl.cancel.set()
            self.assertFalse(ctrl.await_exit(self.proc))
            close.assert_not_called()
