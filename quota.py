"""Read Antigravity's official quota command without handling account credentials."""

import json
import math
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path


class QuotaError(Exception):
    def __init__(self, message, *, sign_in=False):
        super().__init__(message)
        self.sign_in = sign_in


@dataclass(frozen=True)
class Bucket:
    label: str
    fraction: float
    reset_at: datetime | None


@dataclass(frozen=True)
class Group:
    name: str
    buckets: tuple[Bucket, ...]


@dataclass(frozen=True)
class Snapshot:
    groups: tuple[Group, ...]
    checked_at: datetime

    @property
    def lowest_fraction(self):
        return min(bucket.fraction for group in self.groups for bucket in group.buckets)


def get_proxy_environment(proxy):
    env = os.environ.copy()
    if proxy:
        env.update(HTTP_PROXY=proxy, HTTPS_PROXY=proxy, ALL_PROXY=proxy)
        env["NO_PROXY"] = "127.0.0.1,localhost,::1,0.0.0.0"
    return env


def find_cli():
    path = shutil.which("agy.exe")
    if path:
        return path
    packages = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/WinGet/Packages"
    candidates = sorted(packages.glob("Google.AntigravityCLI_*/agy.exe"))
    if candidates:
        return str(candidates[0])
    raise QuotaError("找不到官方 agy CLI")


def parse_reset(bucket, checked_at):
    raw = bucket.get("reset_time")
    if isinstance(raw, str):
        try:
            reset = datetime.fromisoformat(raw)
            if reset.tzinfo and reset.year > 1970:
                return reset.astimezone(timezone.utc)
        except ValueError:
            pass
    seconds = bucket.get("reset_in_seconds")
    if isinstance(seconds, (int, float)) and math.isfinite(seconds) and 0 < seconds <= 366 * 86400:
        return checked_at + timedelta(seconds=seconds)
    return None


def parse_quota(output, checked_at):
    command = output.get("command") or {}
    if command.get("name") != "usage" or output.get("num_turns") != 0:
        raise QuotaError("官方命令没有返回额度")
    groups = []
    for entry in (command.get("data") or {}).get("groups", []):
        buckets = {}
        for bucket in entry.get("buckets", []):
            identifier = str(bucket.get("id", "")).lower()
            name = str(bucket.get("name", "")).lower()
            if identifier.endswith("-weekly") or "weekly" in name:
                label = "每周"
            elif identifier.endswith("-5h") or "five hour" in name or "5-hour" in name:
                label = "5 小时"
            else:
                continue
            fraction = bucket.get("remaining_fraction")
            if bucket.get("disabled") or isinstance(fraction, bool) or not isinstance(fraction, (int, float)):
                continue
            if not math.isfinite(fraction) or not 0 <= fraction <= 1:
                continue
            buckets[label] = Bucket(label, float(fraction), parse_reset(bucket, checked_at))
        if buckets:
            name = str(entry.get("name") or "模型额度")[:80]
            name = {"Gemini Models": "Gemini", "Claude and GPT models": "Claude / GPT"}.get(name, name)
            groups.append(Group(name, tuple(buckets[label] for label in ("每周", "5 小时") if label in buckets)))
    if not groups:
        raise QuotaError("当前账号没有可显示的额度")
    return Snapshot(tuple(groups), checked_at)


def read_quota(proxy=None):
    cli = find_cli()
    options = {
        "env": get_proxy_environment(proxy),
        "stdin": subprocess.DEVNULL,
        "capture_output": True,
        "encoding": "utf-8",
        "errors": "replace",
        "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0),
    }
    try:
        version = subprocess.run([cli, "--version"], **options, timeout=4, check=True)
        match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)(?:[-+].*)?", version.stdout.strip())
        if not match or tuple(map(int, match.groups())) < (1, 1, 11):
            raise QuotaError("请将 agy CLI 更新至 1.1.11 或更高版本")
        command = [cli, "--print", "/usage", "--output-format", "json", "--print-timeout", "10s"]
        result = subprocess.run(command, **options, timeout=14, check=True)
    except subprocess.SubprocessError as error:
        diagnostic = error.stderr or ""
        if isinstance(diagnostic, bytes):
            diagnostic = diagnostic.decode("utf-8", errors="replace")
        if "authentication required" in diagnostic.lower():
            raise QuotaError("请先完成官方 agy 登录", sign_in=True) from None
        raise QuotaError("暂时没有读到官方额度") from None
    try:
        return parse_quota(json.loads(result.stdout), datetime.now(timezone.utc))
    except (ValueError, AttributeError, TypeError):
        raise QuotaError("官方额度数据格式无法识别") from None


def countdown(reset_at, now):
    if reset_at is None:
        return "暂无重置时间"
    seconds = (reset_at - now).total_seconds()
    if seconds <= 0:
        return "重置时间已到"
    days, minutes = divmod(math.ceil(seconds / 60), 1440)
    hours, minutes = divmod(minutes, 60)
    if days:
        return f"{days} 天 {hours} 小时后重置"
    if hours:
        return f"{hours} 小时 {minutes} 分后重置"
    return f"{minutes} 分后重置"
