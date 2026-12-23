"""No UAC, microphone, real Skydive or persistent files during regression tests."""
import unittest
from threading import Event
from unittest.mock import Mock, patch
import windows_host as host
import voice_bridge
from control import Controller

class BridgeTests(unittest.TestCase):
    def simulate(self,confirmed=lambda:True,recording=False,modal=False,normal=False,verify=lambda pid:True):
        stop=Event()
        bridge=Mock()
        target=Mock(pid=66)
        target.is_running.return_value=True
        ops=[]
        def send(op,p,cancel,allowed):
            self.assertIs(p,target)
            ops.append(op)
            if op==4:
                return 22 if modal else 41
            if op==3 or normal:
                target.is_running.return_value=False
            return 0
        bridge.call.side_effect=send
        with patch.object(host,'_bridge',bridge),patch.object(host,'unlocked',return_value=True), \
             patch.object(host,'top_windows',return_value=[52]),patch.object(host,'legitimate',return_value=True), \
             patch.object(host,'recording',return_value=recording),patch.object(host.time,'monotonic',side_effect=range(0,40,6)):
            result=host.close_owned(target,confirmed,stop,verify)
        return ops,result

    def test_transient_broker_before_ui(self):
        stub=Mock(pid=12)
        ui=Mock(pid=13)
        ui.create_time.return_value=11
        for seen in ([[stub],[],[ui],[ui]],[[stub,ui],[stub,ui]]):
            with patch.object(host,'_open_registered',return_value=True),patch.object(host,'unlocked',return_value=True), \
                 patch.object(host,'top_windows',side_effect=lambda p:[1] if p is ui else []), \
                 patch.object(host,'input_stamp',return_value=17),patch.object(host,'mic_in_use',return_value=False), \
                 patch.object(host,'package_parent',return_value=True),patch.object(host,'session_id',return_value=1), \
                 patch.object(host.psutil,'pids',return_value=[]),patch.object(host.time,'time',return_value=10), \
                 patch.object(host,'legitimate',return_value=True),patch.object(host,'process_list',side_effect=[[]]+seen):
                self.assertIs(host.start(Event(),Mock()),ui)
        stub.exe.assert_not_called()

    def test_normal_exit_no_forced_exit(self):
        self.assertEqual(self.simulate(normal=True),([4,2],True))

    def test_only_remaining_process(self):
        self.assertEqual(self.simulate(),([4,2,3],True))

    def test_no_ownership_no_force(self):
        self.assertEqual(self.simulate(verify=None),([4,2],False))

    def test_modal_block(self):
        self.assertEqual(self.simulate(modal=True),([4],False))

    def test_no_forced_exit_on_mic_activity_or_unknown(self):
        for state in (True,None):
            self.assertEqual(self.simulate(recording=state),([4,2],False))

    def test_new_task_after_close(self):
        self.assertEqual(self.simulate(Mock(side_effect=[True,True,False])),([4,2],False))

    def test_no_approval_on_modified_binary(self):
        with patch.object(voice_bridge,'EXPECTED','changed'),patch.object(voice_bridge.S,'ShellExecuteExW') as launch:
            with self.assertRaises(RuntimeError):
                voice_bridge.Bridge(Event())
            launch.assert_not_called()

    def test_one_approval_per_listening_session(self):
        ctrl=Controller()
        ctrl.models=Mock()
        with patch('control.Store'),patch('control.Audio'),patch('control.trace'),patch.object(host,'owner'), \
             patch.object(host,'process_list',return_value=[]),patch.object(ctrl,'listen') as listen, \
             patch('voice_bridge.Bridge') as bridge,patch.object(ctrl.cancel,'wait',return_value=False):
            ctrl.run('live')
            bridge.assert_called_once_with(ctrl.cancel)
            listen.assert_called_once()
            bridge.return_value.close.assert_called_once()
            self.assertIsNone(host._bridge)

    def test_cancelled_windows_approval(self):
        e=OSError()
        e.winerror=1223
        with patch('voice_bridge.Bridge',side_effect=e) as launch:
            with self.assertRaises(host.LaunchError):
                host.prepare_voice(Event())
            launch.assert_called_once()
            self.assertIsNone(host._bridge)
