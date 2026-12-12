"""Optional MediaPipe 0.10.21 proposal pass on templates only. No selfie inputs."""

import json
from pathlib import Path

import mediapipe as mp
import numpy as np
from PIL import Image, ImageOps

root = Path(__file__).resolve().parents[1]
pose = mp.solutions.pose
for look in ("M3", "F2"):
    image = Image.open(root / "references" / look / "master.png").convert("RGBA")
    white = Image.new("RGB", image.size, "white")
    white.paste(image, mask=image.getchannel("A"))
    padded = ImageOps.expand(white, border=80, fill="white")
    with pose.Pose(static_image_mode=True, model_complexity=1, min_detection_confidence=0.25) as estimator:
        result = estimator.process(np.asarray(padded))
    points = {}
    if result.pose_landmarks:
        for name in (
            "NOSE",
            "RIGHT_SHOULDER",
            "LEFT_SHOULDER",
            "RIGHT_ELBOW",
            "LEFT_ELBOW",
            "RIGHT_WRIST",
            "LEFT_WRIST",
            "RIGHT_HIP",
            "LEFT_HIP",
            "RIGHT_KNEE",
            "LEFT_KNEE",
            "RIGHT_ANKLE",
            "LEFT_ANKLE",
            "RIGHT_FOOT_INDEX",
            "LEFT_FOOT_INDEX",
        ):
            point = result.pose_landmarks.landmark[pose.PoseLandmark[name]]
            points[name] = [
                round(point.x * padded.width - 80),
                round(point.y * padded.height - 80),
                round(point.visibility, 3),
            ]
    print(look, json.dumps(points))
