"""短期手机试用码由私有文件派生。凭证与网页会话分开，试用码不能用于读取他人的成片。"""
import base64
import hmac
import json
import re
import secrets
import stat
import time
from dataclasses import dataclass, field
from pathlib import Path

from .trial_budget import TrialBudget


@dataclass(frozen=True)
class StudioInvite:
    key: bytes = field(repr=False)
    expires: int
    ledger: TrialBudget
    unit: int

    @classmethod
    def load(cls, path: Path, root: Path, budget: dict):
        if not path.is_file() or path.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO):
            raise ValueError("请使用仅限本机当前用户读取的邀请配置文件")
        data = json.loads(path.read_text(encoding="utf-8"))
        expires, secret = data.get("expires"), data.get("key")
        if (type(expires) is not int or expires <= time.time()
                or not re.fullmatch("[0-9a-f]{64}", secret or "")
                or data.get("budget") != budget):
            raise ValueError("试用码过期、密钥格式错误或试用额度与本轮不符")
        unit, limit = budget["unit_fen"], budget["max_fen"]
        ledger = TrialBudget(root / "budgets" / budget["id"], max_fen=limit, max_calls=limit // unit)
        return cls(bytes.fromhex(secret), expires, ledger, unit)

    def _tag(self, purpose):
        msg = f"{self.expires}/{purpose}".encode("ascii")
        return base64.urlsafe_b64encode(hmac.digest(self.key, msg, "sha256")).decode().rstrip("=")

    def ticket(self):
        return self._tag("join")[:28]

    def accepts(self, ticket):
        return (time.time() < self.expires and isinstance(ticket, str) and ticket.isascii()
                and secrets.compare_digest(self.ticket(), ticket))

    def sign(self, session):
        return session + "." + self._tag("viewer/" + session)

    def viewer(self, cookie):
        session = cookie.partition(".")[0]
        if (re.fullmatch("[a-f0-9]{64}", session) and cookie.isascii()
                and secrets.compare_digest(self.sign(session), cookie)):
            return session
        return None

    def status(self):
        balance = self.ledger.summary()
        left = min(balance["max_calls"] - balance["calls"],
                   (balance["max_fen"] - balance["fen"]) // self.unit)
        return {"expires": self.expires, "unit_fen": self.unit,
                "limit": balance["max_calls"], "remaining": max(0, left)}

    def check_open(self):
        if time.time() >= self.expires:
            raise ValueError("本轮提交已结束。已生成的照片仍可在有效期内保存。")
        if not self.status()["remaining"]:
            raise ValueError("本轮内测次数已用完，请保存已有作品。")
