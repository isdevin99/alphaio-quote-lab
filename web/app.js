const $ = (id) => document.getElementById(id);
const state = {
  status: null,
  products: [],
  selected: new Set(),
  initialized: false,
  l2Symbol: "",
  mfSymbol: "",
  mfStart: "",
  mfEnd: "",
  mfBusy: false,
};

const STATE_LABEL = {
  idle: "未连接",
  connecting: "连接中",
  authenticating: "鉴权中",
  ready: "已鉴权",
  subscribed: "订阅中",
  closed: "连接关闭",
  disconnected: "已断开",
  error: "错误",
};

const PRODUCT_LABEL = {
  l2: "十档快照",
  trans: "逐笔成交",
  order: "逐笔委托",
  fenshi: "分时价格",
  fenshi_vol: "分时量额",
  mf_range: "区间主力",
};

const Q_LABEL = {
  l2: "L2 十档", trans: "Trans", order: "Order",
  fenshi: "Fenshi", fenshi_vol: "FenshiVol", mf_range: "MF Range",
};

function esc(v) {
  return String(v ?? "").replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[ch]));
}
function num(v, digits = 2) {
  const n = Number(v);
  return Number.isFinite(n) ? n.toFixed(digits) : "—";
}
function int(v) {
  const n = Number(v);
  return Number.isFinite(n) ? Math.round(n).toLocaleString("zh-CN") : "—";
}
function clock(q) {
  if (q?.time) {
    const s = String(q.time).padStart(9, "0");
    return `${s.slice(0, 2)}:${s.slice(2, 4)}:${s.slice(4, 6)}`;
  }
  if (q?.ts) {
    const d = new Date(Number(q.ts));
    return d.toLocaleTimeString("zh-CN", { hour12: false });
  }
  return "—";
}
function tsLabel(ts) {
  const n = Number(ts);
  if (!Number.isFinite(n) || n <= 0) return "—";
  const s = String(Math.floor(n)).padStart(9, "0");
  return `${s.slice(0, 2)}:${s.slice(2, 4)}:${s.slice(4, 6)}`;
}
function topicTs(kind, ts) {
  if (!ts) return "—";
  if (kind === "fenshi" || kind === "fenshi_vol" || kind === "mf_range") return tsLabel(ts);
  const n = Number(ts);
  if (!Number.isFinite(n)) return "—";
  return new Date(n).toLocaleTimeString("zh-CN", { hour12: false });
}
async function api(path, options) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...options });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.detail || `${res.status} ${res.statusText}`);
  return body;
}

function setPill(stateName) {
  const pill = $("state-pill");
  pill.textContent = STATE_LABEL[stateName] || stateName || "—";
  pill.className = `pill pill-${stateName || "idle"}`;
}

function renderProducts() {
  const box = $("products");
  const hasLease = Boolean(state.status?.lease);
  box.innerHTML = state.products.map((p) => {
    const off = hasLease && !p.quota;
    const checked = state.selected.has(p.kind);
    return `<label class="product ${off ? "disabled" : ""}">
      <input type="checkbox" data-kind="${esc(p.kind)}" ${checked ? "checked" : ""} />
      <div>
        <div class="name">${esc(p.label)} <span class="muted">· ${esc(p.feature)}</span></div>
        <div class="desc">${esc(p.description)}</div>
      </div>
      <span class="badge ${off ? "off" : ""}">${off ? "未开通" : `quota ${p.quota}`}</span>
    </label>`;
  }).join("");
  box.querySelectorAll("input[data-kind]").forEach((input) => {
    input.addEventListener("change", () => {
      if (input.checked) state.selected.add(input.dataset.kind);
      else state.selected.delete(input.dataset.kind);
    });
  });
}

function applyConfigToForm(config, force = false) {
  if (!config) return;
  if (force || !state.initialized) {
    $("device").value = config.device_id || "";
    $("symbols").value = (config.symbols || []).join(",");
    state.selected = new Set(config.features || []);
    state.initialized = true;
  }
  $("key-hint").textContent = config.has_key
    ? `已保存 ${config.key_hint}；输入新 key 可替换，留空保持不变`
    : "尚未保存 activationKey";
}

