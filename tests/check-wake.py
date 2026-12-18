"""ALT p11, no radio required."""
from unittest.mock import patch, call, Mock
import unittest
import tether
import wake

ADDRESS = "00:11:22:33:44:55"
PHONE = {"address": ADDRESS, "name": "Pixel", "profile": "wake:wifi-uuid"}


class Wake(unittest.TestCase):
    def setUp(self):
        for name in ("phones", "nmcli", "available", "request_hotspot", "pan", "time.sleep"):
            mocked = patch("tether." + name)
            setattr(self, name.split(".")[-1], mocked.start())
            self.addCleanup(mocked.stop)
        self.phones.return_value = [PHONE]
        self.request_hotspot.return_value = "routine"

    def test_locked_request(self):
        self.available.side_effect = [False, False, False, True]
        self.assertIn("Wi-Fi", tether.connect(ADDRESS))
        self.request_hotspot.assert_called_once_with(ADDRESS)
        self.assertEqual(self.nmcli.call_args_list, [
            call("device", "wifi", "rescan"), call("connection", "up", "uuid", "wifi-uuid")])
        self.pan.assert_not_called()

    def test_manual_fallback(self):
        manual = Mock()
        self.request_hotspot.return_value = "manual"
        self.available.side_effect = [False, True]
        tether.connect(ADDRESS, manual)
        manual.assert_called_once_with()
        self.nmcli.assert_called_once_with("connection", "up", "uuid", "wifi-uuid")

    def test_manual_timeout(self):
        self.request_hotspot.return_value = "manual"
        self.available.return_value = False
        with self.assertRaisesRegex(RuntimeError, "не подтвердил"):
            tether.connect(ADDRESS)
        self.assertTrue(all(c.args[0] == "device" for c in self.nmcli.call_args_list))

    def test_existing(self):
        self.available.return_value = True
        tether.connect(ADDRESS)
        self.request_hotspot.assert_not_called()

    def test_no_hotspot(self):
        self.available.return_value = False
        with self.assertRaisesRegex(RuntimeError, "PL_HOTSPOT_ON"):
            tether.connect(ADDRESS)
        self.assertTrue(all(c.args[0] == "device" for c in self.nmcli.call_args_list))
        self.pan.assert_not_called()

    def test_phone_denied(self):
        self.available.return_value = False
        self.request_hotspot.side_effect = RuntimeError("Denied")
        with self.assertRaisesRegex(RuntimeError, "Denied"):
            tether.connect(ADDRESS)
        self.nmcli.assert_not_called()

    @patch("bluetooth.find_service")
    @patch("wake.socket.socket")
    def test_transport(self, factory, find):
        link = factory.return_value.__enter__.return_value
        service = dict(protocol="RFCOMM", host=ADDRESS, port=7)
        find.return_value = [service]
        for reply, result in ((b"N", "routine"), (b"S", "started"), (b"M", "manual")):
            link.recv.return_value = reply
            self.assertEqual(wake.request(ADDRESS), result)
            find.assert_called_with(address=ADDRESS, uuid=wake.SERVICE)
            link.connect.assert_called_with((ADDRESS, 7))
            link.sendall.assert_called_with(b"PL1:HOTSPOT\n")
        for reply in (b"D", b"B", b"F", b"", b"?"):
            link.recv.return_value = reply
            with self.assertRaises(RuntimeError):
                wake.request(ADDRESS)
        factory.reset_mock()
        for services in ([], [dict(service, host="other")], [service, dict(service, port=9)]):
            find.return_value = services
            with self.assertRaises(RuntimeError):
                wake.request(ADDRESS)
        factory.assert_not_called()


if __name__ == "__main__":
    unittest.main()
