"""本机签发试用码。只向私有目录写文件，不联网、不显示明文口令。"""

import argparse
import json
import os
import re
import secrets
import time

import cv2
import numpy as np

from .local_portrait import PROVIDER
from .paths import REPO
from .studio_invite import StudioInvite
from .web_budget import configured_budget


def _write_new(path, data):
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as output:
        output.write(data)


def render(origin, invite):
    if not re.fullmatch(r"https://[a-z0-9.-]+(?:\d|[a-z])(?::[0-9]{1,5})?/?", origin):
        raise ValueError("只接受独立 HTTPS 站点根地址，不带凭证、子路径、参数或片段")
    url = origin.rstrip("/") + "/#" + invite.ticket()
    params = cv2.QRCodeEncoder_Params()
    params.correction_level = cv2.QRCodeEncoder_CORRECT_LEVEL_Q
    modules = cv2.QRCodeEncoder_create(params).encode(url)
    qr = np.pad(modules, 4, constant_values=255).repeat(8, axis=0).repeat(8, axis=1)
    detector = cv2.QRCodeDetector()
    for sample in (qr, cv2.resize(qr, (320, 320), interpolation=cv2.INTER_AREA)):
        if detector.detectAndDecode(sample)[0] != url:
            raise ValueError("试用码反解校验失败，请复核入口地址")
    return cv2.imencode(".png", qr)[1].tobytes()


def create(root, budget, hours):
    if hours < 1:
        raise ValueError("试用小时数需为正整数")
    root.mkdir(parents=True, mode=0o700, exist_ok=True)
    cfg = {"key": secrets.token_hex(32), "expires": int(time.time()) + hours * 3600, "budget": budget}
    _write_new(root / "invite.json", json.dumps(cfg).encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--create-hours", type=int, help="按网页额度创建新邀请，不覆盖已有文件")
    actions.add_argument("--origin", help="使用已有邀请生成二维码，填已核对的 HTTPS 根地址")
    args = parser.parse_args()
    budget = configured_budget(os.environ, PROVIDER)
    if not budget or budget["unit_fen"] < 23:
        parser.error("请先配置本轮 H4.7 网页试用额度")
    root = REPO / "output" / "portrait_upload_trials" / budget["id"]
    if args.create_hours is not None:
        create(root, budget, args.create_hours)
    invite = StudioInvite.load(root / "invite.json", root, budget)
    if args.origin:
        invite.check_open()
        output = root / f"qr-{time.time_ns()}.png"
        _write_new(output, render(args.origin, invite))
        print("已验证并保存私有二维码", output)
    else:
        print("已创建试用配置", root / "invite.json")


if __name__ == "__main__":
    main()