function quotaGrid() {
  const quotas = state.status?.quotas || {};
  $("quota-grid").innerHTML = Object.keys(Q_LABEL).map((kind) => {
    const n = Number(quotas[kind] || 0);
    return `<div class="quota ${n ? "" : "off"}">
      <div class="k">${esc(Q_LABEL[kind])}</div><div class="v">${n}</div>
    </div>`;
  }).join("");
}

function statGrid() {
  const stats = state.status?.stats || {};
  $("stats-grid").innerHTML = Object.keys(PRODUCT_LABEL).map((kind) => {
    const s = stats[kind] || {};
    return `<div class="stat">
      <div class="k"><span>${esc(PRODUCT_LABEL[kind])}</span><span>${esc(kind)}</span></div>
      <div class="nums">帧 ${int(s.frames)} · 点 ${int(s.points)}${s.snaps ? ` · SNAP ${int(s.snaps)}` : ""}</div>
      <div class="nums">最后 ${esc(s.last_at || "—")}</div>
    </div>`;
  }).join("");
}

function renderTopicStats() {
  const box = $("topic-stats");
  if (!box) return;
  const rows = state.status?.topics || [];
  if (!rows.length) {
    box.innerHTML = '<div class="empty">未订阅 topic</div>';
    return;
  }
  box.innerHTML = `<table><thead><tr><th>Topic</th><th>帧</th><th>点</th><th>SNAP</th>
    <th>最后数据</th><th>最后收到</th><th>状态</th></tr></thead><tbody>
    ${rows.map((r) => {
      const points = Number(r.points) || 0;
      const frames = Number(r.frames) || 0;
      const snaps = Number(r.snaps) || 0;
      const hasData = points > 0;
      const gotFrame = frames > 0 || snaps > 0;
      const label = hasData ? "有数据" : (gotFrame ? "空帧" : "等待数据");
      const cls = hasData ? "ok" : (gotFrame ? "wait" : "idle");
      return `<tr>
        <td>${esc(r.topic)}</td>
        <td>${int(r.frames)}</td>
        <td>${int(r.points)}</td>
        <td>${int(r.snaps)}</td>
        <td>${esc(topicTs(r.kind, r.last_ts))}</td>
        <td>${esc(r.last_at || "—")}</td>
        <td><span class="badge ${cls}">${label}</span></td>
      </tr>`;
    }).join("")}
  </tbody></table>`;
}

function ensureSelectors() {
  const symbols = state.status?.config?.symbols || [];
  const fill = (id, current) => {
    const sel = $(id);
    if (!sel) return;
    const prev = current || sel.value;
    sel.innerHTML = symbols.map((s) => `<option value="${esc(s)}">${esc(s)}</option>`).join("");
    if (prev && symbols.includes(prev)) sel.value = prev;
    else if (symbols.length) sel.value = symbols[0];
  };
  fill("l2-symbol", state.l2Symbol);
  fill("mf-symbol", state.mfSymbol);
  state.l2Symbol = $("l2-symbol").value;
  state.mfSymbol = $("mf-symbol").value;
}

