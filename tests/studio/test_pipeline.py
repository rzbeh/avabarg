import unittest
from unittest.mock import Mock

import numpy as np

from avabarg.studio.audio import RATE, UnusableRecording
from avabarg.studio.pipeline import Pipeline, compare, render_pcm, select_prompt


def signal(seconds):
    return (0.3*np.sin(np.arange(seconds*RATE)*0.04)).astype(np.float32)


class Speech(unittest.TestCase):
    def test_reference_avoids_quiet_and_clipped_regions(self):
        voice = signal(5)
        combined = np.concatenate((np.zeros(RATE), voice, np.ones(RATE//2)))
        chosen, score = select_prompt(combined)
        np.testing.assert_allclose(chosen, voice)
        self.assertEqual(score["start_s"], 1)
        for bad in (np.zeros(2*RATE), np.sign(signal(3)), np.full(2*RATE, np.nan)):
            with self.assertRaises(UnusableRecording):
                select_prompt(bad)

    def test_word_edit_script(self):
        self.assertEqual(compare("كي می‌رود؟", "کی می رود")["edits"], 0)
        self.assertEqual(compare("سارا رفت", "سارا آرام رفت")["changes"], [["", "آرام"]])
        self.assertEqual(compare("سارا رفت", "سارا")["changes"], [["رفت", ""]])
        self.assertEqual(compare("مریم آمد", "سارا آمد")["changes"], [["مریم", "سارا"]])

    @staticmethod
    def pipeline(*answers):
        pipe = Pipeline.__new__(Pipeline)
        pipe.transcribe = Mock(side_effect=list(answers))
        pipe.narrator = Mock()

        def synthesize(text, prompt, seed, progress):
            return signal(2), dict(normalized=text, seconds=2, seed=seed, segments=[{}])

        pipe.narrator.synthesize.side_effect = synthesize
        return pipe

    def test_second_draw_is_used_only_when_better(self):
        for second, seed in [("سلام دنیا", 43), ("خوب بود", 42)]:
            p = self.pipeline("سلام دنیا", "سلام", second)
            _, result = p.run(render_pcm(signal(3)))
            self.assertEqual(result["draws"], 2)
            self.assertEqual(result["seed"], seed)
        p = self.pipeline("سلام دنیا", "سلام دنیا")
        self.assertEqual(p.run(render_pcm(signal(3)))[1]["draws"], 1)

    def test_long_and_new_text_modes_limit_compute(self):
        p = self.pipeline("سلام دنیا", "سلام")
        self.assertEqual(p.run(render_pcm(signal(13)))[1]["draws"], 1)
        p = self.pipeline("سلام دنیا", "سلام")
        _, result = p.run(render_pcm(signal(3)), "passage")
        self.assertNotEqual(result["target"], result["transcript"])
        self.assertEqual(result["draws"], 1)
