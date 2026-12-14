"""AlphaIO 产品测试 worker：唯一 TCP 连接、AUTH 配额、勾选订阅与实时数据缓存。"""

from __future__ import annotations

import asyncio
import dataclasses
import time
from collections import deque
from datetime import datetime
from typing import Any

from hps_quote_client import (
    CurveDeltaPayload,
    CurveSnapPayload,
    QuoteClient,
    QuotePayload,
    QuoteSnapPayload,
    diff_mf_range_points,
    last_mf_range_point,
)

from .products import KINDS, PRODUCTS, QUOTA_ATTR, quota_map
from .store import LabConfig, load_config

MAX_EVENTS = 80
MAX_TICKS = 300
MAX_CURVE_POINTS = 3000


class LabQuoteClient(QuoteClient):
    """官方 SDK 的连接/鉴权/重连之上，保留原始 frame 以读取十档数组。"""

    def __init__(self, *args: Any, raw_sink, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._raw_sink = raw_sink

    def _handle(self, frame) -> None:  # type: ignore[override]
        try:
            name = getattr(getattr(frame, "type", None), "name", "")
            payload = getattr(frame, "payload", None)
            if isinstance(payload, dict):
                self._raw_sink(name, payload)
        except Exception:  # noqa: BLE001 - raw hook 不能影响 SDK 主流程
            pass
        return super()._handle(frame)


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _kind_of(topic: str) -> str:
    return topic.split(".", 1)[0] if topic else ""


class LabWorker:
    def __init__(self, config: LabConfig | None = None) -> None:
        self.config = config or load_config()
        self._client: LabQuoteClient | None = None
        self._lock = asyncio.Lock()
        self._generation = 0
        self._closing = False
        self.state = "idle"
        self.error = ""
        self.lease: dict[str, Any] | None = None
        self.quotas: dict[str, int] = {kind: 0 for kind in KINDS}
        self.effective_topics: list[str] = []
        self.accepted: list[str] = []
        self.rejected: list[dict[str, str]] = []
        self.started_at: str | None = None
        self.last_frame_at: str | None = None
        self.stats: dict[str, dict[str, Any]] = {
            kind: {"frames": 0, "points": 0, "snaps": 0, "last_ts": None, "last_at": None}
            for kind in KINDS
        }
        self.latest: dict[str, Any] = {}
        self.topic_stats: dict[str, dict[str, Any]] = {}
        self.l2_raw: dict[str, dict[str, Any]] = {}
        self.ticks: dict[str, deque] = {}
        self.curves: dict[str, dict[int, dict[str, Any]]] = {}
        self.events: deque[dict[str, str]] = deque(maxlen=MAX_EVENTS)

    # ── lifecycle ─────────────────────────────────────────────────────

    async def start(self) -> None:
        if self.config.activation_key:
            await self.apply(self.config)
        else:
            self._event("info", "未配置 activationKey，等待页面保存")

    async def close(self) -> None:
        self._closing = True
        async with self._lock:
            await self._close_client()
            self.state = "closed"

    async def apply(self, config: LabConfig) -> dict[str, Any]:
        async with self._lock:
            self.config = config
            self._generation += 1
            gen = self._generation
            await self._close_client()
            self.error = ""
            self.lease = None
            self.quotas = {kind: 0 for kind in KINDS}
            self.effective_topics = []
            self.accepted = []
            self.rejected = []
            had_data = self.last_frame_at is not None
            self._reset_runtime()
            if had_data:
                self._event("info", "已清空上一轮缓存与统计")
            if not config.activation_key:
                self.state = "idle"
                self._event("info", "未配置 activationKey")
                return self.status()
            self.state = "connecting"
            self._event("info", f"连接 {config.host}:{config.port} ...")
            client = LabQuoteClient(
                host=config.host,
                port=config.port,
                auth={
                    "activationKey": config.activation_key,
                    "deviceId": config.device_id,
                },
                auto_reconnect=True,
                raw_sink=lambda name, payload: self._on_raw(gen, name, payload),
            )
            self._client = client
            self._register(gen, client)
            try:
                lease = await client.connect()
                if gen != self._generation:
                    return self.status()
                # authOk 事件已在 connect() 返回前更新 lease/quotas。
                topics = self._build_topics()
                self.effective_topics = topics
                if not topics:
                    self.state = "ready"
                    self._event("warning", "没有可订阅的 topic：请检查权限与勾选")
                    return self.status()
                ack = await client.subscribe(topics)
                if gen != self._generation:
                    return self.status()
                self.accepted = list(ack.accepted)
                self.rejected = [
                    {"topic": r.topic, "code": r.code, "message": r.message}
                    for r in ack.rejected
                ]
                self.state = "subscribed" if ack.accepted else "ready"
                self.started_at = _now()
                self._event(
                    "success",
                    f"已订阅 {len(ack.accepted)} 个 topic"
                    + (f"，拒绝 {len(ack.rejected)} 个" if ack.rejected else ""),
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - 页面需要看到失败原因
                self.state = "error"
                self.error = str(exc)
                self._event("error", f"连接/订阅失败: {exc}")
                await self._close_client()
            return self.status()

    async def disconnect(self) -> dict[str, Any]:
        async with self._lock:
            self._generation += 1
            await self._close_client()
            self.state = "disconnected"
            self._event("info", "已断开")
            return self.status()

    async def _close_client(self) -> None:
        client = self._client
        self._client = None
        if client is not None:
            try:
                await client.close()
            except Exception:  # noqa: BLE001
                pass

    def _reset_runtime(self) -> None:
        """切换配置/重连时清空上一轮数据，避免旧 topic 污染统计与页面。"""
        self.stats = {
            kind: {"frames": 0, "points": 0, "snaps": 0, "last_ts": None, "last_at": None}
            for kind in KINDS
        }
        self.topic_stats = {}
        self.latest = {}
        self.l2_raw = {}
        self.ticks = {}
        self.curves = {}
        self.started_at = None
        self.last_frame_at = None

    # ── SDK events ────────────────────────────────────────────────────

    def _register(self, gen: int, client: LabQuoteClient) -> None:
        def guard(fn):
            def call(*args):
                if gen == self._generation:
                    fn(*args)
            return call

        client.on("state", guard(lambda s: self._set_state(s)))
        client.on("authOk", guard(lambda lease: self._apply_lease(lease)))
        client.on("authFail", guard(lambda fail: self._on_auth_fail(gen, fail)))
        client.on("subAck", guard(self._on_sub_ack))
        client.on("quote", guard(lambda q: self._on_quote(gen, q)))
        client.on("quoteSnap", guard(lambda s: self._on_quote_snap(gen, s)))
        client.on("curveSnap", guard(lambda s: self._on_curve_snap(gen, s)))
        client.on("curveDelta", guard(lambda d: self._on_curve_delta(gen, d)))
        client.on("kick", guard(lambda k: self._event("warning", f"KICK {k.reason} {k.message or ''}".strip())))
        client.on("error", guard(lambda e: self._event("error", f"SDK: {e}")))
        client.on("close", guard(lambda: self._on_close(gen)))

    def _set_state(self, state: str) -> None:
        self.state = state
        self._event("info", f"状态 → {state}")

    def _apply_lease(self, lease) -> None:
        self.lease = {
            "lease_id": lease.lease_id,
            "valid_until": lease.valid_until,
            "heartbeat_interval_sec": lease.heartbeat_interval_sec,
            "device_id": lease.device_id,
        }
        self.quotas = quota_map(lease.stream_quotas)
        self._event("info", "AUTH_OK：" + "，".join(f"{k}={v}" for k, v in self.quotas.items()))

    def _on_auth_fail(self, gen: int, fail) -> None:
        if gen != self._generation:
            return
        self.state = "error"
        self.error = f"{fail.code}: {fail.message}"
        self._event("error", f"AUTH_FAIL {self.error}")

    def _on_sub_ack(self, ack) -> None:
        self.accepted = list(ack.accepted)
        self.rejected = [
            {"topic": r.topic, "code": r.code, "message": r.message} for r in ack.rejected
        ]

    def _on_raw(self, gen: int, name: str, payload: dict[str, Any]) -> None:
        if gen != self._generation or name not in ("QUOTE", "QUOTE_SNAP", "QUOTE_BATCH"):
            return
        items = payload.get("items")
        item = items[0] if isinstance(items, list) and items else payload
        topic = str(item.get("topic") or payload.get("topic") or "")
        if topic.startswith("l2."):
            self.l2_raw[topic] = item

    def _topic_stat(self, topic: str) -> dict[str, Any]:
        return self.topic_stats.setdefault(
            topic,
            {"frames": 0, "points": 0, "snaps": 0, "last_ts": None, "last_at": None},
        )

    @staticmethod
    def _mark(stat: dict[str, Any], points: int, snap: bool,
              last_ts: int | None, now: str) -> None:
        stat["frames"] += 1
        stat["points"] += points
        if snap:
            stat["snaps"] += 1
        stat["last_at"] = now
        if last_ts is not None:
            stat["last_ts"] = last_ts

    def _touch(self, kind: str, topic: str, points: int, snap: bool = False,
               last_ts: int | None = None) -> None:
        now = _now()
        stat = self.stats.get(kind)
        if stat is not None:
            self._mark(stat, points, snap, last_ts, now)
        self._mark(self._topic_stat(topic), points, snap, last_ts, now)
        self.last_frame_at = now

    def _snap(self, kind: str, topic: str, last_ts: int | None = None) -> None:
        """QUOTE_SNAP 只记 SNAP 帧，不记帧/点，避免与随后逐条 quote 重复计数。"""
        now = _now()
        for stat in (self.stats.get(kind), self._topic_stat(topic)):
            if stat is None:
                continue
            stat["snaps"] += 1
            stat["last_at"] = now
            if last_ts is not None:
                stat["last_ts"] = last_ts
        self.last_frame_at = now

    def _on_quote(self, gen: int, quote: QuotePayload) -> None:
        if gen != self._generation:
            return
        kind = _kind_of(quote.topic)
        self._touch(kind, quote.topic, 1, last_ts=quote.ts)
        item = dataclasses.asdict(quote)
        self.latest[quote.topic] = item
        dq = self.ticks.setdefault(quote.topic, deque(maxlen=MAX_TICKS))
        dq.append(item)

    def _on_quote_snap(self, gen: int, snap: QuoteSnapPayload) -> None:
        if gen != self._generation:
            return
        kind = _kind_of(snap.topic)
        last = snap.items[-1] if snap.items else None
        self._snap(kind, snap.topic, last.ts if last is not None else None)
        if last is not None:
            self.latest[snap.topic] = dataclasses.asdict(last)

    def _on_curve_snap(self, gen: int, snap: CurveSnapPayload) -> None:
        if gen != self._generation:
            return
        kind = _kind_of(snap.topic)
        points = self.curves.setdefault(snap.topic, {})
        points.clear()
        for item in snap.items:
            ts = _ts(item)
            if ts is not None:
                points[ts] = item
        last_ts = max(points) if points else None
        self._touch(kind, snap.topic, len(snap.items), snap=True, last_ts=last_ts)
        if points:
            self.latest[snap.topic] = points[last_ts]

    def _on_curve_delta(self, gen: int, delta: CurveDeltaPayload) -> None:
        if gen != self._generation:
            return
        kind = _kind_of(delta.topic)
        points = self.curves.setdefault(delta.topic, {})
        for item in delta.items:
            ts = _ts(item)
            if ts is not None:
                points[ts] = item
        if len(points) > MAX_CURVE_POINTS:
            for ts in sorted(points)[: len(points) - MAX_CURVE_POINTS]:
                points.pop(ts, None)
        last_ts = max(points) if points else None
        self._touch(kind, delta.topic, len(delta.items), last_ts=last_ts)
        if points:
            self.latest[delta.topic] = points[last_ts]

    def _on_close(self, gen: int) -> None:
        if gen != self._generation:
            return
        if not self._closing and self.state not in ("error", "disconnected"):
            self.state = "closed"
            self._event("warning", "连接已关闭，SDK 将自动重连")

    # ── derived ──────────────────────────────────────────────────────

    def _topic_rows(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for topic in (self.accepted or self.effective_topics):
            row: dict[str, Any] = {"topic": topic, "kind": _kind_of(topic)}
            row.update(
                {"frames": 0, "points": 0, "snaps": 0, "last_ts": None, "last_at": None}
            )
            row.update(self.topic_stats.get(topic, {}))
            rows.append(row)
        return rows

    def _build_topics(self) -> list[str]:
        topics: list[str] = []
        for kind in self.config.features:
            if kind not in KINDS:
                continue
            quota = int(self.quotas.get(kind, 0) or 0)
            if quota <= 0:
                continue
            for symbol in self.config.symbols[:quota]:
                topics.append(f"{kind}.{symbol}")
        return topics

    def mf_range(self, symbol: str, start_ts: int | None = None,
                 end_ts: int | None = None) -> dict[str, Any]:
        topic = f"mf_range.{symbol}"
        points = self.curves.get(topic) or {}
        ordered = [points[ts] for ts in sorted(points)]
        latest = last_mf_range_point(ordered)
        left = ordered[0] if ordered else None
        right = latest
        if ordered and start_ts is not None:
            left = min(ordered, key=lambda p: abs(int(p.get("ts", 0)) - start_ts))
        if ordered and end_ts is not None:
            right = min(ordered, key=lambda p: abs(int(p.get("ts", 0)) - end_ts))
        diff = None
        if left is not None and right is not None:
            try:
                diff = diff_mf_range_points(left, right)
            except Exception:  # noqa: BLE001
                diff = None
        return {
            "topic": topic,
            "count": len(ordered),
            "points": ordered[-400:],
            "latest": latest,
            "left": left,
            "right": right,
            "diff": diff,
        }

    def status(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "error": self.error,
            "started_at": self.started_at,
            "last_frame_at": self.last_frame_at,
            "lease": self.lease,
            "quotas": self.quotas,
            "config": self.config.masked(),
            "products": [
                {**p, "quota": int(self.quotas.get(p["kind"], 0)),
                 "selected": p["kind"] in self.config.features}
                for p in PRODUCTS
            ],
            "effective_topics": self.effective_topics,
            "accepted": self.accepted,
            "rejected": self.rejected,
            "stats": self.stats,
            "topics": self._topic_rows(),
            "latest": self.latest,
            "l2_raw": self.l2_raw,
            "ticks": {topic: list(items)[-20:] for topic, items in self.ticks.items()},
            "curves": {
                topic: [points[ts] for ts in sorted(points)[-200:]]
                for topic, points in self.curves.items()
            },
            "events": list(self.events)[-40:],
        }

    def _event(self, level: str, text: str) -> None:
        self.events.append({"at": _now(), "level": level, "text": text})


def _ts(item: dict[str, Any]) -> int | None:
    try:
        value = int(item.get("ts") or 0)
    except (TypeError, ValueError):
        return None
    return value or None