function renderL2() {
  const box = $("l2-view");
  const symbol = state.l2Symbol || (state.status?.config?.symbols || [])[0];
  if (!symbol) { box.innerHTML = '<div class="empty">先配置股票代码</div>'; return; }
  const topic = `l2.${symbol}`;
  const raw = state.status?.l2_raw?.[topic];
  const last = state.status?.latest?.[topic];
  if (!raw && !last) {
    box.innerHTML = `<div class="empty">${esc(topic)} 等待 QUOTE_SNAP…</div>`;
    return;
  }
  const asks = raw?.ask_price || [];
  const askVol = raw?.ask_vol || [];
  const askOrders = raw?.ask_num_orders || [];
  const bids = raw?.bid_price || [];
  const bidVol = raw?.bid_vol || [];
  const bidOrders = raw?.bid_num_orders || [];
  const maxVol = Math.max(1, ...askVol, ...bidVol);
  const bar = (v) => `<span class="depth-bar" style="width:${Math.max(2, Math.round((Number(v) || 0) / maxVol * 70))}px"></span>`;
  const askRows = [...asks.keys()].reverse().map((i) => `<tr>
    <td class="ask">卖${i + 1}</td><td class="ask">${num(asks[i])}</td><td>${int(askVol[i])}</td>
    <td>${int(askOrders[i])}</td><td>${bar(askVol[i])}</td></tr>`).join("");
  const bidRows = [...bids.keys()].map((i) => `<tr>
    <td class="bid">买${i + 1}</td><td class="bid">${num(bids[i])}</td><td>${int(bidVol[i])}</td>
    <td>${int(bidOrders[i])}</td><td>${bar(bidVol[i])}</td></tr>`).join("");
  box.innerHTML = `
    <div class="curve-meta" style="margin-bottom:8px">
      <span>${esc(topic)} · 最新 ${num(raw?.last ?? last?.last)}</span>
      <span>成交额 ${int(raw?.turnover ?? last?.turnover)} · 总量 ${int(raw?.volume ?? last?.volume)}</span>
    </div>
    <table><thead><tr><th>档位</th><th>价格</th><th>数量</th><th>委托数</th><th>深度</th></tr></thead>
    <tbody>${askRows}${bidRows || '<tr><td colspan="5" class="empty">十档数组等待 SNAP</td></tr>'}</tbody></table>`;
}

function renderTicks() {
  const box = $("ticks-view");
  const ticks = state.status?.ticks || {};
  const accepted = state.status?.accepted || [];
  const active = new Set(accepted.length ? accepted : (state.status?.effective_topics || []));
  const rows = [];
  for (const [topic, items] of Object.entries(ticks)) {
    const kind = topic.split(".")[0];
    if (kind !== "trans" && kind !== "order") continue;
    if (!active.has(topic)) continue;
    for (const q of items) rows.push({ topic, kind, q });
  }
  rows.sort((a, b) => Number(b.q.ts || 0) - Number(a.q.ts || 0));
  if (!rows.length) { box.innerHTML = '<div class="empty">等待逐笔数据…</div>'; return; }
  box.innerHTML = `<table><thead><tr><th>时间</th><th>产品</th><th>代码</th><th>价格</th>
    <th>数量</th><th>成交额</th><th>方向</th><th>委托/序号</th></tr></thead><tbody>
    ${rows.slice(0, 30).map(({ topic, kind, q }) => `<tr>
      <td>${esc(clock(q))}</td><td>${esc(PRODUCT_LABEL[kind] || kind)}</td>
      <td>${esc(topic.split(".")[1] || "")}</td><td>${num(q.price ?? q.last)}</td>
      <td>${int(q.volume)}</td><td>${int(q.turnover)}</td><td>${esc(q.bs_flag || "—")}</td>
      <td>${esc(q.order_no ?? q.index ?? "—")}</td></tr>`).join("")}
    </tbody></table>`;
}

function sparkline(items, field, className) {
  if (!Array.isArray(items) || items.length < 2) return '<div class="empty" style="padding:8px 0">等待曲线点…</div>';
  const vals = items.map((p) => Number(p[field])).filter((v) => Number.isFinite(v));
  if (vals.length < 2) return '<div class="empty" style="padding:8px 0">字段为空</div>';
  const min = Math.min(...vals), max = Math.max(...vals);
  const span = max - min || 1;
  const w = 320, h = 46, pad = 2;
  const pts = vals.map((v, i) => `${pad + (i * (w - pad * 2)) / (vals.length - 1)},${h - pad - ((v - min) / span) * (h - pad * 2)}`).join(" ");
  return `<svg class="spark" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none"><polyline class="${className}" fill="none" stroke="currentColor" stroke-width="1.4" points="${pts}"/></svg>`;
}

