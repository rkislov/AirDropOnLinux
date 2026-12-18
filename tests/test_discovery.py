import unittest

from discovery import Arrivals, is_phone


class Hotspots(unittest.TestCase):
    def test_phone_names(self):
        for name in ("iPhone", "Роман’s iPhone", "iPhone (Алиса)", "Pixel 9 Pro",
                     "Galaxy S24 Ultra", "AndroidAP", "AndroidAP1234", "Pixel", "Redmi Note 13", "HONOR 90"):
            self.assertTrue(is_phone(name), name)
        for name in ("", "Home Wi-Fi", "PixelArt", "myiphone", "AndroidTV", "Office"):
            self.assertFalse(is_phone(name), name)

    def test_manual_override(self):
        self.assertTrue(is_phone("My private hotspot", "yes"))
        self.assertFalse(is_phone("Pixel 9", "no"))

    def test_cooldown(self):
        seen = Arrivals()
        self.assertEqual(seen.update(["iPhone", "iPhone"], 0), ["iPhone"])
        self.assertEqual(seen.update(["iPhone", "Pixel"], 1), ["Pixel"])
        self.assertEqual(seen.update([], 2), [])
        self.assertEqual(seen.update(["iPhone"], 20), [])
        self.assertEqual(seen.update(["iPhone"], 420), [])
        self.assertEqual(seen.update([], 430), [])
        self.assertEqual(seen.update(["iPhone"], 800), ["iPhone"])
