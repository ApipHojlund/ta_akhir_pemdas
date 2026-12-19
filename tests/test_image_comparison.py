import unittest

import numpy as np

from main import compare_images


class CompareImagesTests(unittest.TestCase):
    def test_identical_images_have_no_changed_area(self):
        image = np.zeros((80, 120, 3), dtype=np.uint8)

        self.assertEqual(compare_images(image, image.copy()), 0)

    def test_image_size_difference_is_handled(self):
        baseline = np.zeros((80, 120, 3), dtype=np.uint8)
        current = np.zeros((40, 60, 3), dtype=np.uint8)

        self.assertEqual(compare_images(baseline, current), 0)

    def test_large_visual_change_is_detected(self):
        baseline = np.zeros((100, 100, 3), dtype=np.uint8)
        current = baseline.copy()
        current[20:80, 20:80] = 255

        self.assertGreater(compare_images(baseline, current), 30)


if __name__ == "__main__":
    unittest.main()
