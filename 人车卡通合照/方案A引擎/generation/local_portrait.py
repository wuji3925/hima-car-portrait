"""仅供隔离的回环网页使用。检测器在本机运行，供应商只接收裁切与 T03。"""
from hashlib import sha256

import cv2
import numpy as np

import head_pipeline as hp
from . import poster_prompts, identity_person
from .person_request import get_provider
from .web_budget import configured_budget

RECIPE = "h47-paint-v1"
PROVIDER = "seedream55_person"
MODEL = "doubao-seedream-5-5-261028"
DETECTOR_SHA = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
PROMPTS = {
    "M3": "ce11f1f120e39b4e9498c48918b6bd59519eca76d78e139a5d9fc9f0b552e457",
    "F1": "fb43285784672820298c313f23f253e6babea547fc45e6b2f78ff9e8eb0f1d5d",
}


def trial_id(host, route, env, model_path):
    if host != "127.0.0.1" or route != PROVIDER or env.get("HIMA_PERSON_CHANNEL", "web_trial") != "web_trial":
        raise ValueError("整人实验只允许本机回环地址和指定的火山方舟试用服务")
    budget = configured_budget(env, route)
    if not budget or budget["unit_fen"] < 23:
        raise ValueError("整人实验需要独立额度和至少 23 分的单次预占")
    if sha256(model_path.read_bytes()).hexdigest() != DETECTOR_SHA:
        raise ValueError("单脸检测器版本不符")
    return budget["id"]


def single_face(faces, scale, width, height):
    if faces is not None and len(faces) > 1:
        raise ValueError("照片中检测到多张脸，请选一张单人照片")
    if faces is not None and len(faces) == 1 and faces[0][-1] >= .85:
        x, y, w, h = (round(float(v) / scale) for v in faces[0][:4])
        if .015 <= w * h / (width * height) <= .60 and .5 <= w / max(h, 1) <= 2:
            return x, y, w, h
    raise ValueError("未检测到清晰的单人正脸，请重新选图")


def crop(data, model_path):
    photo = hp.decode_photo(data)
    width, height = photo.size
    if min(width, height) < 48:
        raise ValueError("请选择更清晰的照片")
    scale = min(1., 640 / max(width, height))
    bgr = cv2.resize(cv2.cvtColor(np.asarray(photo), cv2.COLOR_RGB2BGR), None,
                     fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    # 每次单独创建，避免两路上传同时修改检测器状态。保留次要候选供多人拒绝。
    try:
        model = cv2.FaceDetectorYN.create(str(model_path), "", bgr.shape[1::-1], .65, .3, 5000)
        _, faces = model.detect(bgr)
    except cv2.error:
        raise ValueError("单脸检测暂不可用") from None
    face = single_face(faces, scale, width, height)
    return identity_person.crop_identity_box(photo, face)


def request(data, choice):
    if (choice["provider"] != PROVIDER or choice["person_model"] != MODEL or
            choice["prompt_version"] != RECIPE or choice["reference_mode"] != "T03"):
        raise ValueError("整人实验任务配置不符")
    req = poster_prompts.request(data, choice["look"], RECIPE, cropped=True)
    provider = get_provider(PROVIDER)
    if (req.prompt_hash != PROMPTS[choice["look"]] or provider.prompt(req) != req.prompt
            or provider.cfg["model"] != MODEL
            or provider._endpoint() != "https://ark.cn-beijing.volces.com/api/v3/images/generations"):
        raise ValueError("模型、提示词或服务地址变化，停止提交")
    return req
