"""AlphaIO 产品测试台：配置页 + 单 TCP SDK worker。"""

from __future__ import annotations

import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .products import KINDS
from .store import LabConfig, load_config, save_config
from .worker import LabWorker

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"


@asynccontextmanager
async def lifespan(app: FastAPI):
    worker = LabWorker(load_config())
    app.state.worker = worker
    await worker.start()
    try:
        yield
    finally:
        await worker.close()


app = FastAPI(title="AlphaIO 产品测试台", version="0.1.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=WEB), name="static")


def _symbols(raw: Any) -> list[str]:
    if isinstance(raw, str):
        parts = re.split(r"[,，\s]+", raw)
    elif isinstance(raw, list):
        parts = [str(x) for x in raw]
    else:
        raise HTTPException(422, "symbols 必须是逗号分隔字符串或数组")
    out: list[str] = []
    for part in parts:
        code = re.sub(r"\.(SH|SZ|BJ)$", "", part.strip(), flags=re.I)
        if not code:
            continue
        if not re.fullmatch(r"\d{6}", code):
            raise HTTPException(422, f"非法股票代码: {part}")
        if code not in out:
            out.append(code)
    if not out:
        raise HTTPException(422, "至少需要一个股票代码")
    return out


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(WEB / "index.html")


@app.get("/api/status")
def status() -> dict[str, Any]:
    return app.state.worker.status()


@app.post("/api/config")
async def save(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    worker: LabWorker = app.state.worker
    current = worker.config
    key = payload.get("activation_key")
    if key is None or str(key).strip() == "":
        key = current.activation_key
    else:
        key = str(key).strip()
    device_id = str(payload.get("device_id") or current.device_id).strip()
    features = payload.get("features")
    if features is None:
        features = current.features
    if not isinstance(features, list):
        raise HTTPException(422, "features 必须是数组")
    features = [str(f) for f in features if str(f) in KINDS]
    symbols = _symbols(payload.get("symbols", current.symbols))
    config = LabConfig(
        activation_key=key,
        device_id=device_id,
        symbols=symbols,
        features=features,
        host=str(payload.get("host") or current.host),
        port=int(payload.get("port") or current.port),
    )
    save_config(config)
    return {"status": await worker.apply(config)}


@app.post("/api/connect")
async def connect() -> dict[str, Any]:
    worker: LabWorker = app.state.worker
    return {"status": await worker.apply(worker.config)}


@app.post("/api/disconnect")
async def disconnect() -> dict[str, Any]:
    worker: LabWorker = app.state.worker
    return {"status": await worker.disconnect()}


@app.get("/api/mf-range/{symbol}")
def mf_range(
    symbol: str,
    start_ts: int | None = Query(default=None),
    end_ts: int | None = Query(default=None),
) -> dict[str, Any]:
    if not re.fullmatch(r"\d{6}", symbol):
        raise HTTPException(422, "symbol 必须是 6 位代码")
    return app.state.worker.mf_range(symbol, start_ts, end_ts)
