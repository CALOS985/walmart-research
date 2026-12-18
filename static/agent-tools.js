/* Prompt library and local charts for the AI workspace. No model requests originate here. */
globalThis.agentTools = (() => {
  const presets = [
    ["关键词竞争格局", "基于引用的关键词快照，比较主要商品的排名、价格和评分人数。区分广告位与自然结果，找出值得跟踪的竞品，注明 Item ID 和依据。最后列出下一轮采集要验证的问题。"],
    ["价格带与选品机会", "按实际价格分段，列出各价格带的商品数、代表品牌和评分表现。指出可能存在的空档，说明样本范围和判断是否进入所需的成本或销量数据。"],
    ["竞品变化复盘", "按时间对比同一 Item ID 的价格、排名、库存参考和口碑。列出起止值、变化量和日期，标注缺失值及配送地区变化。区分同步变化与已验证的因果关系。"],
    ["评论痛点与改进", "从评论摘要中提炼三个优先处理的抱怨。每项列出证据、涉及样本量、可能原因和具体改进建议。若样本不足或缺少原文，请明确说明，不补写买家原话。"],
    ["TOP100 品牌分析", "统计榜单的品牌分布、代表商品和价格范围，用表格列出值得继续研究的品牌。说明榜单名次和页面徽标能支持什么判断，不能据此推算实际销量。"],
    ["库存异常排查", "整理库存参考异常变化的商品，标明 Item ID、前后采集时间、库存差值和邮编。区分缺货、未采集、限购与地区差异，不把库存下降直接解读为销量。"],
    ["今日跟踪清单", "按紧急程度整理今日需要复查的商品或关键词。每项给出变化事实、可能影响、建议动作和下次复查时间。只引用已有数据，暂时无法判断的部分单独列出。"],
    ["多来源交叉验证", "综合调研数据，列出相互印证、存在冲突、仍缺证据的判断。逐条标注来源序号和时间，检查站点、变体和采集口径是否一致。最后给出三项可执行的验证动作。"]
  ].map(([title, text]) => ({title, text, preset:true}));

  function templates({draft = "", onUse}) {
    modal("提示词模板", "选择模板填入提问框，编辑后再发送。个人模板仅当前账号可见。", `
      <div id="at-library">
        <div class="at-toolbar">
          <input class="input" id="at-search" type="search" placeholder="搜索标题或提示词内容" aria-label="搜索模板">
          <button class="btn primary" type="button" id="at-create" disabled>＋ ${draft.trim() ? "保存草稿为模板" : "新建模板"}</button>
        </div>
        <div class="at-categories" role="group" aria-label="模板分类">
          <button type="button" data-category="all">全部</button>
          <button type="button" data-category="preset">推荐</button>
          <button type="button" data-category="mine">我的模板</button><small></small>
        </div>
        <div class="at-browse"><div class="at-list"></div><div class="at-preview"></div></div>
        <div class="at-status" role="status" aria-live="polite"></div>
      </div>`);
    const dialog = document.getElementById("modal"), box = document.getElementById("at-library");
    const get = selector => box.querySelector(selector);
    const search = get("#at-search"), add = get("#at-create");
    const list = get(".at-list"), preview = get(".at-preview"), info = get(".at-status");
    let category = "all", items = [], filtered = [], current, limit = 30, ready = false, busy = false;
    const live = () => box.isConnected && dialog.open;
    function status(text = "", failed = false) {
      info.textContent = text;
      info.classList.toggle("at-error", failed);
    }
    function show(entry) {
      current = entry;
      list.querySelectorAll("button").forEach((node, i) => node.setAttribute("aria-pressed", String(filtered[i] === entry)));
      if (!entry) {
        preview.innerHTML = `<p class="at-empty">${search.value.trim() ? "换个关键词试试。" : ready ? "把常用提问保存为个人模板，下次可直接填入。" : "暂时没有可用模板。"}</p>`;
        return;
      }
      preview.innerHTML = `
        <div class="at-prompt">
          <small>${entry.preset ? "推荐模板" : "个人模板"}</small>
          <h3>${esc(entry.title)}</h3><p>${esc(entry.text)}</p>
        </div>
        <div class="at-actions">
          ${entry.preset ? "" : `<button class="btn small" type="button" data-do="edit">编辑</button>
             <button class="btn small danger" type="button" data-do="remove">删除</button>`}
          <button class="btn primary" type="button" data-do="use">${draft.trim() ? "替换当前草稿" : "填入提问框"}</button>
        </div>`;
    }
    function render(preferred) {
      const q = search.value.trim().toLowerCase();
      const scope = category === "mine" ? items : category === "preset" ? presets : [...presets, ...items];
      filtered = scope.filter(row => !q || `${row.title}\n${row.text}`.toLowerCase().includes(q));
      add.disabled = !ready || items.length >= limit;
      get(".at-categories small").textContent = ready ? `已保存 ${items.length} / ${limit}` : "";
      for (const button of box.querySelectorAll("[data-category]")) {
        button.setAttribute("aria-pressed", String(button.dataset.category === category));
      }
      list.innerHTML = filtered.map((row, i) => `<button type="button" data-row="${i}">
        <b>${esc(row.title)}</b><span>${esc(row.text.slice(0, 90))}</span></button>`).join("") ||
          `<p class="at-empty">${q ? "没有匹配的模板" : "暂无个人模板"}</p>`;
      show(preferred && filtered.includes(preferred) ? preferred : filtered[0]);
      list.scrollTop = list.querySelector('[aria-pressed="true"]')?.offsetTop || 0;
    }
    function closeEditor() {
      get(".at-editor")?.remove();
      box.classList.remove("at-editing");
      status();
    }
    function focusCurrent() {
      (list.querySelector('[aria-pressed="true"]') || add).focus();
    }

    async function sync(payload) {
      if (busy) return;
      busy = true;
      const fields = get("fieldset");
      if (fields) fields.disabled = true;
      status(!payload ? "正在读取个人模板…" : payload.action === "save" ? "保存中…" : "删除中…");
      try {
        const result = await api("/api/agent/templates", payload);
        if (!live()) return;
        const oldIds = new Set(items.map(row => row.id));
        items = result.items;
        limit = result.limit;
        ready = true;
        status();
        if (!payload) return render(current);
        const saved = payload.action === "save";
        const match = saved ? items.find(row => payload.id ? row.id === payload.id :
          !oldIds.has(row.id) && row.title === payload.title && row.text === payload.text) : null;
        closeEditor();
        search.value = "";
        category = "mine";
        render(match);
        status(saved ? "个人模板已保存。" : "模板已删除。");
        focusCurrent();
      } catch (error) {
        if (!live()) return;
        status(error.message || "操作失败，请重试。", true);
        if (!payload) info.insertAdjacentHTML("beforeend", ' <button type="button" data-do="retry" class="btn small">重试</button>');
      } finally {
        busy = false;
        if (fields) fields.disabled = false;
      }
    }
    function editor(entry, remove = false) {
      status();
      box.classList.add("at-editing");
      info.insertAdjacentHTML("beforebegin", `<form class="at-editor"><fieldset>
        ${remove ? `<h3>删除「${esc(entry.title)}」？</h3><p>已发送的对话不受影响。模板删除后无法恢复。</p>` :
          `<label>模板名称<input id="at-name" autocomplete="off" class="input" maxlength="50" placeholder="例如，周一竞品复盘"></label>
           <label>提示词内容<textarea id="at-text" class="input" rows="8" maxlength="4000" placeholder="写下本次调研想比较的指标和输出要求"></textarea></label>
           <small id="at-count"></small>`}
        <div class="at-actions"><button class="btn" type="button" data-do="cancel">取消</button>
          <button class="btn ${remove ? "danger" : "primary"}" type="submit">${remove ? "确认删除" : "保存模板"}</button></div>
      </fieldset></form>`);
      const name = get("#at-name"), body = get("#at-text");
      if (remove) get('[data-do="cancel"]').focus();
      else {
        name.value = entry?.title || "";
        body.value = entry ? entry.text : draft.trim();
        body.oninput = () => {
          get("#at-count").textContent = `${body.value.length} / 4000`;
          get('[type="submit"]').disabled = body.value.length > 4000;
          status(body.value.length > 4000 ? "草稿较长，请精简至 4000 字以内。" : "", true);
        };
        body.oninput();
        name.focus();
      }
      get("form").onsubmit = event => {
        event.preventDefault();
        if (remove) return sync({action:"delete", id:entry.id});
        const title = name.value.trim(), text = body.value.trim();
        if (!title || !text || text.length > 4000) {
          status(!title ? "请输入模板名称。" : !text ? "请填写提示词内容。" : "请精简至 4000 字以内。", true);
          (!title ? name : body).focus();
          return;
        }
        sync({action:"save", title, text, ...(entry ? {id:entry.id} : {})});
      };
    }
    search.oninput = () => render(current);
    const events = new AbortController();
    dialog.addEventListener("close", () => events.abort(), {once:true});
    function confirmDiscard(event) {
      if (live() && get("#at-text") && get("form").dataset.dirty &&
          !confirm("模板修改尚未保存，确定放弃吗？")) {
        event.preventDefault();
        event.stopImmediatePropagation();
        return false;
      }
      return true;
    }
    dialog.addEventListener("cancel", confirmDiscard, {signal:events.signal});
    dialog.querySelector("#modal-close")?.addEventListener("click", confirmDiscard, {capture:true, signal:events.signal});
    box.oninput = event => {
      if (event.target.form) event.target.form.dataset.dirty = "true";
    };
    box.onclick = event => {
      const button = event.target.closest("button");
      if (!button || button.disabled) return;
      const data = button.dataset;
      if (data.category) {
        category = data.category;
        render(current);
      } else if (data.row != null) show(filtered[Number(data.row)]);
      else if (button === add) editor();
      else if (data.do === "retry") sync();
      else if (data.do === "cancel") {
        if (!confirmDiscard(event)) return;
        closeEditor();
        focusCurrent();
      } else if (data.do === "use" && current) {
        dialog.close();
        onUse(current.text);
      } else if (current && !current.preset && ["edit", "remove"].includes(data.do)) editor(current, data.do === "remove");
    };
    render();
    search.focus();
    return sync();
  }

  // A chart retains only the supplied aggregate series, never the prompt or source text.
  const numeric = new Intl.NumberFormat("zh-CN", {maximumFractionDigits:6});
  const compact = new Intl.NumberFormat("zh-CN", {notation:"compact", maximumSignificantDigits:3});
  function series(chart) {
    if (!["line","bar"].includes(chart?.type) || !Array.isArray(chart.labels) || !Array.isArray(chart.values)) return;
    const labels = chart.labels.slice(0, 18).map(label => String(label ?? ""));
    if (!labels.length) return;
    return {
      type:chart.type, title:String(chart.title || "数据图表"), unit:String(chart.unit || ""),
      reverse:chart.reverse === true, labels,
      values:labels.map((_, index) => Number.isFinite(chart.values[index]) ? chart.values[index] : null)
    };
  }

  function pane(chart) {
    const {type, title, unit, labels, values, reverse} = chart;
    const last = values.length - 1;
    const numbers = values.filter(Number.isFinite);
    if (!numbers.length) return `<p class="at-empty">当前指标暂无有效数据。</p>`;
    const line = type === "line";
    const valueLabels = values.map(v => v === null ? "未采集" : `${numeric.format(v)} ${unit}`.trim());
    let lo = Math.min(...numbers), hi = Math.max(...numbers);
    if (!line) {
      lo = Math.min(0, lo);
      hi = Math.max(0, hi);
    }
    if (lo === hi) {
      const pad = Math.max(1, Math.abs(lo) * 0.1);
      lo = lo > 0 ? Math.max(0, lo - pad) : lo;
      hi += pad;
      if (reverse && unit === "名" && numbers[0] >= 1) lo = Math.max(1, lo);
    }
    const dx = 246 / values.length;
    const x = i => 46 + (i + 0.5) * dx;
    const y = v => 14 + 96 * (reverse ? v - lo : hi - v) / (hi - lo);
    const ticks = [lo, hi];
    if (lo < 0 && hi > 0) ticks.push(0);
    else if (unit !== "名" || hi - lo >= 2) ticks.push(unit === "名" ? Math.round((hi+lo)/2) : (hi+lo)/2);
    const grid = ticks.map(v => {
      // Keep the zero baseline legible for highly asymmetric gains and losses.
      if (v !== 0 && lo < 0 && hi > 0 && Math.abs(y(v)-y(0)) < 14) return "";
      const text = numeric.format(v);
      const label = text.length > 6 ? compact.format(v) : text;
      return `<line class="at-gridline${v === 0 ? " at-zero" : ""}" x1="46" x2="292" y1="${y(v)}" y2="${y(v)}"/>
        <text x="40" y="${y(v)+3}" text-anchor="end">${esc(label)}</text>`;
    }).join("");
    const indexes = last >= 4 ? [0, Math.round(last/2), last] : last ? [0, last] : [0];
    const sameDay = labels.every(label => label.slice(0, 10) === labels[0].slice(0, 10));
    const axis = indexes.map(i => {
      const pos = !last ? "middle" : i === 0 ? "start" : i === last ? "end" : "middle";
      const px = pos === "start" ? 46 : pos === "end" ? 292 : x(i);
      const label = labels[i];
      const text = /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}/.test(label)
        ? sameDay ? label.slice(11, 16) : label.slice(5, 10)
        : label.length > 10 ? label.slice(0, 7) + "…"
          : /[\u4e00-\u9fff]/.test(label) && label.length > 7 ? label.slice(0, 6) + "…" : label;
      return `<text x="${px}" y="130" text-anchor="${pos}">${esc(text)}</text>`;
    }).join("");
    const path = line ? values.map((v, i) =>
      v == null ? "" : `${i && values[i-1] != null ? "L" : "M"}${x(i)} ${y(v)}`).join(" ") : "";
    const width = Math.min(31, dx * 0.68);
    const marks = values.map((v, i) => {
      let shape = "";
      if (v != null) {
        if (line) shape = `<circle cx="${x(i)}" cy="${y(v)}" r="3"/>`;
        else shape = `<rect class="at-bar${v < 0 ? " at-negative" : ""}" rx="2" x="${x(i)-width/2}" y="${Math.min(y(v),y(0))}" width="${width}" height="${Math.max(1,Math.abs(y(0)-y(v)))}"/>`;
      }
      return `<g class="at-mark${i === last ? " at-picked" : ""}">
        <line x1="${x(i)}" x2="${x(i)}" y1="6" y2="116"/>${shape}
        <rect class="at-hit" data-at-index="${i}" x="${46+i*dx}" y="2" width="${dx}" height="116"/>
      </g>`;
    }).join("");
    return `<div class="at-plot" role="slider" tabindex="0" aria-label="${esc(title)}" aria-valuemin="1" aria-valuemax="${last+1}" aria-valuenow="${last+1}" aria-valuetext="${esc(labels[last]+" · "+valueLabels[last])}">
      <svg viewBox="0 0 300 138" aria-hidden="true">${grid}${axis}${path ? `<path class="at-trace" d="${path}"/>` : ""}${marks}</svg>
      </div>
      <div class="at-readout">
        <button type="button" aria-label="上一个数据点" data-at-move="-1" ${last ? "" : "disabled"}>‹</button>
        <span><span class="at-key">${esc(labels[last])}</span> <strong>${esc(valueLabels[last])}</strong></span>
        <button type="button" aria-label="下一个数据点" data-at-move="1" disabled>›</button>
      </div>
      <details class="at-data">
        <summary>数据明细（${last+1}）${reverse ? " · 排名越小越靠前" : ""}</summary>
        <div><table aria-label="${esc(title)}"><tbody>${labels.map((label,i) =>
          `<tr><th scope="row">${esc(label)}</th><td>${esc(valueLabels[i])}</td></tr>`).join("")}</tbody></table></div>
      </details>`;
  }

  function charts(sources) {
    if (!Array.isArray(sources)) return "";
    let html = "";
    sources.slice(0,5).forEach((source,i) => {
      if (!Array.isArray(source?.charts)) return;
      const entries = source.charts.slice(0,3).map(series).filter(Boolean);
      if (!entries.length) return;
      const open = !html;
      html += `<details class="at-source" ${open ? "open" : ""}>
        <summary><b>[${i+1}]</b> ${esc(source.label)}</summary>
        <div class="at-switch">
          ${entries.map((entry,j) => `<button type="button" aria-pressed="${j === 0}" data-at-chart="${esc(JSON.stringify(entry))}">${esc(entry.title)}</button>`).join("")}
        </div>
        <div class="at-pane">${open ? pane(entries[0]) : ""}</div>
      </details>`;
    });
    return html ? `<div class="at-charts">${html}</div>` : "";
  }
  function loadChart(button) {
    const source = button.closest(".at-source");
    for (const item of source.querySelectorAll("[data-at-chart]")) {
      item.setAttribute("aria-pressed", String(item === button));
    }
    source.querySelector(".at-pane").innerHTML = pane(JSON.parse(button.dataset.atChart));
  }
  function point(root, index) {
    const marks = root.querySelectorAll(".at-mark");
    const n = Math.min(marks.length - 1, Math.max(0, index));
    if (!marks[n]) return;
    const plot = root.querySelector(".at-plot");
    marks.forEach((mark,i) => mark.classList.toggle("at-picked", i === n));
    const [key,value] = root.querySelector("table").rows[n].cells;
    root.querySelector(".at-key").textContent = key.textContent;
    root.querySelector(".at-readout strong").textContent = value.textContent;
    plot.setAttribute("aria-valuenow", n+1);
    plot.setAttribute("aria-valuetext", key.textContent + " · " + value.textContent);
    root.querySelector('[data-at-move="-1"]').disabled = n === 0;
    root.querySelector('[data-at-move="1"]').disabled = n === marks.length-1;
  }
  // Delegate across historical messages. Only expand the SVG for a visible source.
  document.addEventListener("toggle", event => {
    const source = event.target;
    if (source.open && source.matches(".at-charts > .at-source") && !source.querySelector(".at-pane").firstElementChild) {
      loadChart(source.querySelector("[data-at-chart]"));
    }
  }, true);
  document.addEventListener("pointermove", event => {
    const hit = event.target;
    if (event.pointerType === "mouse" && hit.matches(".at-charts .at-hit") && !hit.parentElement.classList.contains("at-picked")) {
      point(hit.closest(".at-pane"), +hit.dataset.atIndex);
    }
  });
  document.addEventListener("click", event => {
    const node = event.target.closest(".at-charts [data-at-chart], .at-charts [data-at-move], .at-charts .at-hit");
    if (!node) return;
    if (node.dataset.atChart) return loadChart(node);
    const root = node.closest(".at-pane");
    const n = +root.querySelector(".at-plot").getAttribute("aria-valuenow") - 1;
    point(root, node.dataset.atMove ? n + Number(node.dataset.atMove) : +node.dataset.atIndex);
  });
  document.addEventListener("keydown", event => {
    if (!event.target.matches?.(".at-charts .at-plot")) return;
    const n = +event.target.getAttribute("aria-valuenow") - 1;
    const next = {Home:0, End:Infinity, ArrowLeft:n-1, ArrowDown:n-1, ArrowRight:n+1, ArrowUp:n+1}[event.key];
    if (next == null) return;
    event.preventDefault();
    point(event.target.closest(".at-pane"), next);
  });
  return {templates, charts};
})();
