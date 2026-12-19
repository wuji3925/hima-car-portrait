"""配置驱动的 HTTP/JSON 生图 Provider。

不同 API 的报文结构差异（百炼 messages.content / 火山 prompt+image[] / OpenAI 兼容）
全部由 config.json 描述，本文件不硬编码任何供应商名。
新增一个生图 API 通常只需要加一段配置。
"""
from __future__ import annotations

import base64
import http.client
import io
import json
import os
import re
import time
import urllib.error
import urllib.request
from string import Template
from urllib.parse import urlsplit

import numpy as np
from PIL import Image

from ..contracts import (GenerationRequest, RawGeneration, TransportError,
                         ProviderUnavailable)
from .base import HeadGenerator


_MAX_RESPONSE_BYTES = 25_000_000
_READ_SIZE = 64 * 1024


def _read_response(response, deadline):
    """分块读取。短读后仍有可能有数据，只有收到 EOF 才核对完整长度。"""
    declared = getattr(response, "headers", {}).get("Content-Length")
    if declared is not None:
        if not re.fullmatch(r"[0-9]{1,18}", declared.strip()):
            raise TransportError("响应长度无效")
        declared = int(declared)
        if declared > _MAX_RESPONSE_BYTES:
            raise TransportError("响应过大")
    read = getattr(response, "read1", None) or response.read
    body = bytearray()
    while True:
        if time.monotonic() >= deadline:
            raise TimeoutError()
        block = read(min(_READ_SIZE, _MAX_RESPONSE_BYTES + 1 - len(body)))
        if not block:
            break
        body.extend(block)
        if len(body) > _MAX_RESPONSE_BYTES:
            raise TransportError("响应过大")
    if declared is not None and len(body) != declared:
        raise TransportError("响应长度不符")
    return body


def _request_id(value):
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value):
        return value
    return None


def _dig(obj, path: str):
    for part in path.split("."):
        if part.isdigit():
            obj = obj[int(part)]
        else:
            obj = obj[part]
    return obj


