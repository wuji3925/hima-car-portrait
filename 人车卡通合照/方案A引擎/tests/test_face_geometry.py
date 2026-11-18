"""检测锚点与全部五点相似变换的独立数值回归，不需要 ONNX 或 GPU。"""
import unittest
import numpy as np
from generation.research.face_geometry import anchor_centers, similarity_matrix, ARCFACE_REFERENCE

class FaceGeometryTests(unittest.TestCase):
    def test_two_anchors_share_zero_origin_grid_cell(self):
        expected = np.array([[0,0],[0,0],[8,0],[8,0],[0,8],[0,8],[8,8],[8,8]], dtype=np.float32)
        np.testing.assert_array_equal(anchor_centers(2, 2, 8), expected)

    def test_noisy_landmarks_use_all_five_point_least_squares(self):
        src = ARCFACE_REFERENCE.astype(np.float64)*1.7 + [17,31]
        src[4] += [3,-2]
        # 独立线性最小二乘解，未知数为 a,b,tx,ty；不复制被测 SVD 算法。
        rows, values = [], []
        for (x,y),(dx,dy) in zip(src, ARCFACE_REFERENCE):
            rows.extend([[x,-y,1,0],[y,x,0,1]])
            values.extend([dx,dy])
        a,b,tx,ty = np.linalg.lstsq(np.array(rows), np.array(values), rcond=None)[0]
        np.testing.assert_allclose(similarity_matrix(src), [[a,-b,tx],[b,a,ty]], atol=1e-8)

    def test_invalid_landmarks_do_not_resize_whole_photo_as_face(self):
        for pts in (np.zeros((5,2)), np.full((5,2),np.nan)):
            with self.assertRaises(ValueError):
                similarity_matrix(pts)

if __name__ == '__main__':
    unittest.main()
