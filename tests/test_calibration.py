import unittest

import torch
import numpy as np

from avabarg.calibrate import fit
from avabarg.engine import replay_score


class ReplayDetection(unittest.TestCase):
    def test_shift_and_gain(self):
        rng = np.random.default_rng(7)
        prompt = np.r_[np.zeros(7200), rng.normal(size=48000)]
        replay = np.r_[np.zeros(4000), prompt[7200:27000]*0.3]
        self.assertGreater(replay_score(prompt, replay), 0.99)
        self.assertLess(replay_score(prompt, rng.normal(size=48000)), 0.1)
        self.assertEqual(replay_score(prompt, np.zeros(24000)), 0)


class StopClassifier(unittest.TestCase):
    def setUp(self):
        self.head = torch.nn.Linear(1, 1)
        torch.nn.init.zeros_(self.head.weight)
        torch.nn.init.zeros_(self.head.bias)
        self.x = torch.tensor([[-1.0], [1.0]])
        self.y = torch.tensor([0.0, 1.0])

    def test_selects_improvement(self):
        train = [(self.x, self.y)]
        dev = [(self.x*2, self.y)]
        results = fit(self.head, {"train": train, "dev": dev}, 2, 0.001)
        self.assertEqual(results["selected_epoch"], 2)
        self.assertLess(results["best_dev_bce"], results["base_dev_bce"])
        self.assertGreater(self.head.weight.item(), 0)

    def test_restores_base_on_regression(self):
        train = [(self.x, self.y)]
        dev = [(-self.x, self.y)]
        results = fit(self.head, {"train": train, "dev": dev}, 2, 0.001)
        self.assertEqual(results["selected_epoch"], 0)
        self.assertEqual(self.head.weight.item(), 0)
        self.assertEqual(self.head.bias.item(), 0)