class HttpJsonProvider(HeadGenerator):

    def available(self) -> bool:
        if not os.getenv(self.cfg.get("auth_env", ""), ""):
            return False
        for env_name in self.cfg.get("endpoint_vars", {}).values():
            if not os.getenv(env_name, ""):
                return False
        return True

    def _endpoint(self) -> str:
        values = {k: os.getenv(v, "") for k, v in self.cfg.get("endpoint_vars", {}).items()}
        tpl = Template(self.cfg["endpoint"])
        missing = [k for k in tpl.get_identifiers() if k not in values]
        if missing:
            raise ProviderUnavailable(f"{self.name}: endpoint 缺少变量 {missing}")
        if any(not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", value)
               for value in values.values()):
            raise ProviderUnavailable(f"{self.name}: 业务空间 ID 须为域名中的单段标识")
        return tpl.substitute(**values)

    def prompt(self, req: GenerationRequest) -> str:
        if self.cfg.get("person_background") == "white_matte" and req.metadata.get("purpose") in ("full_person", "identity_portrait"):
            return req.prompt.replace("透明底", "纯白底").replace("透明背景", "纯白背景")
        return req.prompt

    def _content_values(self, req: GenerationRequest) -> dict:
        urls = [r.data_url for r in req.references]
        mode = self.cfg.get("content_mode", "messages")
        params = dict(self.cfg.get("parameters", {}))
        params.update(req.parameters or {})
        prompt = self.prompt(req)
        values = {
            "model": self.cfg.get("model", ""),
            "prompt_json": json.dumps(prompt, ensure_ascii=False),
            "parameters": json.dumps(params, ensure_ascii=False),
            "images": json.dumps(urls, ensure_ascii=False),
            "image_or_images": json.dumps(urls[0] if len(urls) == 1 else urls, ensure_ascii=False),
        }
        if mode == "messages":
            content = [{"image": u} for u in urls] + [{"text": prompt}]
            values["content"] = json.dumps(content, ensure_ascii=False)
        elif mode == "image_list":
            values["content"] = json.dumps([{"image": u} for u in urls], ensure_ascii=False)
        elif mode == "parts":
            parts = [{"inline_data": {"mime_type": "image/png", "data": u.split(",", 1)[-1]}}
                     for u in urls] + [{"text": prompt}]
            values["content"] = json.dumps(parts, ensure_ascii=False)
        else:
            raise ProviderUnavailable(f"{self.name}: 未知 content_mode {mode}")
        return values

    def validate_output(self, req):
        contract = self.cfg.get("person_output")
        if contract and req.output and req.output != contract:
            raise ProviderUnavailable("该人物服务配置不支持请求的输出规格")

    def _payload(self, req: GenerationRequest) -> dict:
        self.validate_output(req)
        tpl = Template(self.cfg["payload_template"])
        values = self._content_values(req)
        missing = [k for k in tpl.get_identifiers() if k not in values]
        if missing:
            raise ProviderUnavailable(f"{self.name}: payload 占位符未提供 {missing}")
        rendered = tpl.substitute(**values)
        try:
            return json.loads(rendered)
        except json.JSONDecodeError as exc:
            raise ProviderUnavailable(f"{self.name}: payload 模板渲染后不是合法 JSON：{exc}") from exc

    def _fetch(self, request, timeout):
        # 收到响应前连接中断也不能重发。保留错误类型，隐藏签名 URL、响应内容及凭据。
        deadline = time.monotonic() + timeout
        try:
            with urllib.request.urlopen(request, timeout=timeout) as res:
                header_id = getattr(res, "headers", {}).get("X-Request-Id")
                return _read_response(res, deadline), _request_id(header_id)
        except urllib.error.HTTPError as exc:
            exc.close()
            raise TransportError(f"{self.name}: 接口返回 {exc.code}") from None
        except (http.client.HTTPException, OSError, ValueError) as exc:
            raise TransportError(f"{self.name}: 请求失败 {type(exc).__name__}") from None

    def _image_from_response(self, data: dict) -> Image.Image:
        rule = self.cfg["response"]
        try:
            node = _dig(data, rule["path"])
        except (KeyError, IndexError, TypeError) as exc:
            raise TransportError(f"{self.name}: 响应缺少 {rule['path']}") from exc
        kind = rule.get("kind", "url")
        if kind in ("content_image", "content_data_url"):
            if not isinstance(node, list):
                raise TransportError(f"{self.name}: content 不是数组")
            url = next((p["image"] for p in node if isinstance(p, dict) and "image" in p), None)
            if not url:
                raise TransportError(f"{self.name}: content 中没有图片")
            if kind == "content_data_url":
                if not isinstance(url, str) or not url.startswith("data:image/png;base64,"):
                    raise TransportError(f"{self.name}: 返回值不是 PNG Data URL")
                return self._image_from_base64(url)
        elif kind == "url":
            url = node if isinstance(node, str) else None
        elif kind == "b64":
            return self._image_from_base64(node)
        else:
            raise ProviderUnavailable(f"{self.name}: 未知 response.kind {kind}")
        if not isinstance(url, str) or not url.startswith("https://"):
            raise TransportError(f"{self.name}: 响应图片地址不可用")
        payload, _ = self._fetch(url, timeout=60)
        try:
            return Image.open(io.BytesIO(payload)).convert("RGBA")
        except Exception:
            raise TransportError(f"{self.name}: 结果图片无法解码") from None

    def _image_from_base64(self, value: str) -> Image.Image:
        try:
            encoded = value.split(",", 1)[-1]
            return Image.open(io.BytesIO(base64.b64decode(encoded, validate=True))).convert("RGBA")
        except Exception:
            raise TransportError(f"{self.name}: base64 图片解码失败") from None

    def generate(self, req: GenerationRequest) -> RawGeneration:
        if not self.available():
            raise ProviderUnavailable(f"{self.name}: 缺少凭证")
        endpoint = self._endpoint()
        payload = self._payload(req)
        token = os.getenv(self.cfg["auth_env"], "")
        request = urllib.request.Request(
            endpoint, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        request.add_unredirected_header("Authorization", "Bearer " + token)
        started = time.monotonic()
        body, header_id = self._fetch(request, self.cfg.get("timeout_seconds", 220))
        try:
            data = json.loads(body)
        except (ValueError, RecursionError):
            raise TransportError(f"{self.name}: JSON 响应无效") from None
        if not isinstance(data, dict):
            raise TransportError(f"{self.name}: JSON 响应缺少对象")
        image = self._image_from_response(data)
        alpha_source = "provider"
        if image.getchannel("A").getextrema() == (255, 255):
            alpha_source = "opaque"
        preserve_response = (self.cfg.get("person_background") == "white_matte"
                             and req.metadata.get("purpose") in ("bust_p1", "bust_p2", "identity_portrait"))
        if alpha_source == "opaque" and not preserve_response:
            # 仅对白底做本地抠图。其他不透明输出保留原样，由统一校验拒收。
            rgb = np.asarray(image.convert("RGB"))
            corners = rgb[[0, 0, -1, -1], [0, -1, 0, -1]]
            if np.all(corners >= 240):
                from head_pipeline import matte_from_white
                alpha, ok = matte_from_white(rgb)
                if ok:
                    image.putalpha(Image.fromarray(alpha))
                    alpha_source = "white_matte"
        latency = int((time.monotonic() - started) * 1000)
        parts = urlsplit(endpoint)
        parameters = {"alpha_source": alpha_source, "content_mode": self.cfg.get("content_mode"),
                      "attempt": req.attempt, "request_id": _request_id(data.get("request_id")) or header_id}
        usage = data.get("usage")
        if isinstance(usage, dict):
            counts = {k: usage[k] for k in ("input_images", "generated_images")
                      if type(usage.get(k)) is int and usage[k] >= 0}
            if counts:
                parameters["usage"] = counts
        return RawGeneration(
            image=image, provider=self.name, model=self.cfg.get("model", ""),
            latency_ms=latency, response_ref=f"{parts.netloc}{parts.path}",
            parameters=parameters,
        )
