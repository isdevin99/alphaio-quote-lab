# AlphaIO 产品测试台

独立测试项目：用官方 Python SDK `alphaio-quote` 接入 AlphaIO quote-relay，验证六类产品与配额：

- 十档快照 `l2.*`
- 逐笔成交 `trans.*`
- 逐笔委托 `order.*`
- 分时价格 `fenshi.*`
- 分时量额 `fenshi_vol.*`
- 区间主力 `mf_range.*`（区间差分）

## 启动

要求 Python 3.11+，首次启动会自动创建 `.venv` 并安装依赖。前端是原生 HTML/CSS/JS，由 FastAPI 直接托管，不需要 Node/Vite。

唯一入口是 `run.py`，Windows / macOS / Linux 通用。

**Windows**

```bat
python run.py
```

**macOS / Linux**

```bash
python3 run.py
```

Windows 也可以使用 `py -3 run.py`。打开 <http://127.0.0.1:8020>。只想检查环境是否就绪可运行 `python run.py --check`。配置保存在 `var/config.json`（0600，不提交；Windows 的权限模型不同，请自行保护该文件）。

仓库自带脱敏示例 `var/config.example.json`，可复制为 `var/config.json` 后填入自己的 activationKey 与 deviceId，也可以直接在页面上填写。真实配置不会进入版本库。

> 示例中的 `device_id: "alphaio-quote-lab"` 仅用于本地演示，请勿在正式生产环境使用；正式环境请填写自己的设备 ID。

## 使用

1. 输入 activationKey 与 deviceId，点击「保存并连接」。
2. 连接成功后，页面按 `AUTH_OK.streamQuotas` 显示各产品 quota；quota 为 0 的项显示“未开通”。
3. 勾选要测试的产品与股票代码，保存后立即重连并按勾选项订阅。
4. 页面会显示每类产品的帧/点数、最后更新时间、SUB_ACK 拒绝原因、十档盘口、逐笔成交/委托、分时曲线，以及 `mf_range` 的末点与任意两点差分。
5. 「产品流量」下方的当前 topic 表逐条显示帧/点/SNAP、最后数据时间和状态（有数据 / 空帧 / 等待数据）；切换配置或重连会清空上一轮缓存与统计。
6. `QUOTE_SNAP` / `CURVE_SNAP` 只在订阅瞬间回补一次，之后只收实时 `QUOTE` / `CURVE_DELTA`；断线重连会重新补一次。

## 约束

- 一个 activationKey 同时只允许一条 TCP；本项目只维护一个 QuoteClient 实例，保存配置会先关闭旧连接再连新连接。
- 门户邮箱/密码不能用于 TCP AUTH；这里只使用 activationKey。
- 测试账号当前权限（2026-12-03 实测）：`l2=10, trans=10, order=10, fenshi=1600, fenshi_vol=1600, mf_range=10`。
- 协议 1.0.0（Tick V2 / Curve V2）：Tick 用 `t/s/px/qty/amt/seq/side`，L2 盘口在 `bk.ap/aq/an/bp/bq/bn`；Curve 点用 `s` + 短键（分时 `px/av`、量额 `qty/amt/c`、区间主力 `mb/ms/mn/amt/tr/cc/cl/cm/cs/ct`）。
- `alphaio-quote` 1.0.0 的 `L2TickV2.bk` 直接提供十档平行数组，本项目不再需要 raw SNAP hook；AUTH 由 SDK 自动携带 `protocolVersion: "1.0.0"`。
- 不把 activationKey 写入源码、README、日志或提交。

## 开通与咨询

- 官网推广链接：<https://www.diancha.vip/?promoterCode=P-XELH-5H68>
- 客服 QQ：**2419798599**（备注「实时」）

<img src="docs/kefu-qq.jpg" alt="客服 QQ 二维码" width="220">

使用中遇到报错，可以直接把代码、报错截图和数据文件发给客服，排查更快。实时行情按产品与监控数量开通，具体报价与试用请联系客服确认。

## SDK

```bash
pip install alphaio-quote==1.0.0
```

导入名 `hps_quote_client`；事件：`authOk`、`quote`、`quoteSnap`、`curveSnap`、`curveDelta`、`kick`、`error`。官方协议版本 1.0.0（Tick V2 / Curve V2）。
