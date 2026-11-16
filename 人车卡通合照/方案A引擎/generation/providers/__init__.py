"""Provider 实现集合。新增供应商只需在此注册一个类，或直接用配置驱动的 http_json。"""
from .base import HeadGenerator
from .http_json import HttpJsonProvider
from .npr import LocalNPRProvider
from .fixture import FixtureProvider
from .comfy import ComfyUIProvider

KIND_MAP = {
    "http_json": HttpJsonProvider,
    "local_npr": LocalNPRProvider,
    "fixture": FixtureProvider,
    "comfy": ComfyUIProvider,
}

__all__ = ["HeadGenerator", "HttpJsonProvider", "LocalNPRProvider",
           "FixtureProvider", "ComfyUIProvider", "KIND_MAP"]
