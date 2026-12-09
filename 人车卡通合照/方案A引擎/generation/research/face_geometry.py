"""SCRFD 零起点重复锚点和 ArcFace 五点最小二乘对齐，仅供研发。

依据 InsightFace v0.7 的 scrfd.py 与 face_align.py 数学约定。
不读取模型、不提取身份，不代表整个自建识别流程已与官方数值等价。
"""
import cv2
import numpy as np

DETECTOR_STD = 128.0
ARCFACE_REFERENCE = np.array([
    [38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366],
    [41.5493, 92.3655], [70.7299, 92.2041],
], dtype=np.float32)


def anchor_centers(height, width, stride, count=2):
    grid = np.stack(np.mgrid[:height, :width][::-1], axis=-1).astype(np.float32)
    grid = (grid * stride).reshape(-1, 2)
    return np.repeat(grid, count, axis=0)


def similarity_matrix(points):
    """五点全部参与带尺度的最小二乘相似变换，不用 RANSAC/LMEDS 选点。"""
    src = np.asarray(points, dtype=np.float64)
    dst = ARCFACE_REFERENCE.astype(np.float64)
    if src.shape != (5, 2) or not np.isfinite(src).all():
        raise ValueError("人脸五点无效")
    x, y = src - src.mean(axis=0), dst - dst.mean(axis=0)
    variance = np.mean(np.sum(x * x, axis=1))
    if variance < 1e-10 or np.linalg.matrix_rank(x) < 2:
        raise ValueError("人脸五点退化，不能用整图缩放替代对齐")
    u, singular, vt = np.linalg.svd(y.T @ x / len(src))
    signs = np.ones(2)
    if np.linalg.det(u @ vt) < 0:
        signs[-1] = -1
    rotation = (u * signs) @ vt
    scale = np.sum(singular * signs) / variance
    linear = scale * rotation
    offset = dst.mean(axis=0) - linear @ src.mean(axis=0)
    return np.column_stack((linear, offset))


def warp_face(image, points):
    return cv2.warpAffine(image, similarity_matrix(points), (112, 112), borderValue=0.0)
