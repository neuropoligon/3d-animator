import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import wear_qa_batch as qa


class BatchTest(unittest.TestCase):
    # //#GPT: only closed islands count, preserving the largest region in image coordinates.
    def test_patches(self):
        image = np.full((80, 90), qa.BG, dtype=np.uint8)
        image[10:60, 10:60] = qa.SHOULDER
        image[11:18, 30:40] = qa.SKIN
        image[20:40, 40:43] = qa.MAIL
        image[50:52, 50:52] = qa.SKIN
        image[30:44, 5:20] = qa.BG
        self.assertEqual(qa.islands(image), {"shoulder_skin": [70, 30, 11, 10, 7],
                                             "shoulder_inner": [60, 40, 20, 3, 20]})

    # //#GPT: empty space between separate legs is not a hole in a greave.
    def test_legs(self):
        image = np.full((60, 60), qa.BG, dtype=np.uint8)
        image[5:40, 5:20] = qa.LEG
        image[5:40, 35:50] = qa.LEG
        image[30:35, 40:45] = qa.BOOT
        self.assertEqual(qa.islands(image), {"greave_inner": [25, 40, 30, 5, 5]})


if __name__ == "__main__":
    unittest.main()
