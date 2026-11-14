"""包内共享路径，避免各模块重复推导，也避免 import 包时触发编排器。"""
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
HIMA = ENGINE.parent
REPO = HIMA.parent
GENERATION = Path(__file__).resolve().parent
