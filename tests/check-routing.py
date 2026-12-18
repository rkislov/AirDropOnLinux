"""ALT p11 profile and rollback checks. No system bus or radio access."""
import os
import socket
import struct
import unittest
from unittest.mock import patch, Mock

from gi.repository import GLib

import relay
import routing


class Routing(unittest.TestCase):
    def test_profile(self):
        for ipv6 in (True, False):
            profile = GLib.Variant('a{sa{sv}}', routing.profile(ipv6)).unpack()
            self.assertFalse(profile['connection']['autoconnect'])
            self.assertEqual(profile['tun']['owner'], str(os.getuid()))
            self.assertEqual(profile['ipv4']['gateway'], '198.18.42.1')
            self.assertEqual(socket.inet_ntoa(struct.pack('=I', profile['ipv4']['dns'][0])), '198.18.42.1')
            self.assertEqual(profile['ipv6']['method'], 'manual' if ipv6 else 'disabled')

    def test_unconfirmed_android(self):
        sock = Mock()
        sock.recv.return_value = b'R'
        with patch('relay.service_port', return_value=7), patch('relay.secure_socket', return_value=sock), \
                patch('routing.Route.start') as start:
            with self.assertRaises(RuntimeError):
                relay.Session('test', print, routed=True).start()
            sock.sendall.assert_called_once_with(b'INET4\n')
            sock.close.assert_called_once()
            start.assert_not_called()

    def test_occupied(self):
        with patch('routing.os.path.exists', return_value=True), patch('routing.os.access', return_value=True), \
                patch('routing.Route.call') as dbus:
            with self.assertRaisesRegex(RuntimeError, 'занят'):
                routing.Route().start(1234, False)
            dbus.assert_not_called()

    def test_lost_activation(self):
        route = routing.Route()
        route.bus = Mock()
        route.process = Mock()
        route.process.poll.return_value = None
        with patch.object(route, 'state', return_value=4):
            route.watch(route.stop)
        route.stop()
        route.process.terminate.assert_called_once()
        route.bus.close_sync.assert_called_once()


if __name__ == '__main__':
    unittest.main()
