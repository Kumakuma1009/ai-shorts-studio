import unittest
from dataclasses import replace
import studio
from stories import plan
class StoryTests(unittest.TestCase):
    def test_reproducible(self):
        self.assertEqual(plan(7),plan(7))
    def test_variety_and_captions(self):
        plans=[plan(i) for i in range(100)]
        self.assertGreater(len({p['story_id'] for p in plans}),10)
        for p in plans:
            shots=tuple(replace(s,caption=tuple(c)) for s,c in zip(studio.SHOTS,p['captions']))
            self.assertEqual(studio.subtitles(shots).count('Dialogue:'),4)
