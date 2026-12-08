/* 广莫知识库 · 关系图谱：纯前端径向 SVG，数据来自 /api/people（只读）。 */
(() => {
  "use strict";

  const wrap = document.getElementById("people-graph");
  if (!wrap) return;
  const detail = document.getElementById("people-detail");
  const apiUrl = wrap.dataset.api || "/api/people";
  const MODE = wrap.dataset.mode === "knowledge" ? "knowledge" : "people";
  const COPY = MODE === "knowledge" ? {
    centerName: "广莫知识库",
    centerSub: "图谱中心",
    ariaLabel: "六维知识图谱",
    thing: "词条",
    metrics: [
      ["docs", "文稿"], ["segments", "提及段"], ["degree", "关联词条"],
      ["first_seen", "首次"], ["last_seen", "最近"],
    ],
    connectedTitle: "关联词条",
    connectedNote: "同段共现，不代表因果",
    connectedEmpty: "暂时没有同段共现的词条。",
    quoteNote: "按信息量和共现度排序",
    overviewEyebrow: "SCOPE · 图谱中心",
    overviewMetrics: [
      ["people", "个词条"], ["docs", "篇文稿"], ["edges", "条共现"],
    ],
    categoryTitle: "维度分类",
    categoryUnit: "个",
    footerNote: "金线表示该词条在本范围被提及；灰线表示两个词条在同一段里出现。共现只说明笔墨相邻，不代表因果。",
    errorPrefix: "知识图谱加载失败：",
    errorHint: "可以继续使用下方词条索引。",
    emptyReason: "这个范围里没有图谱数据",
  } : {
    centerName: "广莫道人",
    centerSub: "讲述者",
    ariaLabel: "以广莫道人为圆心的人物关系图谱",
    thing: "人物",
    metrics: [
      ["docs", "文稿"], ["segments", "提及段"], ["degree", "关联人物"],
      ["first_seen", "首次"], ["last_seen", "最近"],
    ],
    connectedTitle: "关联人物",
    connectedNote: "同段共现，不代表因果",
    connectedEmpty: "暂时没有同段共现的人物。",
    quoteNote: "按信息量和关系词排序",
    overviewEyebrow: "NARRATOR · 图谱中心",
    overviewMetrics: [
      ["people", "位人物"], ["docs", "篇文稿"], ["edges", "条共现"],
    ],
    categoryTitle: "人物分类",
    categoryUnit: "人",
    footerNote: "金线表示作者提到此人；灰线表示两个人在同一段里出现。共现只说明笔墨相邻，不代表现实关系。",
    errorPrefix: "关系图谱加载失败：",
    errorHint: "可以继续使用下方人物索引。",
    emptyReason: "这个范围里没有人物数据",
  };

  const NS = "http://www.w3.org/2000/svg";
  const W = MODE === "knowledge" ? 1060 : 880;
  const H = MODE === "knowledge" ? 860 : 640;
  const CX = W / 2;
  const CY = H / 2;
  const CENTER_R = MODE === "knowledge" ? 54 : 42;

  function ringRadii() {
    if (MODE !== "knowledge") {
      return graph.nodes.length > 22 ? [178, 232, 278] : [206, 258];
    }
    if (graph.nodes.length > 46) return [215, 270, 325, 375];
    if (graph.nodes.length > 24) return [230, 300, 355];
    return [220, 286];
  }

  let graph = null;
  let byKey = new Map();
  let positions = new Map();
  let nodeEls = new Map();
  let edgeEls = [];
  let selected = "";
  let category = "";

  function svg(tag, attrs) {
    const el = document.createElementNS(NS, tag);
    if (attrs) {
      for (const [key, value] of Object.entries(attrs)) {
        if (value !== undefined && value !== null) el.setAttribute(key, String(value));
      }
    }
    return el;
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function layout() {
    const cats = (graph.categories || []).filter((item) => Number(item.count) > 0);
    const total = graph.nodes.length || 1;
    const maxDocs = Math.max(1, ...graph.nodes.map((node) => Number(node.docs) || 0));
    const gap = cats.length > 1 ? 0.18 : 0;
    const usable = Math.PI * 2 - gap * cats.length;
    const rings = ringRadii();
    let angle = -Math.PI / 2;

    cats.forEach((cat) => {
      const members = graph.nodes.filter((node) => node.category === cat.key);
      const span = usable * members.length / total;
      members.forEach((node, index) => {
        const theta = angle + span * (index + 0.5) / Math.max(1, members.length);
        const importance = (Number(node.docs) || 0) / maxDocs;
        const radius = rings[index % rings.length] - 16 * importance;
        positions.set(node.key, {
          x: CX + Math.cos(theta) * radius,
          y: CY + Math.sin(theta) * radius,
          r: 11 + Math.min(10, Math.sqrt(Number(node.docs) || 0) * 3)
            + Math.min(3, (Number(node.degree) || 0) * 0.4),
          angle: theta,
        });
      });
      angle += span + gap;
    });
  }

  function narratorPath(edge) {
    const target = positions.get(edge.target);
    if (!target) return null;
    const dx = target.x - CX;
    const dy = target.y - CY;
    const dist = Math.hypot(dx, dy) || 1;
    const ux = dx / dist;
    const uy = dy / dist;
    return `M ${(CX + ux * (CENTER_R + 5)).toFixed(1)} ${(CY + uy * (CENTER_R + 5)).toFixed(1)} `
      + `L ${(target.x - ux * (target.r + 3)).toFixed(1)} ${(target.y - uy * (target.r + 3)).toFixed(1)}`;
  }

  function coPath(edge) {
    const source = positions.get(edge.source);
    const target = positions.get(edge.target);
    if (!source || !target) return null;
    const dx = target.x - source.x;
    const dy = target.y - source.y;
    const dist = Math.hypot(dx, dy) || 1;
    const ux = dx / dist;
    const uy = dy / dist;
    const sx = source.x + ux * (source.r + 2);
    const sy = source.y + uy * (source.r + 2);
    const ex = target.x - ux * (target.r + 2);
    const ey = target.y - uy * (target.r + 2);
    const mx = (sx + ex) / 2;
    const my = (sy + ey) / 2;
    return `M ${sx.toFixed(1)} ${sy.toFixed(1)} Q ${(mx + (mx - CX) * 0.12).toFixed(1)} `
      + `${(my + (my - CY) * 0.12).toFixed(1)} ${ex.toFixed(1)} ${ey.toFixed(1)}`;
  }

  function buildSvg() {
    const root = svg("svg", {
      viewBox: `0 0 ${W} ${H}`, class: "people-svg", role: "img",
      "aria-label": (graph && graph.aria_label) || COPY.ariaLabel,
      preserveAspectRatio: "xMidYMid meet",
    });

    const defs = svg("defs");
    const gradient = svg("radialGradient", {
      id: "people-gold", cx: "40%", cy: "32%", r: "78%",
    });
    [["0%", "#EBD493"], ["55%", "#C8A24A"], ["100%", "#A98443"]].forEach(
      ([offset, color]) => gradient.appendChild(svg("stop", {
        offset, "stop-color": color,
      })));
    defs.appendChild(gradient);
    root.appendChild(defs);

    const orbits = MODE === "knowledge"
      ? ringRadii().map((radius) => radius + 6)
      : [200, 254];
    orbits.forEach((radius) => root.appendChild(svg("circle", {
      class: "people-orbit", cx: CX, cy: CY, r: radius,
    })));

    const edgeGroup = svg("g", { class: "people-edges" });
    for (const edge of graph.edges || []) {
      let path;
      let node;
      if (edge.kind === "co") {
        path = coPath(edge);
        if (!path) continue;
        node = svg("path", {
          class: "people-edge people-edge-co" + (edge.curated ? " is-curated" : ""),
          d: path,
          "stroke-width": (0.7 + Math.min(3, Math.sqrt(Number(edge.weight) || 1) * 0.8)).toFixed(2),
        });
        node.style.opacity = edge.curated ? "0.5" : "0.3";
        const title = svg("title");
        title.textContent = edge.curated
          ? `${edge.label} · 同段共现 ${edge.weight} 次`
          : `同段出现 ${edge.weight} 次 · ${edge.docs} 篇文稿`;
        node.appendChild(title);
      } else {
        path = narratorPath(edge);
        if (!path) continue;
        node = svg("path", {
          class: "people-edge people-edge-narrator", d: path,
          "stroke-width": (1 + Math.min(4, Math.sqrt(Number(edge.weight) || 1) * 1.0)).toFixed(2),
        });
        node.style.opacity = "0.45";
        const title = svg("title");
        title.textContent = MODE === "knowledge"
          ? `本范围提及 · ${edge.weight} 篇文稿`
          : `作者提到此人 · ${edge.weight} 篇文稿`;
        node.appendChild(title);
      }
      edgeEls.push({
        element: node, kind: edge.kind, source: edge.source,
        target: edge.target, baseOpacity: Number(node.style.opacity) || 0.4,
      });
      edgeGroup.appendChild(node);
    }
    root.appendChild(edgeGroup);

    const center = svg("g", {
      class: "people-center", tabindex: "0", role: "button",
      "aria-label": "返回图谱总览",
    });
    center.appendChild(svg("circle", {
      class: "people-center-ring", cx: CX, cy: CY, r: CENTER_R + 20,
    }));
    center.appendChild(svg("circle", {
      class: "people-center-core", cx: CX, cy: CY, r: CENTER_R,
    }));
    const centerLabel = svg("text", {
      class: "people-center-label", x: CX, y: CY - 2, "text-anchor": "middle",
    });
    centerLabel.textContent = (graph.narrator && graph.narrator.name)
      || COPY.centerName;
    center.appendChild(centerLabel);
    const centerSub = svg("text", {
      class: "people-center-sub", x: CX,
      y: CY + (MODE === "knowledge" ? 22 : 18), "text-anchor": "middle",
    });
    centerSub.textContent = graph.center_subtitle || COPY.centerSub;
    center.appendChild(centerSub);
    center.addEventListener("click", clearSelection);
    center.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        clearSelection();
      }
    });
    root.appendChild(center);

    const nodeGroup = svg("g", { class: "people-nodes" });
    for (const node of graph.nodes) {
      const pos = positions.get(node.key);
      if (!pos) continue;
      const group = svg("g", {
        class: "people-node", "data-key": node.key, tabindex: "0", role: "button",
        "aria-label": `${node.name}，${node.category_name || COPY.thing}，${node.docs} 篇文稿`,
      });
      group.style.setProperty("--rel", node.color || "#C8A24A");
      group.appendChild(svg("circle", {
        class: "people-node-hit", cx: pos.x, cy: pos.y, r: pos.r + 14,
      }));
      if (node.new) group.appendChild(svg("circle", {
        class: "people-node-new", cx: pos.x, cy: pos.y, r: pos.r + 6,
      }));
      group.appendChild(svg("circle", {
        class: "people-node-core", cx: pos.x, cy: pos.y, r: pos.r,
      }));

      const cos = Math.cos(pos.angle);
      const sin = Math.sin(pos.angle);
      let anchor = "middle";
      let dx = 0;
      let dy = 0;
      if (cos > 0.24) {
        anchor = "start";
        dx = pos.r + 11;
        dy = 4;
      } else if (cos < -0.24) {
        anchor = "end";
        dx = -(pos.r + 11);
        dy = 4;
      } else {
        dy = sin >= 0 ? pos.r + 18 : -(pos.r + 8);
      }
      const label = svg("text", {
        class: "people-node-label", x: pos.x + dx, y: pos.y + dy,
        "text-anchor": anchor,
      });
      label.textContent = node.name;
      group.appendChild(label);

      group.addEventListener("click", (event) => {
        event.stopPropagation();
        select(node.key);
      });
      group.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          select(node.key);
        }
      });
      group.addEventListener("mouseenter", (event) => showTip(node, event));
      group.addEventListener("mousemove", moveTip);
      group.addEventListener("mouseleave", hideTip);
      group.addEventListener("focus", () => showTipAt(node));
      group.addEventListener("blur", hideTip);

      nodeGroup.appendChild(group);
      nodeEls.set(node.key, group);
    }
    root.appendChild(nodeGroup);
    wrap.textContent = "";
    wrap.appendChild(root);
    const tip = el("div", "people-tooltip");
    tip.id = "people-tip";
    wrap.appendChild(tip);
  }

  function tip() { return document.getElementById("people-tip"); }

  function fillTip(node) {
    const box = tip();
    if (!box) return;
    box.textContent = "";
    box.appendChild(el("b", "", node.name));
    box.appendChild(el("small", "", `${node.category_name || COPY.thing} · ${node.docs} 篇文稿 · ${node.segments} 段`));
    if (node.relation) box.appendChild(el("em", "", node.relation));
  }

  function placeTip(x, y) {
    const box = tip();
    if (!box) return;
    const rect = wrap.getBoundingClientRect();
    box.style.left = `${x - rect.left}px`;
    box.style.top = `${y - rect.top - 8}px`;
  }

  function showTip(node, event) {
    fillTip(node);
    const box = tip();
    if (box) box.classList.add("is-visible");
    placeTip(event.clientX, event.clientY);
  }

  function showTipAt(node) {
    const pos = positions.get(node.key);
    const box = tip();
    if (!pos || !box) return;
    fillTip(node);
    const rect = wrap.getBoundingClientRect();
    const scale = rect.width / W;
    box.classList.add("is-visible");
    box.style.left = `${pos.x * scale}px`;
    box.style.top = `${pos.y * scale - 10}px`;
  }

  function moveTip(event) { placeTip(event.clientX, event.clientY); }

  function hideTip() {
    const box = tip();
    if (box) box.classList.remove("is-visible");
  }

  function categoryOf(key) {
    const node = byKey.get(key);
    return node ? node.category : "";
  }

  function neighbors() {
    if (!selected) return new Set();
    const node = byKey.get(selected);
    return new Set((node && node.connected ? node.connected : []).map((item) => item.key));
  }

  function applyState() {
    const hasSelection = Boolean(selected);
    const near = neighbors();
    for (const [key, group] of nodeEls) {
      const node = byKey.get(key);
      const dim = (category && node.category !== category)
        || (hasSelection && key !== selected && !near.has(key));
      group.classList.toggle("is-dim", dim);
      group.classList.toggle("is-selected", key === selected);
    }
    for (const item of edgeEls) {
      const catOK = !category || (item.kind === "co"
        ? categoryOf(item.source) === category || categoryOf(item.target) === category
        : categoryOf(item.target) === category);
      const selOK = !hasSelection || (item.kind === "co"
        ? item.source === selected || item.target === selected
        : item.target === selected);
      const active = catOK && selOK;
      item.element.classList.toggle("is-dim", !active);
      item.element.classList.toggle("is-hot", active && hasSelection && item.kind === "co");
      item.element.style.opacity = String(active && hasSelection
        ? Math.min(0.95, item.baseOpacity + 0.35) : item.baseOpacity);
    }
    document.querySelectorAll(".people-legend-item[data-category]").forEach((button) => {
      button.classList.toggle("is-active", button.dataset.category === category);
    });
  }

  function setHash(key) {
    const next = key ? "#p=" + encodeURIComponent(key) : "";
    try {
      history.replaceState(null, "", window.location.pathname + window.location.search + next);
    } catch (_error) { /* 忽略 */ }
  }

  function select(key, options) {
    const node = byKey.get(key);
    if (!node) return;
    hideTip();
    if (category && node.category !== category) {
      category = "";
    }
    selected = key;
    renderDetail(node);
    applyState();
    if (!(options && options.silent)) setHash(key);
  }

  function clearSelection() {
    selected = "";
    renderOverview();
    applyState();
    setHash("");
  }

  function badge(text) { return el("span", "people-badge", text); }

  function subhead(title, note) {
    const box = el("div", "people-subhead");
    box.appendChild(el("h3", "", title));
    box.appendChild(el("span", "", note));
    return box;
  }

  function sparkline(node) {
    const months = graph.timeline_months || [];
    const counts = node.month_counts || {};
    if (!months.length) return null;
    const values = months.map((month) => Number(counts[month]) || 0);
    const max = Math.max(1, ...values);
    const box = el("div", "people-spark");
    box.setAttribute("aria-label", "按月提及段数");
    const bars = el("div", "people-spark-bars");
    months.forEach((month, index) => {
      const bar = el("span", "people-spark-bar");
      bar.style.height = `${Math.max(8, Math.round(100 * values[index] / max))}%`;
      bar.title = `${month}：${values[index]} 段`;
      bars.appendChild(bar);
    });
    box.appendChild(bars);
    const labels = el("div", "people-spark-labels");
    labels.appendChild(el("span", "", months[0]));
    if (months.length > 1) labels.appendChild(el("span", "", months[months.length - 1]));
    box.appendChild(labels);
    return box;
  }

  function quoteCard(quote) {
    const figure = el("figure", "people-quote");
    figure.appendChild(el("blockquote", "", quote.text || ""));
    const caption = el("figcaption");
    const link = el("a", "", quote.title || "未命名文稿");
    link.href = `/read/${Number(quote.article_id) || 0}#p-${Number(quote.t) || 0}`;
    caption.appendChild(link);
    caption.appendChild(el("span", "", quote.date || ""));
    figure.appendChild(caption);
    return figure;
  }

  function renderDetail(node) {
    if (!detail) return;
    detail.textContent = "";
    const head = el("div", "people-detail-head");
    const dot = el("span", "people-dot");
    dot.style.setProperty("--rel", node.color || "#C8A24A");
    const info = el("div");
    info.appendChild(el("p", "eyebrow", node.category_name || COPY.thing));
    const heading = el("h2", "", node.name);
    if (node.new) heading.appendChild(badge("本月新增"));
    info.appendChild(heading);
    head.appendChild(dot);
    head.appendChild(info);
    detail.appendChild(head);

    detail.appendChild(el("p", "people-relation", node.relation || "文中提及"));
    if (node.note) detail.appendChild(el("p", "people-note", node.note));
    if (node.provenance === "extra") {
      detail.appendChild(el("p", "people-note people-note-warn",
        "这个人物来自 people.json 扩展，统计与证据由本地正文现算。"));
    }

    const metrics = el("div", "people-metrics");
    COPY.metrics.forEach(([key, label]) => {
      const value = key === "first_seen" || key === "last_seen"
        ? (node[key] || "—") : node[key];
      const cell = el("span");
      cell.appendChild(el("b", "", String(value ?? "—")));
      cell.appendChild(document.createTextNode(label));
      metrics.appendChild(cell);
    });
    detail.appendChild(metrics);

    const spark = sparkline(node);
    if (spark) detail.appendChild(spark);

    detail.appendChild(subhead(COPY.connectedTitle, COPY.connectedNote));
    const connects = el("div", "people-connects");
    const connected = node.connected || [];
    if (connected.length) {
      for (const item of connected) {
        const chip = el("button", "people-connect");
        chip.type = "button";
        chip.dataset.person = item.key;
        chip.appendChild(document.createTextNode(item.name));
        chip.appendChild(el("small", "", String(item.weight || 0)));
        connects.appendChild(chip);
      }
    } else {
      connects.appendChild(el("p", "people-empty", COPY.connectedEmpty));
    }
    detail.appendChild(connects);

    detail.appendChild(subhead("证据原句", COPY.quoteNote));
    const quotes = el("div", "people-quotes");
    if (node.quotes && node.quotes.length) {
      node.quotes.forEach((quote) => quotes.appendChild(quoteCard(quote)));
    } else {
      quotes.appendChild(el("p", "people-empty", "暂时没有可用原句。"));
    }
    detail.appendChild(quotes);

    const actions = el("div", "people-actions");
    const search = el("a", "btn ghost", "搜索全部原句");
    search.href = "/search?q=" + encodeURIComponent(node.name);
    actions.appendChild(search);
    detail.appendChild(actions);
  }

  function renderOverview() {
    if (!detail) return;
    const narrator = graph.narrator || {};
    const stats = graph.stats || {};
    detail.textContent = "";
    const head = el("div", "people-detail-head");
    const dot = el("span", "people-dot center");
    dot.style.setProperty("--rel", "#C8A24A");
    const info = el("div");
    info.appendChild(el("p", "eyebrow", COPY.overviewEyebrow));
    info.appendChild(el("h2", "", narrator.name || COPY.centerName));
    head.appendChild(dot);
    head.appendChild(info);
    detail.appendChild(head);
    detail.appendChild(el("p", "people-relation", narrator.subtitle || ""));
    detail.appendChild(el("p", "people-note", narrator.note || ""));

    const metrics = el("div", "people-metrics");
    COPY.overviewMetrics.forEach(([key, label]) => {
      const cell = el("span");
      cell.appendChild(el("b", "", String(Number(stats[key]) || 0)));
      cell.appendChild(document.createTextNode(label));
      metrics.appendChild(cell);
    });
    detail.appendChild(metrics);

    detail.appendChild(subhead(COPY.categoryTitle, "点击图例可高亮"));
    const list = el("ul", "people-category-list");
    for (const item of graph.categories || []) {
      const row = el("li");
      const dotEl = el("span", "people-dot");
      dotEl.style.setProperty("--rel", item.color || "#8A8178");
      row.appendChild(dotEl);
      row.appendChild(document.createTextNode(item.name));
      row.appendChild(el("small", "",
        `${Number(item.count) || 0} ${COPY.categoryUnit}`));
      list.appendChild(row);
    }
    detail.appendChild(list);
    detail.appendChild(el("p", "people-note", COPY.footerNote));
  }

  function bindGlobal() {
    document.querySelectorAll(".people-legend-item[data-category]").forEach((button) => {
      button.addEventListener("click", () => {
        const key = button.dataset.category || "";
        category = category === key ? "" : key;
        if (category && selected && categoryOf(selected) !== category) {
          selected = "";
          renderOverview();
          setHash("");
        }
        applyState();
      });
    });

    document.addEventListener("click", (event) => {
      const target = event.target;
      if (!target || !target.closest) return;
      const card = target.closest(".people-card[data-person]");
      if (card) {
        event.preventDefault();
        select(card.dataset.person);
        const panel = wrap.closest(".people-graph-panel");
        if (panel && panel.scrollIntoView) {
          panel.scrollIntoView({ behavior: "smooth", block: "start" });
        }
        return;
      }
      const chip = target.closest(".people-connect[data-person]");
      if (chip) select(chip.dataset.person);
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && selected) clearSelection();
    });

    window.addEventListener("hashchange", () => {
      const match = /^#p=(.+)$/.exec(window.location.hash);
      const key = match ? decodeURIComponent(match[1]) : "";
      if (key && byKey.has(key)) select(key, { silent: true });
      else if (!key && selected) clearSelection();
    });
  }

  function showError(message) {
    wrap.textContent = "";
    const box = el("div", "people-load-error",
      COPY.errorPrefix + message + "。" + COPY.errorHint);
    wrap.appendChild(box);
  }

  async function load() {
    let response;
    try {
      response = await fetch(apiUrl, {
        headers: { Accept: "application/json" }, cache: "no-store",
      });
    } catch (error) {
      showError("本机服务没有响应");
      return;
    }
    if (!response.ok) {
      showError(`服务返回 ${response.status}`);
      return;
    }
    let payload;
    try {
      payload = await response.json();
    } catch (error) {
      showError("数据格式不正确");
      return;
    }
    if (!payload || !payload.ready || !payload.nodes || !payload.nodes.length) {
      showError((payload && payload.reason) || COPY.emptyReason);
      return;
    }
    graph = payload;
    byKey = new Map(graph.nodes.map((node) => [node.key, node]));
    layout();
    buildSvg();
    bindGlobal();
    const match = /^#p=(.+)$/.exec(window.location.hash);
    const fromHash = match ? decodeURIComponent(match[1]) : "";
    if (byKey.has(fromHash)) select(fromHash, { silent: true });
    else {
      renderOverview();
      applyState();
    }
  }

  load();
})();