function renderCurves() {
  const box = $("curve-view");
  const symbols = state.status?.config?.symbols || [];
  const latest = state.status?.latest || {};
  const curves = state.status?.curves || {};
  const cards = [];
  for (const symbol of symbols) {
    for (const kind of ["fenshi", "fenshi_vol"]) {
      const topic = `${kind}.${symbol}`;
      const last = latest[topic];
      const points = curves[topic] || [];
      const title = `${PRODUCT_LABEL[kind]} · ${symbol}`;
      if (kind === "fenshi") {
        cards.push(`<div class="curve-card"><h3>${esc(title)}</h3>
          <div class="curve-meta"><span>价格 ${num(last?.price)}</span><span>均价 ${num(last?.avg)}</span></div>
          <div style="color:#4ea1ff">${sparkline(points, "price", "price")}</div></div>`);
      } else {
        cards.push(`<div class="curve-card"><h3>${esc(title)}</h3>
          <div class="curve-meta"><span>量 ${int(last?.volume)}</span><span>额 ${int(last?.turnover)}</span></div>
          <div style="color:#31c48d">${sparkline(points, "turnover", "vol")}</div></div>`);
      }
    }
  }
  box.innerHTML = cards.join("") || '<div class="empty">等待分时曲线…</div>';
}

async function refreshMf() {
  const symbol = state.mfSymbol || (state.status?.config?.symbols || [])[0];
  if (!symbol) return;
  try {
    const qs = new URLSearchParams();
    if (state.mfStart) qs.set("start_ts", state.mfStart);
    if (state.mfEnd) qs.set("end_ts", state.mfEnd);
    const data = await api(`/api/mf-range/${symbol}?${qs}`);
    renderMf(data);
  } catch (err) {
    $("mf-view").innerHTML = `<div class="empty">${esc(err.message)}</div>`;
  }
}

function renderMf(data) {
  const points = data.points || [];
  const fill = (id, current) => {
    const sel = $(id);
    const prev = current || sel.value;
    sel.innerHTML = points.map((p) => `<option value="${p.ts}">${tsLabel(p.ts)}</option>`).join("");
    const values = points.map((p) => String(p.ts));
    if (prev && values.includes(String(prev))) sel.value = String(prev);
    else if (points.length) sel.value = String(points[points.length - 1].ts);
  };
  fill("mf-start", state.mfStart);
  fill("mf-end", state.mfEnd);
  state.mfStart = $("mf-start").value;
  state.mfEnd = $("mf-end").value;
  const latest = data.latest;
  if (!latest) { $("mf-view").innerHTML = '<div class="empty">等待 mf_range 曲线…</div>'; return; }
  const field = (k, label, v, cls = "") => `<div class="mf-cell ${cls}"><div class="k">${esc(label)}</div>
    <div class="v">${v}</div></div>`;
  const money = (v) => Number.isFinite(Number(v)) ? `${(Number(v) / 1e4).toFixed(2)}万` : "—";
  const diff = data.diff;
  $("mf-view").innerHTML = `
    <div class="mf-grid">
      ${field("turnover", "成交额", money(latest.turnover))}
      ${field("turnoverRatio", "换手", latest.turnoverRatio == null ? "—" : `${num(latest.turnoverRatio)}%`)}
      ${field("mainNet", "主力净额", money(latest.mainNet))}
      ${field("mainBuy", "主力买入", money(latest.mainBuy))}
      ${field("mainSell", "主力卖出", money(latest.mainSell))}
      ${field("changCount", "异动次数", int(latest.changCount))}
      ${field("chipLarge", "大单 >50万", money(latest.chipLarge))}
      ${field("chipSmallest", "小单 <10万", money(latest.chipSmallest))}
    </div>
    ${diff ? `<div class="mf-grid">
      ${field("diffTurnover", "区间成交额", money(diff.turnover), "mf-diff")}
      ${field("diffMainNet", "区间主力净额", money(diff.mainNet), "mf-diff")}
      ${field("diffMainBuy", "区间主力买入", money(diff.mainBuy), "mf-diff")}
      ${field("diffMainSell", "区间主力卖出", money(diff.mainSell), "mf-diff")}
    </div>` : ""}
    <div class="muted small">共 ${data.count} 点 · 起点 ${tsLabel(data.left?.ts)} · 终点 ${tsLabel(data.right?.ts)}</div>`;
}

