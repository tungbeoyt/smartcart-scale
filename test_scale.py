import json
import tempfile
import unittest
from collections import deque
from pathlib import Path
from unittest.mock import patch, Mock

import scale_gpio as scale


class TestScale(unittest.TestCase):
    def test_tare_retains_sign(self):
        with tempfile.TemporaryDirectory() as d, patch.object(scale, "CAL", Path(d) / "cal.json"), patch("builtins.input"):
            scale.save_cfg(dict(zero=100, factor=-20))
            hx = Mock()
            hx.read.return_value = 500
            scale.tare(hx)
            cfg = json.loads(scale.CAL.read_text())
            self.assertEqual(cfg["zero"], 500)
            self.assertEqual(cfg["factor"], -20)

    def test_motion_does_not_overwrite_zero(self):
        with tempfile.TemporaryDirectory() as d, patch.object(scale, "CAL", Path(d) / "cal.json"), patch("builtins.input"):
            scale.save_cfg(dict(zero=100, factor=20))
            hx = Mock()
            hx.read.side_effect = iter([0, 1000] * 160)
            with self.assertRaises(SystemExit):
                scale.tare(hx)
            self.assertEqual(json.loads(scale.CAL.read_text())["zero"], 100)

    def test_stable_and_gap(self):
        samples = deque()
        for i in range(10):
            value, stable = scale.sample(samples, 125, i/10, 10)
        self.assertTrue(stable)
        self.assertEqual(value, 125)
        self.assertFalse(scale.sample(samples, 125, 2, 10)[1])
