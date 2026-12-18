#!/usr/bin/env python3
"""跨平台启动器：Windows / macOS / Linux 共用。

只负责三件事：准备 .venv、安装 Python 依赖、启动 uvicorn（API + 静态页面）。
前端是原生 HTML/CSS/JS，没有 Node/Vite 构建步骤。
"""

from __future__ import annotations

import os
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
REQUIRED = ("hps_quote_client", "fastapi", "uvicorn")
MIN_PYTHON = (3, 10)


def _configure_console() -> None:
    """Windows 控制台切到 UTF-8，避免中文输出乱码。"""
    if os.name == "nt":
        os.system("chcp 65001 >nul")
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def _venv_python() -> Path:
    if os.name == "nt":
        return VENV / "Scripts" / "python.exe"
    return VENV / "bin" / "python"


def _ensure_venv() -> Path:
    python = _venv_python()
    if python.exists():
        return python
    if VENV.exists():
        raise SystemExit(
            f"{VENV} 已存在，但不是当前系统的虚拟环境（缺少 {python.relative_to(ROOT)}）。\n"
            "请删除 .venv 后重新运行。"
        )
    print(f"创建虚拟环境: {VENV}")
    try:
        venv.EnvBuilder(with_pip=True).create(VENV)
    except Exception as exc:  # noqa: BLE001 - 需要把失败原因展示给用户
        raise SystemExit(
            f"创建虚拟环境失败: {exc}\n"
            "Linux 可能需要先安装 python3-venv；Windows/macOS 请确认 Python 安装完整。"
        ) from exc
    return python


def _pinned_sdk_version() -> str:
    try:
        lines = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    for line in lines:
        line = line.strip()
        if line.startswith("alphaio-quote=="):
            return line.split("==", 1)[1].strip()
    return ""


def _deps_ready(python: Path) -> bool:
    code = "import " + ", ".join(REQUIRED)
    pin = _pinned_sdk_version()
    if pin:
        code += (
            "; from importlib.metadata import version; "
            f"assert version('alphaio-quote') == {pin!r}"
        )
    result = subprocess.run(
        [str(python), "-c", code], cwd=ROOT, capture_output=True, text=True
    )
    return result.returncode == 0


def _install_deps(python: Path) -> None:
    print("安装依赖: requirements.txt")
    commands = (
        [str(python), "-m", "pip", "install", "--upgrade", "pip", "-q"],
        [str(python), "-m", "pip", "install", "-r", "requirements.txt", "-q"],
    )
    for command in commands:
        try:
            subprocess.run(command, cwd=ROOT, check=True)
        except subprocess.CalledProcessError as exc:
            raise SystemExit(
                f"依赖安装失败（退出码 {exc.returncode}）。"
                "请检查网络后重试，或手动执行 pip install -r requirements.txt"
            ) from exc


def _port() -> int:
    raw = os.environ.get("PORT", "8020")
    try:
        port = int(raw)
    except ValueError:
        raise SystemExit(f"PORT 必须是整数，当前为: {raw!r}") from None
    if not 1 <= port <= 65535:
        raise SystemExit(f"PORT 必须在 1-65535 之间，当前为: {port}")
    return port


def main() -> int:
    _configure_console()
    if sys.version_info < MIN_PYTHON:
        raise SystemExit(
            f"需要 Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]}+，"
            f"当前是 {sys.version.split()[0]}"
        )

    python = _ensure_venv()
    if not _deps_ready(python):
        _install_deps(python)

    if "--check" in sys.argv[1:]:
        print(f"环境就绪: {python}")
        return 0

    port = _port()
    print(f"AlphaIO 产品测试台: http://127.0.0.1:{port}")
    print("配置文件: var/config.json；Ctrl+C 停止")
    command = [
        str(python), "-m", "uvicorn", "app.main:app",
        "--host", "127.0.0.1", "--port", str(port),
    ]
    try:
        return subprocess.call(command, cwd=ROOT)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