function renderEvents() {
  const events = state.status?.events || [];
  $("events").innerHTML = events.length ? events.slice().reverse().map((e) => `<div class="event ${esc(e.level)}">
    <span class="t">${esc(e.at)}</span><span class="lvl">${esc(e.level)}</span><span class="msg">${esc(e.text)}</span>
  </div>`).join("") : '<div class="empty">暂无事件</div>';
}

function renderStatus() {
  const status = state.status;
  if (!status) return;
  setPill(status.state);
  $("lease-line").textContent = status.lease
    ? `lease ${status.lease.lease_id || "—"} · 有效至 ${status.lease.valid_until || "—"}`
    : "尚未 AUTH_OK";
  const err = $("error-box");
  if (status.error) { err.textContent = status.error; err.classList.remove("hidden"); }
  else err.classList.add("hidden");
  $("last-frame").textContent = status.last_frame_at ? `最后帧 ${status.last_frame_at}` : "—";
  quotaGrid();
  statGrid();
  renderTopicStats();
  ensureSelectors();
  renderL2();
  renderTicks();
  renderCurves();
  renderEvents();
  const accepted = (status.accepted || []).length;
  const rejected = (status.rejected || []).length;
  $("topic-line").textContent =
    `生效 topic ${status.effective_topics?.length || 0} · accepted ${accepted}${rejected ? ` · rejected ${rejected}` : ""}` +
    (rejected ? `：${status.rejected.map((r) => `${r.topic}(${r.code})`).join(", ")}` : "");
  if (status.quotas) refreshMf();
}

async function refresh() {
  try {
    const status = await api("/api/status");
    state.status = status;
    if (!state.products.length || JSON.stringify(state.products.map((p) => p.kind)) !==
        JSON.stringify((status.products || []).map((p) => p.kind))) {
      state.products = status.products || [];
      renderProducts();
    } else {
      state.products = status.products || [];
      renderProducts();
    }
    applyConfigToForm(status.config, false);
    renderStatus();
  } catch (err) {
    setPill("error");
    $("error-box").textContent = err.message;
    $("error-box").classList.remove("hidden");
  }
}

async function save() {
  const payload = {
    device_id: $("device").value.trim(),
    symbols: $("symbols").value.trim(),
    features: [...state.selected],
  };
  const key = $("key").value.trim();
  if (key) payload.activation_key = key;
  try {
    const result = await api("/api/config", { method: "POST", body: JSON.stringify(payload) });
    $("key").value = "";
    state.status = result.status;
    applyConfigToForm(result.status.config, true);
    renderStatus();
    if (result.status.error) throw new Error(result.status.error);
  } catch (err) {
    $("error-box").textContent = err.message;
    $("error-box").classList.remove("hidden");
  }
}

async function connect() {
  try {
    const result = await api("/api/connect", { method: "POST" });
    state.status = result.status;
    renderStatus();
  } catch (err) { alert(err.message); }
}
async function disconnect() {
  try {
    const result = await api("/api/disconnect", { method: "POST" });
    state.status = result.status;
    renderStatus();
  } catch (err) { alert(err.message); }
}

$("save").addEventListener("click", save);
$("connect").addEventListener("click", connect);
$("disconnect").addEventListener("click", disconnect);
$("l2-symbol").addEventListener("change", (e) => { state.l2Symbol = e.target.value; renderL2(); });
$("mf-symbol").addEventListener("change", (e) => {
  state.mfSymbol = e.target.value; state.mfStart = ""; state.mfEnd = ""; refreshMf();
});
$("mf-start").addEventListener("change", (e) => { state.mfStart = e.target.value; refreshMf(); });
$("mf-end").addEventListener("change", (e) => { state.mfEnd = e.target.value; refreshMf(); });

refresh();
setInterval(refresh, 2000);
