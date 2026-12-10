"""AlphaIO 产品元数据：UI 勾选项与 quota 字段的唯一来源。"""

from __future__ import annotations

from typing import Any

PRODUCTS: list[dict[str, Any]] = [
    {
        "kind": "l2",
        "label": "十档快照",
        "short": "L2",
        "shape": "tick",
        "quota_attr": "l2",
        "feature": "quote_l2_snap",
        "description": "盘口十档买卖价/量、最新价、成交额；订阅时回补 QUOTE_SNAP。",
    },
    {
        "kind": "trans",
        "label": "逐笔成交",
        "short": "Trans",
        "shape": "tick",
        "quota_attr": "trans",
        "feature": "quote_l2_trans",
        "description": "逐笔成交明细：价格、数量、成交额、买卖方向、买卖单号。",
    },
    {
        "kind": "order",
        "label": "逐笔委托",
        "short": "Order",
        "shape": "tick",
        "quota_attr": "order",
        "feature": "quote_l2_order",
        "description": "逐笔委托明细：价格、数量、方向、委托序号、委托类型。",
    },
    {
        "kind": "fenshi",
        "label": "分时价格",
        "short": "分时价",
        "shape": "curve",
        "quota_attr": "fenshi",
        "feature": "quote_fenshi_price",
        "description": "分时点：ts、price、avg；SNAP 整段、DELTA 按 ts 合并。",
    },
    {
        "kind": "fenshi_vol",
        "label": "分时量额",
        "short": "分时量",
        "shape": "curve",
        "quota_attr": "fenshi_vol",
        "feature": "quote_fenshi_vol",
        "description": "分时量额：ts、volume、turnover、color；不含 price。",
    },
    {
        "kind": "mf_range",
        "label": "区间主力",
        "short": "MF Range",
        "shape": "curve",
        "quota_attr": "mf_range",
        "feature": "quote_mf_range",
        "description": "开盘累计水位：成交额、换手、主力买卖/净额、异动次数、四档单量。",
    },
]

PRODUCT_BY_KIND = {p["kind"]: p for p in PRODUCTS}
KINDS = tuple(PRODUCT_BY_KIND)
QUOTA_ATTR = {p["kind"]: p["quota_attr"] for p in PRODUCTS}


def quota_map(quotas: Any) -> dict[str, int]:
    if quotas is None:
        return {kind: 0 for kind in KINDS}
    return {kind: int(getattr(quotas, attr, 0) or 0) for kind, attr in QUOTA_ATTR.items()}
