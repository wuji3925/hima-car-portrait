"""同一授权的所有批次共用一个本地目录。发出请求前扣减一次，不自动退款。"""
from contextlib import closing, contextmanager
from hashlib import sha256
from pathlib import Path
import sqlite3


def _positive(value):
    if type(value) is not int or not 0 < value < 2**63:
        raise ValueError("限额与单次费用必须是正整数，费用以分计")
    return value


class TrialBudget:
    def __init__(self, directory: Path, *, max_fen: int, max_calls: int, initialize: bool = True):
        self._limits = (_positive(max_fen), _positive(max_calls))
        try:
            directory = Path(directory).resolve()
            if initialize:
                directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        except OSError as exc:
            raise ValueError("无法打开评测预算目录") from exc
        self._path = directory / "trial_budget.sqlite3"
        with self._transaction(initialize=initialize) as db:
            # 复用历史授权时验证预占明细也可读，缺失不能当作新一轮试用。
            if not initialize:
                self._summary(db)

    @contextmanager
    def _transaction(self, *, initialize=False):
        # 获取写锁后再检查余额。失败则回滚，绝不绕过账本发送。
        mode = "rwc" if initialize else "rw"
        try:
            uri = self._path.as_uri() + "?mode=" + mode
            with closing(sqlite3.connect(uri, uri=True)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                if initialize and not db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
                    db.execute("CREATE TABLE limits (max_fen INTEGER, max_calls INTEGER)")
                    db.execute("INSERT INTO limits VALUES (?, ?)", self._limits)
                    db.execute("CREATE TABLE reservations (case_hash BLOB PRIMARY KEY, fen INTEGER NOT NULL)")
                if db.execute("SELECT max_fen, max_calls FROM limits").fetchall() != [self._limits]:
                    raise ValueError("评测授权限额与已有账本不一致")
                yield db
        except sqlite3.Error as exc:
            raise ValueError("评测预算账本不可用，停止提交") from exc

    def reserve(self, case: str, fen: int) -> None:
        """case 为跨批次唯一的实验编号。只在本方法成功返回后发出一次请求。"""
        if not isinstance(case, str) or not case.strip():
            raise ValueError("实验编号不能为空")
        key = sha256(case.strip().encode("utf-8")).digest()
        _positive(fen)
        with self._transaction() as db:
            if db.execute("SELECT 1 FROM reservations WHERE case_hash = ?", (key,)).fetchone():
                raise ValueError("实验编号已占用，不允许重复提交")
            spent = self._summary(db)
            if spent["calls"] >= spent["max_calls"] or spent["fen"] + fen > spent["max_fen"]:
                raise ValueError("超出评测次数或费用上限")
            db.execute("INSERT INTO reservations VALUES (?, ?)", (key, fen))

    def _summary(self, db):
        calls, fen = db.execute("SELECT COUNT(*), COALESCE(SUM(fen), 0) FROM reservations").fetchone()
        return dict(calls=calls, fen=fen, max_fen=self._limits[0], max_calls=self._limits[1])

    def summary(self) -> dict:
        with self._transaction() as db:
            return self._summary(db)
