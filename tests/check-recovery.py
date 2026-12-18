"""No radio required. Exercise the real session loop and private menu status."""
import socket
import time
import unittest
from unittest.mock import patch, Mock

import relay
import tether

ADDRESS = '00:11:22:33:44:55'


class Link:
    def __init__(self, client):
        self.client = client

    def connect(self, address):
        pass

    def __getattr__(self, attr):
        return getattr(self.client, attr)


def wait_for(predicate):
    for _ in range(250):
        if predicate():
            return
        time.sleep(.02)
    raise AssertionError('timeout')


class Recovery(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.allowed = Mock(return_value=True)
        self.connection = relay.Connection(ADDRESS, self.events.append, False, self.allowed)
        self.connection.delays = (.04, .06, .08)
        self.peers = []
        self.deny = False

        def radio():
            client, peer = socket.socketpair()
            self.peers.append(peer)
            peer.sendall(b'D' if self.deny else b'R')
            return Link(client)

        for name, value in (('secure_socket', radio), ('service_port', lambda _: 1), ('PORT', 0)):
            p = patch.object(relay, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.connection.start()

    def tearDown(self):
        self.connection.stop()
        self.assertTrue(self.connection.dead.wait(3))
        for peer in self.peers:
            peer.close()

    def test_loss_then_recovery(self):
        self.peers[0].close()
        wait_for(lambda: len(self.peers) == 2 and not self.connection.retrying)
        self.assertEqual(self.connection.snapshot()['state'], 'bluetooth')
        self.assertIn('Подключение к телефону восстановлено', self.events)
        self.connection.stop()
        self.assertTrue(self.connection.dead.wait(3))
        self.assertEqual(len(self.peers), 2)

    def test_stop_during_retry(self):
        self.connection.delays = (10,)
        self.peers[0].close()
        wait_for(lambda: self.connection.snapshot().get('state') == 'retry' and self.connection.retrying)
        self.connection.stop()
        self.assertTrue(self.connection.dead.wait(1))
        self.allowed.assert_not_called()

    def test_wait_for_resume(self):
        self.connection.prepare_sleep(True)
        self.peers[0].close()
        wait_for(lambda: self.connection.retrying)
        time.sleep(.15)
        self.allowed.assert_not_called()
        self.connection.prepare_sleep(False)
        wait_for(lambda: len(self.peers) == 2 and not self.connection.retrying)

    def test_denial(self):
        self.deny = True
        self.peers[0].close()
        self.assertTrue(self.connection.dead.wait(3))
        self.assertEqual(len(self.peers), 2)

    def test_changed_profile(self):
        self.allowed.return_value = False
        self.peers[0].close()
        self.assertTrue(self.connection.dead.wait(3))
        self.assertEqual(len(self.peers), 1)

    def test_radio_unavailable(self):
        self.allowed.side_effect = RuntimeError('radio off')
        self.peers[0].close()
        self.assertTrue(self.connection.dead.wait(3))
        self.assertEqual(self.allowed.call_count, 3)

    def test_deliberate_networkmanager_stop(self):
        self.connection.session.stop()
        self.assertTrue(self.connection.dead.wait(3))
        self.allowed.assert_not_called()

    def test_sample_expires(self):
        self.connection.session.bt.sample = (time.monotonic(), bytes([0, 4]))
        self.assertEqual(self.connection.snapshot()['sample'], [0, 4])
        self.connection.session.bt.sample = (time.monotonic() - 31, bytes([80, 2]))
        self.assertNotIn('sample', self.connection.snapshot())


class Menu(unittest.TestCase):
    def test_levels(self):
        phone = dict(name='Pixel')
        tether.decorate(phone, 'wifi', [0, 0])
        self.assertIn('0%', phone['details'])
        self.assertIn('0/4', phone['details'])
        self.assertIn('Wi-Fi', phone['label'])
        phone = dict(name='Pixel')
        tether.decorate(phone, 'bluetooth', [255, 255])
        self.assertNotIn('details', phone)

    @patch('tether.query_status')
    @patch('tether.live_status')
    @patch('tether.phones')
    def test_only_selected(self, phones, status, probe):
        status.return_value = {'state': 'retry', 'address': ADDRESS}
        phones.return_value = [dict(name='Pixel', profile=tether.SYSTEM, address=ADDRESS),
                               dict(name='Other', profile=None, address='other'),
                               dict(name='Phone', profile=tether.RELAY, address='idle')]
        probe.return_value = [76, 255]
        items = tether.menu_phones('--refresh')
        probe.assert_called_once_with('idle')
        self.assertEqual(items[0]['state'], 'retry')
        self.assertEqual(items[2]['details'], 'Заряд 76%')


if __name__ == '__main__':
    unittest.main()
