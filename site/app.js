/* oakland/rent: client-side rendering of site/data/db.json */
(function () {
  "use strict";
  const $ = (s, el) => (el || document).querySelector(s);
  const app = $("#app");
  let DB = null;
  const state = { size: "all", range: "all", tab: "all", beds: "any", max: "", nb: "all", area: "core", shown: 40, bsize: "all", fsize: "", open: {}, ball: false,
    sort: { nb: ["median", "desc"], bld: ["nb", "asc"], units: ["price", "asc"] } };

  const fmt = n => n == null ? "—" : "$" + Math.round(n).toLocaleString();
  const day = d => { const [y, m, dd] = d.split("-").map(Number); return new Date(y, m - 1, dd); };
  const fmtDate = d => day(d).toLocaleDateString("en-US", { month: "short", day: "numeric" });
  const fmtDateY = d => day(d).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
  const fmtDay = d => day(d).toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });
  const sizeName = b => b == null ? "" : b === 0 ? "Studio" : b >= 3 ? "3+ bed" : b + " bed";
  const sizeKey = b => b == null ? null : b >= 3 ? "3" : String(Math.floor(b));
  const SIZES = [["all", "all sizes"], ["0", "studio"], ["1", "1 bed"], ["2", "2 bed"], ["3", "3+ bed"]];
  const shortOffer = t => { const m = /(up to )?(\d+|one|two|three|four|six|eight)\s*(weeks?|months?)\s*free/i.exec(t); return m ? m[0].replace(/\s+/g, " ") : t.length > 34 ? t.slice(0, 32).replace(/\s+\S*$/, "") + "…" : t; };
  const esc = s => String(s == null ? "" : s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const bmap = () => Object.fromEntries(DB.buildings.map(b => [b.id, b]));
  const bslug = () => Object.fromEntries(DB.buildings.map(b => [b.slug, b]));
  const unitLabel = (u, b) => `<b>${esc(b ? b.name : "")}</b>${u.n ? ` <span class="un">#${esc(u.n)}</span>` : ""}`;
  const unitHref = k => `#/u/${encodeURIComponent(k)}`;

  /* ---------- shared pieces ---------- */
  // A change in price. Only decreases get colour (red); increases stay black.
  const delta = d => d == null ? "" : d === 0 ? `<span class="d flat">= $0</span>` : `<span class="d ${d < 0 ? "down" : "up"}">${d < 0 ? "▼" : "▲"} ${fmt(Math.abs(d))}</span>`;
  // Sortable column headers. cols: [key, label, th class, first-click direction]; no direction = not sortable.
  const sortTh = (table, cols) => cols.map(([key, label, cls, dir]) => {
    const [k, d] = state.sort[table], on = k === key;
    return dir ? `<th class="${cls || ""}" aria-sort="${on ? (d === "asc" ? "ascending" : "descending") : "none"}"><button class="sort${on ? " on" : ""}" data-sort="${table}:${key}:${dir}" title="Sort by ${esc(label.toLowerCase())}"><span>${label}</span><span class="ar">${on ? (d === "asc" ? "↑" : "↓") : "↕"}</span></button></th>` : `<th class="${cls || ""}">${label}</th>`;
  }).join("");
  // Sort rows by the active column of a table; rows with no value always go last.
  const sortRows = (table, rows, vals) => {
    const [k, d] = state.sort[table], f = vals[k], sign = d === "asc" ? 1 : -1;
    return rows.slice().sort((a, b) => {
      const x = f(a), y = f(b);
      if (x == null || y == null) return (x == null) - (y == null);
      return sign * (typeof x === "string" ? x.localeCompare(y, undefined, { numeric: true, sensitivity: "base" }) : x - y);
    });
  };
  const wireSort = render => app.querySelectorAll("button[data-sort]").forEach(btn => btn.onclick = () => {
    const [t, k, dir] = btn.dataset.sort.split(":"), cur = state.sort[t];
    state.sort[t] = cur[0] === k ? [k, cur[1] === "asc" ? "desc" : "asc"] : [k, dir];
    render();
    const again = app.querySelector(`button[data-sort^="${t}:${k}:"]`); if (again) again.focus({ preventScroll: true });
  });
  const seg = (name, items, cur) => `<div class="seg" data-seg="${name}">${items.map(([k, l]) => `<button data-v="${k}" class="${k === cur ? "on" : ""}" aria-pressed="${k === cur}">${l}</button>`).join("")}</div>`;
  const stat = (n, label, cls) => `<div class="stat ${cls || ""}"><div class="n">${n}</div><div class="l">${label}</div></div>`;

  // Sparkline drawn with block characters, e.g. ▇▃▁▂ (last 16 points).
  const BLOCKS = "▁▂▃▄▅▆▇█";
  function spark(h) {
    const pts = h.filter(p => p[1] != null).slice(-16);
    if (pts.length < 2) return `<span class="spark faint" title="One snapshot so far">·</span>`;
    const ys = pts.map(p => p[1]), y0 = Math.min(...ys), sp = Math.max(...ys) - y0;
    return `<span class="spark" title="${fmt(ys[0])} on ${fmtDate(pts[0][0])} → ${fmt(ys[ys.length - 1])} on ${fmtDate(pts[pts.length - 1][0])}">${ys.map(v => BLOCKS[sp ? Math.round((v - y0) / sp * 7) : 3]).join("")}</span>`;
  }

  /* ---------- SVG line chart (single series; falling segments are red) ---------- */
  function lineChart(points, opts) {
    // points: [[dateStr, value], ...]; an estimated point carries a third element [value, low, high, buildings]
    // Drawn at the container's real width so axis labels stay 11px on phones.
    const W = Math.max(280, opts.width || app.clientWidth - 2 * parseFloat(getComputedStyle(app).paddingLeft)), H = W < 600 ? 200 : 250, P = { l: 56, r: 10, t: 12, b: 28 };
    const pts = points.filter(p => p[1] != null);
    if (pts.length === 0) return `<div class="empty">no data yet</div>`;
    const xs = pts.map(p => day(p[0]).getTime()), ys = pts.map(p => p[1]);
    let x0 = Math.min(...xs), x1 = Math.max(...xs); if (x0 === x1) { x0 -= 864e5 * 3; x1 += 864e5 * 3; }
    let y0 = Math.min(...ys, ...pts.filter(p => p[2]).map(p => p[2][1])), y1 = Math.max(...ys, ...pts.filter(p => p[2]).map(p => p[2][2])); const pad = Math.max(50, (y1 - y0) * 0.25); y0 -= pad; y1 += pad;
    const X = t => P.l + (t - x0) / (x1 - x0) * (W - P.l - P.r), Y = v => P.t + (1 - (v - y0) / (y1 - y0)) * (H - P.t - P.b);
    const down = i => i > 0 && pts[i][1] < pts[i - 1][1];
    const gy = []; for (let i = 0; i <= 4; i++) { const v = y0 + (y1 - y0) * i / 4; gy.push(`<line x1="${P.l}" x2="${W - P.r}" y1="${Y(v)}" y2="${Y(v)}"/><text x="${P.l - 10}" y="${Y(v) + 4}" text-anchor="end">${fmt(Math.round(v / 10) * 10)}</text>`); }
    // Date labels: up to six, dropping any that would collide with the one to its right.
    const n = Math.min(W < 600 ? 3 : 6, pts.length), idx = [...new Set(Array.from({ length: n }, (_, i) => Math.round(i * (pts.length - 1) / Math.max(1, n - 1))))];
    const gx = []; let rightEdge = Infinity;
    for (const k of idx.reverse()) { const x = X(xs[k]); if (rightEdge - x < 64) continue; rightEdge = x; gx.push(`<text x="${x}" y="${H - 6}" text-anchor="${k === pts.length - 1 && pts.length > 1 ? "end" : k === 0 && pts.length > 1 ? "start" : "middle"}">${fmtDate(pts[k][0])}</text>`); }
    const ref = opts && opts.ref != null && opts.ref >= y0 && opts.ref <= y1 ? `<line class="ref" x1="${P.l}" x2="${W - P.r}" y1="${Y(opts.ref)}" y2="${Y(opts.ref)}"/>` : "";
    const lines = pts.slice(1).map((p, j) => `<line class="ln${down(j + 1) ? " down" : ""}${p[2] || pts[j][2] ? " est" : ""}" x1="${X(xs[j]).toFixed(1)}" y1="${Y(pts[j][1]).toFixed(1)}" x2="${X(xs[j + 1]).toFixed(1)}" y2="${Y(p[1]).toFixed(1)}"/>`).join("");
    const s = pts.length === 1 ? 8 : 6;
    // An estimate is a hollow marker with a bar spanning its low and high.
    const bars = pts.map((p, i) => p[2] ? `<line class="wh" x1="${X(xs[i]).toFixed(1)}" x2="${X(xs[i]).toFixed(1)}" y1="${Y(p[2][1]).toFixed(1)}" y2="${Y(p[2][2]).toFixed(1)}"/>` : "").join("");
    const dots = pts.length <= 60 ? pts.map((p, i) => `<rect class="pt${down(i) ? " down" : ""}${p[2] ? " est" : ""}" x="${(X(xs[i]) - s / 2).toFixed(1)}" y="${(Y(p[1]) - s / 2).toFixed(1)}" width="${s}" height="${s}"/>`).join("") : "";
    const id = "c" + Math.random().toString(36).slice(2, 8);
    setTimeout(() => wireHover(id, pts, xs, X, Y, P, W, H, opts && opts.label), 0);
    return `<div class="chart" id="${id}"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(opts && opts.label || "Price over time")}">
      <g class="axis">${gy.join("")}${gx.join("")}</g>${ref}${lines}${bars}${dots}
      <line class="xh" x1="0" x2="0" y1="${P.t}" y2="${H - P.b}" style="display:none"/>
      <rect x="${P.l}" y="${P.t}" width="${W - P.l - P.r}" height="${H - P.t - P.b}" fill="transparent"/></svg><div class="tip"></div></div>`;
  }
  function wireHover(id, pts, xs, X, Y, P, W, H, label) {
    const root = document.getElementById(id); if (!root) return;
    const svg = $("svg", root), tip = $(".tip", root), xh = $(".xh", root);
    const move = e => {
      const r = svg.getBoundingClientRect(), mx = (e.clientX - r.left) / r.width * W;
      let k = 0, best = 1e18; xs.forEach((t, i) => { const d = Math.abs(X(t) - mx); if (d < best) { best = d; k = i; } });
      const cx = X(xs[k]), cy = Y(pts[k][1]);
      xh.setAttribute("x1", cx); xh.setAttribute("x2", cx); xh.style.display = "";
      tip.style.display = "block"; tip.style.left = (cx / W * r.width) + "px"; tip.style.top = (cy / H * r.height) + "px";
      const g = pts[k][2];
      tip.innerHTML = g ? `<b>≈ ${fmt(g[0])}</b> · ${fmtDateY(pts[k][0])} · estimate, ${fmt(g[1])}–${fmt(g[2])}, ${g[3]} buildings`
        : `<b>${fmt(pts[k][1])}</b> · ${fmtDateY(pts[k][0])}${label ? " · " + esc(label) : ""}`;
    };
    svg.addEventListener("mousemove", move);
    svg.addEventListener("mouseleave", () => { tip.style.display = "none"; xh.style.display = "none"; });
  }

  function eventRow(e, B) {
    const u = DB.units[e.unit_key], b = B[e.building_id];
    const meta = [sizeName(e.beds), e.sqft ? e.sqft.toLocaleString() + " sq ft" : null, e.nb].filter(Boolean).join(" · ");
    let chg = "", flag = "", price = "";
    if (e.kind === "cut") { chg = `▼ ${fmt(-e.delta)}`; flag = e.lowest_yet ? `<span class="low">lowest yet</span>` : ""; price = `<s>${fmt(e.from)}</s> → <b>${fmt(e.price)}</b>`; }
    else if (e.kind === "increase") { chg = `▲ ${fmt(e.delta)}`; price = `<s>${fmt(e.from)}</s> → <b>${fmt(e.price)}</b>`; }
    else if (e.kind === "new" || e.kind === "relisted") { chg = `+ ${e.kind}`; price = `<b>${fmt(e.price)}</b>`; }
    else { chg = e.kind === "unlisted" ? "– unlisted" : "× rented"; price = `${fmt(e.price)} <span class="small">· last seen ${fmtDate(e.last_seen)}</span>`; }
    return `<a class="ev ${e.kind}" href="${unitHref(e.unit_key)}"><span class="chg">${chg}</span><span class="who">${unitLabel(u, b)} <span class="meta">${esc(meta)}</span>${flag}</span><span class="price">${price}</span></a>`;
  }

  /* ---------- home ---------- */
  function home() {
    // A filter can render again before the browser dispatches the toggle event.
    app.querySelectorAll("details[data-fold]").forEach(el => { state.open[el.dataset.fold] = el.open; });
    const m = DB.meta, B = bmap();
    // Trend chart area: the Downtown Oakland core by default, or any single neighborhood.
    const CORE = "Downtown Oakland";
    const ALL = "Everything";
    if (state.area !== "core" && state.area !== "everything" && !DB.series_nb[state.area]) state.area = "core";
    const areaName = state.area === "core" ? CORE : state.area === "everything" ? "everything tracked" : state.area;
    const nbSeries = (n, size) => Object.entries(DB.series_nb[n] || {}).map(([d, v]) => [d, v[size]]);
    const whole = state.area === "core" ? DB.series : state.area === "everything" ? DB.series_all : null;
    const series = whole ? Object.entries(whole).map(([d, v]) => [d, v[state.size]]) : nbSeries(state.area, state.size);
    // Neighborhoods that joined after tracking began make the "Everything" line shift when they arrive.
    const joined = m.neighborhoods.map(n => [n, Object.keys(DB.series_nb[n] || {})[0]]).filter(x => x[1] && x[1] > m.first);
    const joinNote = state.area === "everything" && joined.length ? ` ${joined.map(x => esc(x[0])).join(" and ")} joined on ${fmtDateY(joined[0][1])}, so earlier points cover fewer neighborhoods.` : "";
    const cut = state.range === "all" ? 0 : day(m.last).getTime() - { "1m": 31, "3m": 92, "6m": 183 }[state.range] * 864e5;
    const shown = series.filter(p => day(p[0]).getTime() >= cut);
    const real = shown.filter(p => p[1] != null), first = real[0], last = real[real.length - 1];
    // Estimated medians for archived dates are plotted, but never used for the headline numbers.
    const E = DB.series_est || {}, estSrc = (state.area === "core" ? E.core : state.area === "everything" ? E.all : (E.nb || {})[state.area]) || {};
    const est = Object.entries(estSrc).filter(([dt, v]) => v[state.size] && day(dt).getTime() >= cut).map(([dt, v]) => [dt, v[state.size][0], v[state.size]]);
    const plotted = [...shown, ...est].sort((a, b) => a[0] < b[0] ? -1 : 1);
    const estNote = est.map(p => { const a = (m.archive || []).find(x => x.date === p[0]); return ` The hollow point on ${fmtDateY(p[0])} is an estimate from ${p[2][3]} buildings in ${a ? `<a href="${esc(a.url)}" target="_blank" rel="noopener">a Wayback Machine capture</a>` : "an archived page"}, not a full snapshot; its bar spans the low and high estimate.`; }).join("");
    const d = real.length > 1 ? last[1] - first[1] : null, pct = d != null ? d / first[1] * 100 : null;
    const sizeLabel = SIZES.find(s => s[0] === state.size)[1];

    const feed = DB.events.filter(e => !e.baseline && (state.beds === "any" || sizeKey(e.beds) === state.beds)
      && (!state.max || e.price <= +state.max) && (state.nb === "all" || e.nb === state.nb));
    const matches = (e, tab) => tab === "all" || e.kind === tab || (tab === "new" && e.kind === "relisted");
    const evs = feed.filter(e => matches(e, state.tab));
    const counts = tab => feed.filter(e => matches(e, tab)).length;
    const groups = []; evs.slice(0, state.shown).forEach(e => { const g = groups[groups.length - 1]; if (g && g.d === e.date) g.items.push(e); else groups.push({ d: e.date, items: [e] }); });

    const H = DB.highlights, s30 = DB.stats30;
    const hl = (lbl, e, val) => e ? `<li><span class="k">${lbl}</span><a href="${unitHref(e.unit_key)}">${unitLabel(DB.units[e.unit_key], B[e.building_id])} <span class="meta">${esc([sizeName(e.beds), e.nb].filter(Boolean).join(" · "))}</span></a><span class="lead"></span><span class="v">${val}</span></li>` : "";
    const hls = [
      hl("biggest cut", H.biggest_cut, H.biggest_cut ? `${delta(H.biggest_cut.delta)} → <b>${fmt(H.biggest_cut.price)}</b>` : ""),
      hl("new low price", H.new_low, H.new_low ? `<b>${fmt(H.new_low.price)}</b>` : ""),
      hl("cheapest new", H.cheapest_new, H.cheapest_new ? `<b>${fmt(H.cheapest_new.price)}</b>` : ""),
    ].join("");

    const nbRows = sortRows("nb", m.neighborhoods.map(n => { const s = nbSeries(n, "all").filter(p => p[1] != null); return { n, now: DB.nb_now[n], s, chg: s.length > 1 ? s[s.length - 1][1] - s[0][1] : null }; }),
      { name: r => r.n, units: r => DB.nb_counts[r.n], s0: r => r.now["0"], s1: r => r.now["1"], s2: r => r.now["2"], median: r => r.now.all, chg: r => r.chg });
    // Buildings table: listed order is by neighborhood, then name; other sorts keep that order for ties.
    // 30-day change is averaged over the apartments listed now, so large and small buildings compare.
    const avg30 = b => b.units_now ? Math.round(b.net30 / b.units_now) : null;
    const bldRows = sortRows("bld", DB.buildings, { name: b => b.name, nb: b => { const i = m.neighborhoods.indexOf(b.nb); return i < 0 ? null : i; },
      units: b => b.units_now || null, from: b => b.min_price, avg: b => avg30(b) });
    const bldShown = state.ball ? bldRows : bldRows.slice(0, 40);

    app.innerHTML = `
    <p class="status">snapshot ${m.last} · ${m.units_now.toLocaleString()} units · ${m.buildings_now} buildings · ${m.neighborhoods.length} neighborhoods · weekly since ${m.first}</p>

    <section class="hero overview">
      <div class="trend">
        <div class="label">Median asking rent / <select data-f="area" aria-label="Area for the trend chart and map"><option value="core">${CORE}</option><option value="everything" ${state.area === "everything" ? "selected" : ""}>${ALL}</option>${m.neighborhoods.map(n => `<option ${state.area === n ? "selected" : ""}>${n}</option>`).join("")}</select></div>
        <div class="hero-row"><div class="hero-num">${fmt(last && last[1])}</div>${d != null ? `<div class="hero-delta">${delta(d)}<span class="muted">${d < 0 ? "−" : d > 0 ? "+" : ""}${Math.abs(pct).toFixed(1)}% since ${fmtDateY(first[0])}</span></div>` : ""}</div>
        <div class="row between">${seg("size", SIZES.slice(0, 4), state.size)}${seg("range", [["1m", "1m"], ["3m", "3m"], ["6m", "6m"], ["all", "all"]], state.range)}</div>
        <div id="trend-chart"></div>
        <details class="chart-note note" data-fold="history" ${state.open.history ? "open" : ""}>
          <summary>Chart details</summary>
          <p>${real.length < 2 ? (first ? `Only one snapshot of ${esc(areaName)} so far (${fmtDateY(first[0])}). The line fills in as weeks accumulate.` : `No ${sizeLabel} listings in ${esc(areaName)} in this period.`) : `Median asking rent, ${sizeLabel}, ${esc(areaName)}: ${fmt(first[1])} on ${fmtDateY(first[0])} → ${fmt(last[1])} on ${fmtDateY(last[0])}.`}${estNote}${joinNote}</p>
        </details>
      </div>
      <div class="map-preview">
        <div class="row between"><span class="label">Listed buildings</span><a class="btn" href="#/map">full map</a></div>
        <div id="home-map" class="map" aria-label="Listed buildings in ${esc(areaName)}, ${sizeLabel}"></div>
        <div class="legend"><span><i class="key down"></i>building rents down over 30 days</span></div>
      </div>
    </section>

    <section>
      <h2>Last 30 days</h2>
      <div class="stats">${stat(m.units_now.toLocaleString(), "listed now")}${stat(s30.cut, "price cuts", "down")}${stat(s30.increase, "price increases")}${stat(s30.rented, "rented")}${stat(s30.new, "new listings")}</div>
    </section>

    ${hls ? `<section><h2>Highlights</h2><ul class="ledger hl">${hls}</ul></section>` : ""}

    <section>
      <h2>By neighborhood</h2>
      <div class="scroll"><table>
        <thead><tr>${sortTh("nb", [["name", "Neighborhood", "", "asc"], ["units", "Units", "r", "desc"], ["s0", "Studio", "r opt", "desc"], ["s1", "1 bed", "r opt", "desc"], ["s2", "2 bed", "r opt", "desc"], ["median", "Median", "r", "desc"], ["", "Trend", "opt"], ["chg", "Change", "r", "asc"]])}</tr></thead>
        <tbody>${nbRows.map(r => `<tr><td><a href="#/a/${encodeURIComponent(r.n)}" title="Chart ${esc(r.n)}">${esc(r.n)}</a></td><td class="r muted">${DB.nb_counts[r.n]}</td><td class="r opt">${fmt(r.now["0"])}</td><td class="r opt">${fmt(r.now["1"])}</td><td class="r opt">${fmt(r.now["2"])}</td><td class="r"><b>${fmt(r.now.all)}</b></td><td class="opt">${spark(r.s)}</td><td class="r">${r.chg == null ? `<span class="faint">—</span>` : delta(r.chg)}</td></tr>`).join("")}</tbody>
      </table></div>
      <p class="note">Median asking rent per neighborhood. Change is since each neighborhood's first snapshot. Select a name to chart it above, or a column heading to sort.</p>
    </section>

    <details class="fold" data-fold="changes" ${state.open.changes ? "open" : ""}>
      <summary><h2>Price changes <span class="n">${feed.length.toLocaleString()}</span></h2></summary>
      <div class="filters">
        <label>Beds<select data-f="beds">${[["any", "any size"], ...SIZES.slice(1)].map(([k, l]) => `<option value="${k}" ${state.beds === k ? "selected" : ""}>${l}</option>`).join("")}</select></label>
        <label>Max rent<select data-f="max"><option value="">no max</option>${[2000, 2500, 3000, 3500, 4000, 5000, 6000].map(v => `<option value="${v}" ${state.max == v ? "selected" : ""}>${fmt(v)}</option>`).join("")}</select></label>
        <label>Neighborhood<select data-f="nb"><option value="all">all</option>${m.neighborhoods.map(n => `<option ${state.nb === n ? "selected" : ""}>${n}</option>`).join("")}</select></label>
      </div>
      <div class="tabs">${[["all", "all"], ["cut", "cuts"], ["increase", "increases"], ["new", "new listings"], ["rented", "rented"], ...(DB.events.some(e => e.kind === "unlisted") ? [["unlisted", "unlisted"]] : [])].map(([k, l]) => `<button data-tab="${k}" class="${state.tab === k ? "on" : ""}" aria-pressed="${state.tab === k}">${l}<span>${counts(k).toLocaleString()}</span></button>`).join("")}</div>
      ${groups.length ? groups.map(g => `<div class="day">${fmtDay(g.d)}</div>${g.items.map(e => eventRow(e, B)).join("")}`).join("") : `<div class="empty">nothing matches these filters.</div>`}
      ${evs.length > state.shown ? `<p class="more"><button class="btn" data-more>show more · ${(evs.length - state.shown).toLocaleString()} left</button></p>` : ""}
    </details>

    <details class="fold" data-fold="buildings" ${state.open.buildings ? "open" : ""}>
      <summary><h2>Buildings <span class="n">${DB.buildings.length}</span></h2></summary>
      <div class="scroll"><table>
        <thead><tr>${sortTh("bld", [["name", "Building", "", "asc"], ["nb", "Neighborhood", "opt", "asc"], ["units", "Listed", "r opt", "desc"], ["from", "From", "r", "asc"], ["avg", "30-day avg", "r", "asc"]])}</tr></thead>
        <tbody>${bldShown.map(b => `<tr class="link" data-href="#/b/${b.slug}"><td class="wrap"><a href="#/b/${b.slug}">${esc(b.name)}</a></td><td class="opt muted">${esc(b.nb || "")}</td><td class="r opt muted">${b.units_now || `<span class="faint">—</span>`}</td><td class="r">${b.units_now ? `<b>${fmt(b.min_price)}</b>` : `<span class="faint">none</span>`}</td><td class="r">${avg30(b) ? delta(avg30(b)) : `<span class="faint">—</span>`}</td></tr>`).join("")}</tbody>
      </table></div>
      ${bldRows.length > bldShown.length ? `<p class="more"><button class="btn" data-ball>show all ${bldRows.length}</button></p>` : ""}
      <p class="note">From is the cheapest apartment listed now. 30-day avg is the average change in asking rent per listed apartment over the last 30 days. Select a column heading to sort.</p>
    </details>`;

    drawHomeMap();
    const chart = $("#trend-chart");
    chart.innerHTML = lineChart(plotted, { label: `median, ${sizeLabel}`, width: chart.clientWidth });
    app.querySelectorAll("details[data-fold]").forEach(el => el.addEventListener("toggle", () => { state.open[el.dataset.fold] = el.open; }));
    app.querySelectorAll("[data-seg] button").forEach(btn => btn.onclick = () => { const k = btn.closest("[data-seg]").dataset.seg; state[k] = btn.dataset.v; home(); });
    app.querySelectorAll("select[data-f]").forEach(s => s.onchange = () => {
      if (s.dataset.f === "area") { location.hash = s.value === "core" ? "#/" : "#/a/" + encodeURIComponent(s.value); return; }
      state[s.dataset.f] = s.value; state.shown = 40; home();
    });
    app.querySelectorAll("[data-tab]").forEach(b => b.onclick = () => { state.tab = b.dataset.tab; state.shown = 40; home(); });
    const more = $("[data-more]", app); if (more) more.onclick = () => { state.shown += 60; home(); };
    const ball = $("[data-ball]", app); if (ball) ball.onclick = () => { state.ball = true; home(); };
    wireSort(home);
    app.querySelectorAll("tr.link").forEach(tr => tr.onclick = e => { if (!e.target.closest("a")) location.hash = tr.dataset.href; });
  }

  /* ---------- building ---------- */
  function building(slug) {
    const b = bslug()[slug]; if (!b) return notFound();
    const units = b.units.map(k => [k, DB.units[k]]).filter(x => x[1].active && (state.bsize === "all" || sizeKey(x[1].beds) === state.bsize));
    const unitRows = sortRows("units", units, { unit: x => x[1].n == null ? null : String(x[1].n), size: x => x[1].beds == null ? null : x[1].beds * 1e5 + (x[1].sqft || 0),
      recent: x => x[1].last_change?.date, price: x => x[1].now, drop: x => x[1].h.length < 2 ? null : x[1].now - x[1].orig, low: x => x[1].low });
    const rented = b.rented.map(k => [k, DB.units[k]]);
    const plural = s => s === "0" ? "studios" : s + "-beds";
    const cmp = ["0", "1", "2"].map(s => { const a = b.med[s], p = b.med_prev[s]; if (a == null || p == null) return null; return `<li><span class="k">${plural(s)}</span><span class="lead"></span><span class="v">${fmt(p)} → <b>${fmt(a)}</b> ${delta(a - p)}</span></li>`; }).filter(Boolean);
    const arch = Object.fromEntries((DB.meta.archive || []).map(a => [a.date, a]));
    const fSizes = SIZES.slice(1).filter(([k]) => (b.floor || []).some(f => f[1][k] != null));
    const floorRows = (b.floor || []).map((f, i) => `<tr><td>${fmtDateY(f[0])}</td>${fSizes.map(([k]) => {
      const v = f[1][k], prev = b.floor.slice(0, i).reverse().map(g => g[1][k]).find(x => x != null);
      return `<td class="r">${v == null ? `<span class="faint">—</span>` : `<span class="${prev != null && v < prev ? "d down" : ""}">${fmt(v)}</span>`}</td>`;
    }).join("")}<td class="muted">${f[2] === "wayback" && arch[f[0]] ? `<a href="${esc(f[3] || arch[f[0]].url)}" target="_blank" rel="noopener">wayback · ${esc(arch[f[0]].site || "zillow")} ↗</a>` : "weekly snapshot"}</td></tr>`);
    // Chart of the lowest asking rent for one size: the size with the most dates unless one was picked.
    const fCount = k => (b.floor || []).filter(f => f[1][k] != null).length;
    if (!fSizes.some(([k]) => k === state.fsize)) state.fsize = (fSizes.slice().sort((x, y) => fCount(y[0]) - fCount(x[0]))[0] || [""])[0];
    const fPts = (b.floor || []).filter(f => f[1][state.fsize] != null).map(f => [f[0], f[1][state.fsize]]);
    const fSites = [...new Set((b.floor || []).filter(f => f[2] === "wayback" && arch[f[0]]).map(f => arch[f[0]].site || "zillow"))];
    const nbc = ["0", "1", "2"].map(s => { const a = b.med[s], n = b.nb_med[s]; if (a == null || n == null || (b.sizes[s] || 0) < 1) return null; return `<li><span class="k">${plural(s)}</span><span class="lead"></span><span class="v"><b>${fmt(a)}</b> here · ${fmt(n)} in ${esc(b.nb)} · ${delta(a - n)}</span></li>`; }).filter(Boolean);
    app.innerHTML = `<a class="crumb" href="#/">← index</a>
    <div class="two"><div>
      <div class="label">Building / ${esc(b.nb || "")}</div><h1>${esc(b.name)}</h1>
      <p class="muted">${esc(b.address)}<br>tracked weekly since ${fmtDateY(b.first_seen)}</p>
      <p><a class="btn" href="${esc(b.url)}" target="_blank" rel="noopener">listing on zillow ↗</a></p>
    </div><div id="map" class="map"></div></div>
    <section><h2>Last 30 days</h2><div class="stats">${stat(b.units_now, "listed now")}${stat(b.stats30.cut, "price cuts", "down")}${stat(b.stats30.increase, "price increases")}${stat(b.stats30.rented, "rented")}</div></section>
    ${cmp.length ? `<section><h2>Median vs. a week ago</h2><ul class="ledger">${cmp.join("")}</ul></section>` : ""}
    <section><h2>Apartments</h2>
      <div class="row between" style="margin-bottom:14px">${seg("bsize", [["all", `all ${b.units_now}`], ...SIZES.slice(1).filter(s => b.sizes[s[0]]).map(s => [s[0], `${s[1]} ${b.sizes[s[0]]}`])], state.bsize)}</div>
      ${units.length ? `<div class="scroll"><table><thead><tr>${sortTh("units", [["unit", "Unit", "", "asc"], ["size", "Size", "", "asc"], ["", "History", "opt"], ["price", "Asking", "r", "asc"], ["drop", "Vs. original", "r", "asc"], ["low", "Lowest", "r opt", "asc"], ["recent", "Last change", "r", "desc"]])}</tr></thead><tbody>
      ${unitRows.map(([k, u]) => { const d = u.now - u.orig; return `<tr class="link" data-href="${unitHref(k)}"><td><b>${u.n ? "#" + esc(u.n) : "—"}</b></td><td class="wrap">${[sizeName(u.beds), u.sqft ? u.sqft.toLocaleString() + " sq ft" : null].filter(Boolean).join(" · ")}${u.offers && u.offers.length ? ` <span class="tag muted" title="${esc(u.offers[0])}">${esc(shortOffer(u.offers[0]))}</span>` : ""}</td><td class="opt">${spark(u.h)}</td><td class="r"><b>${fmt(u.now)}</b></td><td class="r">${u.h.length < 2 ? `<span class="faint">—</span>` : delta(d)}</td><td class="r opt">${fmt(u.low)}</td><td class="r">${u.last_change ? fmtDate(u.last_change.date) : "—"}</td></tr>`; }).join("")}</tbody></table></div>` : `<div class="empty">${b.unlisted.length && !b.units_now ? "this building stopped publishing its apartments and prices, so we can’t tell which are still available." : "no apartments listed right now."}</div>`}
    </section>
    ${floorRows.length > 1 ? `<section><h2>Lowest asking by size</h2>
      ${fPts.length > 2 ? `<div class="row between">${seg("fsize", fSizes.map(([k, l]) => [k, `${l} ${fCount(k)}`]), state.fsize)}</div>${lineChart(fPts, { label: `lowest asking, ${SIZES.find(x => x[0] === state.fsize)[1]}` })}` : ""}
      <div class="scroll"><table><thead><tr><th>Date</th>${fSizes.map(([, l]) => `<th class="r">${l}</th>`).join("")}<th>Source</th></tr></thead><tbody>${floorRows.join("")}</tbody></table></div>
      <p class="note">The cheapest apartment of each size listed on that date; red where it is lower than the date before.${fSites.length ? ` Rows marked wayback come from Internet Archive copies of ${fSites.map(x => x === "rentcafe" ? "the building's RentCafe page" : `${x[0].toUpperCase() + x.slice(1)} search pages`).join(" and ")}, not from our own snapshots${fSites.includes("trulia") ? "; a Trulia row has only the smallest size on the listing card" : ""}.` : ""}</p></section>` : ""}
    ${nbc.length ? `<section><h2>Compared with ${esc(b.nb)}</h2><ul class="ledger">${nbc.join("")}</ul></section>` : ""}
    ${[["Recently rented", rented], ["Unlisted", b.unlisted.map(k => [k, DB.units[k]])]].map(([title, gone]) => gone.length ? `<section><h2>${title} (${gone.length})</h2><ul class="ledger">${gone.map(([k, u]) => `<li><a href="${unitHref(k)}"><b>${u.n ? "#" + esc(u.n) : "unit"}</b> <span class="meta">${sizeName(u.beds)}</span></a><span class="lead"></span><span class="v">${fmt(u.h[u.h.length - 1][1])} <span class="faint">· last seen ${fmtDate(u.last)}</span></span></li>`).join("")}</ul></section>` : "").join("")}`;
    app.querySelectorAll("[data-seg] button").forEach(btn => btn.onclick = () => { state[btn.closest("[data-seg]").dataset.seg] = btn.dataset.v; building(slug); });
    wireSort(() => building(slug));
    app.querySelectorAll("tr.link").forEach(tr => tr.onclick = () => location.hash = tr.dataset.href);
    drawMap(b);
  }
  // OpenStreetMap's own tiles (no key needed); CSS turns them greyscale.
  const tiles = map => L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' }).addTo(map);
  function drawMap(b) {
    if (!window.L || b.lat == null) { const m = $("#map"); if (m) m.remove(); return; }
    const map = L.map("map", { scrollWheelZoom: false, attributionControl: true }).setView([b.lat, b.lng], 15);
    tiles(map);
    // This building is a solid black dot; the others are hollow rings.
    DB.buildings.filter(o => o.lat != null && o.units_now && o.id !== b.id).forEach(o => L.circleMarker([o.lat, o.lng], { radius: 4, color: "#000", weight: 1.5, fillColor: "#fff", fillOpacity: 1 }).addTo(map).bindTooltip(o.name).on("click", () => { location.hash = "#/b/" + o.slug; }));
    L.circleMarker([b.lat, b.lng], { radius: 8, color: "#fff", weight: 2, fillColor: "#000", fillOpacity: 1 }).addTo(map).bindTooltip(b.name);
  }

  /* ---------- map mode ---------- */
  const fmtK = n => n == null ? "" : n >= 1000 ? "$" + (n / 1000).toFixed(1).replace(/\.0$/, "") + "k" : "$" + n;
  // Direction of a building's asking rents: net like-for-like change over the last 30 days.
  const trend = b => b.net30 < 0 ? "down" : b.net30 > 0 ? "up" : "flat";
  let homeMap;
  function drawHomeMap() {
    const slot = $("#home-map");
    if (!window.L) { slot.parentElement.remove(); return; }
    // Keep the user's zoom and loaded tiles when sorting tables or filtering the feed.
    if (homeMap && homeMap.getContainer().dataset.size === state.size) {
      slot.replaceWith(homeMap.getContainer());
      homeMap.invalidateSize();
      return;
    }
    homeMap?.remove();
    homeMap = null;
    const areas = state.area === "core" ? DB.meta.core_neighborhoods : [state.area];
    const pins = [];
    for (const b of DB.buildings) {
      if (!b.units_now || b.lat == null || b.lng == null) continue;
      if (state.area !== "everything" && !areas.includes(b.nb)) continue;
      const units = b.units.map(k => DB.units[k]).filter(u => u.active && (state.size === "all" || sizeKey(u.beds) === state.size));
      if (!units.length) continue;
      const price = Math.min(...units.map(u => u.now));
      const tip = `<b>${esc(b.name)}</b> · ${units.length} listed from ${fmt(price)}`;
      pins.push(L.circleMarker([b.lat, b.lng], {
        radius: 4.5, color: "#fff", weight: 1, fillColor: trend(b) === "down" ? "#d8000c" : "#111", fillOpacity: 1
      }).bindTooltip(tip).on("click", () => { location.hash = "#/b/" + b.slug; }));
    }
    if (!pins.length) {
      slot.innerHTML = '<p class="empty">No matching listings on the map.</p>';
      return;
    }
    slot.dataset.size = state.size;
    homeMap = L.map(slot, { scrollWheelZoom: false, zoomSnap: 0.25, dragging: !L.Browser.mobile });
    tiles(homeMap);
    const group = L.featureGroup(pins).addTo(homeMap);
    homeMap.fitBounds(group.getBounds(), { padding: [24, 24], maxZoom: 16 });
  }

  function mapView() {
    const m = DB.meta;
    const listed = DB.buildings.filter(b => b.lat != null && b.units_now).sort((a, c) => c.units_now - a.units_now);
    const idle = DB.buildings.filter(b => b.lat != null && !b.units_now);
    const nDown = listed.filter(b => trend(b) === "down").length;
    app.innerHTML = `
    <p class="status">snapshot ${m.last} · ${listed.length} buildings with listings · ${idle.length} with none right now · ${m.neighborhoods.length} neighborhoods</p>
    <section class="hero">
      <div class="row between"><div class="label">Map / every building tracked</div>
      <div class="legend"><span><i class="key down"></i>rents falling ${nDown}</span><span><i class="key"></i>flat or rising ${listed.length - nDown}</span><span><i class="key idle"></i>none listed ${idle.length}</span><span><i class="key box"></i>tracked area</span></div></div>
      <div id="bigmap" class="map big">${window.L ? "" : `<p class="empty" style="padding:28px">the map library did not load.</p>`}</div>
      <p class="note">Each label is the lowest asking rent in that building. Red means asking rents there fell, net, over the last 30 days among apartments still listed; black means they held or rose. Where labels would overlap, a building shows as a square until you zoom in. Select one to open it.</p>
    </section>`;
    if (!window.L) return;

    const map = L.map("bigmap", { zoomSnap: 0.5 });
    tiles(map);
    // Tracked-area boxes, with each neighborhood named once at its top-left corner.
    const named = new Set(), all = L.latLngBounds([]), names = [];
    m.areas.forEach(a => {
      const [w, s, e, n] = a.box, bounds = [[s, w], [n, e]];
      all.extend(bounds);
      L.rectangle(bounds, { color: "#000", weight: 1, dashArray: "4 4", fill: false, interactive: false }).addTo(map);
      if (!named.has(a.name)) { named.add(a.name); names.push({ ll: L.latLng(n, w), w: a.name.length * 7.3 + 10 }); L.marker([n, w], { interactive: false, keyboard: false, zIndexOffset: -2000, icon: L.divIcon({ className: "", iconSize: [0, 0], html: `<span class="nbl">${esc(a.name)}</span>` }) }).addTo(map); }
    });
    map.fitBounds(all, { padding: [12, 12] });

    idle.forEach(b => L.marker([b.lat, b.lng], { zIndexOffset: -1000, keyboard: false, icon: L.divIcon({ className: "", iconSize: [0, 0], html: `<span class="pin idle"></span>` }) })
      .addTo(map).bindTooltip(`${esc(b.name)} · none listed`, { direction: "top", offset: [0, -6] }).on("click", () => { location.hash = "#/b/" + b.slug; }));
    const pins = listed.map((b, i) => {
      const t = trend(b), text = `${t === "down" ? "▼ " : t === "up" ? "▲ " : ""}${fmtK(b.min_price)}`;
      const tip = `<b>${esc(b.name)}</b> · ${b.units_now} listed from ${fmt(b.min_price)}${b.net30 ? ` · ${b.net30 < 0 ? "▼" : "▲"} ${fmt(Math.abs(b.net30))} net, 30 days` : ""}`;
      const mk = L.marker([b.lat, b.lng], { zIndexOffset: 1000 - i, riseOnHover: true, title: "", alt: `${b.name}, from ${fmt(b.min_price)}, rents ${t === "down" ? "falling" : t === "up" ? "rising" : "flat"}`,
        icon: L.divIcon({ className: "", iconSize: [0, 0], html: `<span class="pin ${t}">${text}</span>` }) })
        .addTo(map).bindTooltip(tip, { direction: "top", offset: [0, -12] }).on("click", () => { location.hash = "#/b/" + b.slug; });
      return { mk, ll: L.latLng(b.lat, b.lng), w: text.length * 6.7 + 10 };
    });
    // Greedy declutter, biggest buildings first: a label that would overlap an earlier one shrinks to a square.
    const declutter = () => {
      const placed = names.map(q => { const pt = map.latLngToLayerPoint(q.ll); return [pt.x + 2, pt.y + 2, pt.x + 6 + q.w, pt.y + 20]; }), hits = r => placed.some(q => r[0] < q[2] && r[2] > q[0] && r[1] < q[3] && r[3] > q[1]);
      pins.forEach(p => {
        const pt = map.latLngToLayerPoint(p.ll), el = p.mk.getElement() && p.mk.getElement().firstChild; if (!el) return;
        const r = [pt.x - p.w / 2, pt.y - 9, pt.x + p.w / 2, pt.y + 9], min = hits(r);
        el.classList.toggle("min", min);
        placed.push(min ? [pt.x - 5, pt.y - 5, pt.x + 5, pt.y + 5] : r);
      });
    };
    map.on("zoomend", declutter); declutter();
  }

  /* ---------- unit ---------- */
  function unit(key) {
    const u = DB.units[key] || DB.units[DB.unit_aliases?.[key]]; if (!u) return notFound();
    const b = bmap()[u.b], now = u.h[u.h.length - 1][1], d = now - u.orig;
    const change = u.last_change;
    app.innerHTML = `<a class="crumb" href="#/b/${b ? b.slug : ""}">← ${esc(b ? b.name : "building")}</a>
    <div class="label">Apartment / ${esc(b ? b.nb : "")}</div><h1>${esc(b ? b.name : "")}${u.n ? ` <span class="un">#${esc(u.n)}</span>` : ""}</h1>
    <p class="muted">${[sizeName(u.beds), u.baths ? u.baths + " bath" : null, u.sqft ? u.sqft.toLocaleString() + " sq ft" : null].filter(Boolean).join(" · ")} · tracked weekly since ${fmtDateY(u.first)}${u.active ? "" : ` <span class="flag">no longer listed · last seen ${fmtDate(u.last)}</span>`}</p>
    <section><h2>Price</h2><div class="stats">
      ${stat(fmt(now), u.active ? "asking now" : "last asking")}
      ${stat(fmt(u.orig), `original · first tracked ${fmtDate(u.first)}`)}
      ${stat(u.h.length > 1 ? delta(d) : `<span class="faint">—</span>`, "change")}
      ${stat(fmt(u.low), "lowest seen")}
      ${stat(fmt(u.high), "highest seen")}
    </div>
    <p class="note">${change ? `Last change ${fmtDateY(change.date)}: ${fmt(change.from)} → ${fmt(now)}.${now === u.low && d < 0 ? ` <span class="flag">lowest yet</span>` : ""}` : "No price changes observed yet."}${u.avail ? ` Available from ${fmtDateY(u.avail)}${u.base ? `; base rent ${fmt(u.base)} before required fees` : ""}.` : ""}</p>
    ${u.offers && u.offers.length ? `<p class="note"><span class="tag wrap">${esc(u.offers.join(" · "))}</span></p>` : ""}
    </section>
    <section><h2>History</h2>${lineChart(u.h, { ref: u.orig, label: "asking rent" })}
    <p class="note"><a class="btn" href="${esc(u.url || (b && b.url) || "#")}" target="_blank" rel="noopener">listing on zillow ↗</a></p></section>`;
  }
  const notFound = () => { app.innerHTML = `<p class="empty">not found. <a class="btn" href="#/">back to index</a></p>`; };

  function route() {
    homeMap?.remove();
    homeMap = null;
    const h = location.hash.replace(/^#\/?/, "");
    window.scrollTo(0, 0);
    if (h.startsWith("b/")) return building(decodeURIComponent(h.slice(2)));
    document.querySelectorAll("[data-nav]").forEach(a => a.classList.toggle("on", a.dataset.nav === (h === "map" ? "map" : "index")));
    if (h === "map") return mapView();
    if (h.startsWith("u/")) return unit(decodeURIComponent(h.slice(2)));
    state.area = h.startsWith("a/") ? decodeURIComponent(h.slice(2)) : "core";
    home();
  }
  fetch("data/db.json", { cache: "no-cache" }).then(r => r.json()).then(db => { DB = db; window.addEventListener("hashchange", route); route(); })
    .catch(e => { app.innerHTML = `<p class="empty">could not load data (${esc(e.message)}).</p>`; });
})();
