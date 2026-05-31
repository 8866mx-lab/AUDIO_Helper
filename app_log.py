"""
应用中文日志：便于在控制台跟踪各节点运行状态与输出摘要。
"""

from datetime import datetime


def _ts() -> str:
    return datetime.now().strftime("%H:%M:%S")


def log_info(msg: str) -> None:
    print(f"[{_ts()}][信息] {msg}")


def log_ok(msg: str) -> None:
    print(f"[{_ts()}][成功] {msg}")


def log_warn(msg: str) -> None:
    print(f"[{_ts()}][警告] {msg}")


def log_error(msg: str) -> None:
    print(f"[{_ts()}][错误] {msg}")


def log_step(step: str, detail: str = "") -> None:
    suffix = f" — {detail}" if detail else ""
    print(f"[{_ts()}][节点] {step}{suffix}")
