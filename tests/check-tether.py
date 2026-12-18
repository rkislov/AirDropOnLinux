"""Run inside the disposable p11 environment with PyGObject and libnm."""
import unittest
from unittest.mock import patch, call
import tether

ADDRESS = "00:11:22:33:44:55"


class Modem(unittest.TestCase):
    def setUp(self):
        self.device = dict(Address=ADDRESS, Paired=True, Adapter="/a", Class=0x20c)
        self.tree = {"/a": {tether.ADAPTER: {"Powered": True}},
                     "/a/phone": {tether.DEVICE: self.device}}

    def devices(self):
        return list(tether.paired(self.tree, {ADDRESS: "saved"}))

    def test_presence(self):
        self.assertIn("сопряжён", self.devices()[0]["label"])
        self.device["RSSI"] = -60
        self.assertIn("рядом", self.devices()[0]["label"])
        self.device["Connected"] = True
        self.assertIn("на связи", self.devices()[0]["label"])

    def test_filter(self):
        for key, value in (("Blocked", True), ("Paired", False), ("Class", 0x104)):
            with patch.dict(self.device, {key: value, "UUIDs": [tether.NAP]}):
                self.assertEqual(self.devices(), [])
        self.tree["/a"][tether.ADAPTER]["Powered"] = False
        self.assertEqual(self.devices(), [])

    @patch("tether.nmcli")
    @patch("tether.available", side_effect=[False, False, True])
    @patch("tether.call")
    @patch("tether.Gio.bus_get_sync", return_value="system")
    @patch("tether.time.sleep")
    def test_wakeup(self, sleep, bus, bluez, available, cli):
        with patch("tether.phones", return_value=self.devices()):
            tether.connect(ADDRESS)
        bluez.assert_called_once_with("system", "/a/phone", tether.DEVICE, "Connect", 20000)
        self.assertEqual(available.call_args_list, [call("saved")] * 3)
        cli.assert_called_once_with("connection", "up", "uuid", "saved")

    @patch("tether.nmcli")
    @patch("tether.available", return_value=False)
    @patch("tether.call")
    @patch("tether.time.sleep")
    def test_timeout_without_disconnect(self, sleep, bluez, available, cli):
        self.device["Connected"] = True
        with patch("tether.phones", return_value=self.devices()):
            with self.assertRaisesRegex(RuntimeError, "не появилась"):
                tether.connect(ADDRESS)
        bluez.assert_not_called()
        self.assertEqual(cli.call_args_list, [call("device", "wifi", "rescan")] * 3)

    @patch("tether.nmcli")
    @patch("tether.available", return_value=True)
    @patch("tether.call")
    def test_already_visible(self, bluez, available, cli):
        with patch("tether.phones", return_value=self.devices()):
            tether.connect(ADDRESS)
        bluez.assert_not_called()
        cli.assert_called_once_with("connection", "up", "uuid", "saved")

    @patch("tether.nmcli")
    def test_unpaired_after_open(self, cli):
        with patch("tether.phones", return_value=[]):
            with self.assertRaises(RuntimeError):
                tether.connect(ADDRESS)
        cli.assert_not_called()


if __name__ == "__main__":
    unittest.main()
