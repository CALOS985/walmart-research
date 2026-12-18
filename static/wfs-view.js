(() => {
  "use strict";

  const esc = value => String(value ?? "").replace(/[&<>"']/g, char =>
    ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"})[char]);
  const dollars = new Intl.NumberFormat("en-US", {style: "currency", currency: "USD"});
  const money = value => value == null ? "—" : dollars.format(value);
  const pageSize = 20;
  const measure = (id, label, unit, sample) => `<label class="field"><span>${label} <small class="wfs-${unit}-unit"></small></span>
    <input class="input" id="wfs-${id}" type="number" min="0" step="any" inputmode="decimal" placeholder="${sample}" required></label>`;
  const toggle = (id, label, price) => `<label class="wfs-option"><input type="checkbox" class="checkbox" id="wfs-${id}">
    <span>${label}</span><small>+${price}</small></label>`;
  const bullets = rows => rows.map(([label, value]) => `<div><dt>${esc(label)}</dt><dd>${value}</dd></div>`).join("");
  const table = (label, heading, rows) => `<div class="wfs-table-wrap" role="region" aria-label="${label}" tabindex="0">
    <table class="wfs-table wfs-rate-table"><thead><tr><th scope="col">${label}</th><th scope="col">${heading}</th></tr></thead>
    <tbody>${rows.map(([name, value]) => `<tr><th scope="row">${esc(name)}</th><td>${esc(value)}</td></tr>`).join("")}</tbody></table></div>`;
  const standardRates = wfsFees.standardBrackets.map(([max, base, from]) => [
    max === 1 ? "≤ 1 lb" : max === Infinity ? "≥ 51 lb" : max === from ? `${from} lb` : `${from}–${max} lb`,
    money(base) + (max > from ? ` + 超出 ${from} lb 的部分 $0.40/lb` : "")
  ]);

  const template = `
    <div class="wfs-toolbar">
      <div class="wfs-modes" role="group" aria-label="估算方式">
        <button type="button" data-wfs-mode="single" aria-pressed="true">单件估算</button>
        <button type="button" data-wfs-mode="bulk" aria-pressed="false">批量估算</button>
      </div>
      <span>美国站 · USD</span>
    </div>
    <div class="wfs-grid" id="wfs-single">
      <form class="panel wfs-panel" id="wfs-form">
        <div class="wfs-panel-head"><h2>商品参数</h2><button type="button" class="row-action" id="wfs-example">填写示例</button></div>
        <fieldset class="wfs-fieldset">
          <legend>包装尺寸与重量</legend>
          <div class="wfs-inputs">
            <label class="field"><span>计量单位</span><select class="input" id="wfs-unit">
              <option value="in/lb">英寸 / 磅</option><option value="cm/kg">厘米 / 千克</option>
            </select></label>
            ${measure("weight", "重量", "weight", "6")}
          </div>
          <div class="wfs-inputs wfs-dimensions">
            ${measure("length", "长", "length", "12")}
            ${measure("width", "宽", "length", "10")}
            ${measure("height", "高", "length", "10")}
          </div>
        </fieldset>
        <fieldset class="wfs-fieldset">
          <legend>售价与类目 <small>选填</small></legend>
          <div class="wfs-inputs">
            <label class="field"><span>零售价 <small>USD</small></span>
              <input class="input" id="wfs-price" type="number" min="0" max="1000000000" step="any" inputmode="decimal" placeholder="29.99"></label>
            <label class="field"><span>商品类目</span><select class="input" id="wfs-category">
              <option value="">选择 Walmart 类目</option>
              ${[...wfsFees.categories.keys()].map(name => `<option>${esc(name)}</option>`).join("")}
            </select></label>
          </div>
        </fieldset>
        <fieldset class="wfs-fieldset">
          <legend>附加费与预处理</legend>
          <div class="wfs-options">
            ${toggle("apparel", "服饰", "$0.50")}${toggle("hazmat", "危险品", "$0.50")}
            ${toggle("polybag", "套袋", "$0.60")}${toggle("label", "贴标", "$0.45")}
          </div>
        </fieldset>
        <p class="wfs-error" id="wfs-single-error" role="alert" hidden></p>
        <div class="wfs-actions"><button class="btn primary" type="submit">估算费用</button><button class="btn" type="button" id="wfs-reset-single">重置</button></div>
      </form>
      <div class="wfs-result-stack">
        <section class="panel wfs-panel wfs-result" aria-labelledby="wfs-result-title">
          <div class="wfs-panel-head"><h2 id="wfs-result-title">费用预估</h2><span class="wfs-tier" id="wfs-tier" hidden></span></div>
          <div class="wfs-total">
            <div class="wfs-total-caption">已估费用合计 <span>USD / 件</span></div>
            <strong id="wfs-total" aria-live="polite">—</strong>
            <small>配送 + 预处理 + 佣金</small>
          </div>
          <dl id="wfs-fees-breakdown" class="wfs-breakdown"></dl>
          <div id="wfs-result-note" class="wfs-note" hidden></div>
          <details class="wfs-details" id="wfs-detail" hidden>
            <summary>计费重量与费用明细</summary><dl class="wfs-breakdown" id="wfs-detail-rows"></dl>
          </details>
        </section>
        <section class="panel wfs-panel" aria-labelledby="wfs-storage-title">
          <div class="wfs-panel-head"><h2 id="wfs-storage-title">仓储费</h2><span class="wfs-unit-label">USD / 件 / 月</span></div>
          <dl class="wfs-breakdown" id="wfs-storage"></dl>
        </section>
      </div>
    </div>
    <section class="panel wfs-panel" id="wfs-bulk" hidden aria-labelledby="wfs-bulk-title">
      <div class="wfs-panel-head wfs-bulk-head">
        <div><h2 id="wfs-bulk-title">批量费用估算</h2><p>按原模板从第 4 行填写商品，从此处导出计算结果。</p></div>
        <a class="btn" href="/assets/wfs-cost-template.xlsx" download="wfs-cost-calculator-template.xlsx" data-native-download>下载模板</a>
      </div>
      <div class="wfs-drop" id="wfs-drop">
        <div><strong>拖放已填写的 XLSX 文件</strong><small>最大 5 MB · 在当前浏览器处理</small></div>
        <button type="button" class="btn primary" id="wfs-browse">选择文件</button>
        <input type="file" id="wfs-file" accept=".xlsx" hidden>
      </div>
      <p id="wfs-bulk-status" role="status" class="wfs-note" hidden></p>
      <div id="wfs-bulk-results" hidden>
        <div class="wfs-bulk-tools">
          <div id="wfs-bulk-counts" class="wfs-counts"></div>
          <div class="wfs-actions">
            <label class="wfs-filter">查看 <select class="input" id="wfs-bulk-filter"><option value="all">全部商品</option><option value="invalid">待修正</option></select></label>
            <button type="button" class="btn primary" id="wfs-download">导出 Excel</button>
            <button type="button" class="btn" id="wfs-clear-bulk">清空</button>
          </div>
        </div>
        <div class="wfs-table-wrap" role="region" aria-label="批量结果" tabindex="0">
          <table class="wfs-table">
            <thead><tr><th scope="col">源表行</th><th scope="col">商品编号</th><th scope="col">尺寸分级</th><th scope="col">计费重 lb</th>
            <th scope="col">配送费</th><th scope="col">预处理</th><th scope="col">佣金</th><th scope="col">已估费用 / 件</th>
            <th scope="col">常规仓储 / 月</th><th scope="col">旺季仓储 / 月</th><th scope="col">说明</th></tr></thead>
            <tbody id="wfs-bulk-rows"></tbody>
          </table>
        </div>
        <div class="wfs-pagination" id="wfs-pagination" hidden>
          <button type="button" class="btn small" id="wfs-prev">上一页</button><span id="wfs-page"></span>
          <button type="button" class="btn small" id="wfs-next">下一页</button>
        </div>
      </div>
      <details class="wfs-details">
        <summary>模板字段说明</summary>
        <ul><li>保留 Seller Input 工作表的前三行表头。每行填写英制或公制单位。</li>
        <li>可在模板 M3 加入 Hazmat 列。服饰、危险品、套袋或贴标填写 Yes 或 No。</li>
        <li>导出的 Excel 包含全部行、长期仓储费与待修正提示。</li></ul>
      </details>
    </section>
    <details class="panel wfs-panel wfs-rules">
      <summary>计费口径与费率来源</summary>
      <ul>
        <li>填写含生产商包装的尺寸与重量。标准件按体积重（立方英寸 ÷ 139）或实际重量计费，不足 1 lb 的标准件通常按实重。大件按实重计费。</li>
        <li>旺季为 10–12 月。仓储以 30 天为一个月估算，长期仓储费率自 2026 年 6 月 30 日起适用。</li>
        <li>佣金用输入售价估算。实际总售价可能含运费、包装费及其他收费。上市类目与实际费用请以 Seller Center 为准。</li>
        <li>已估费用合计包括配送、预处理和可计算的佣金。仓储、退货、入仓运输等费用单独核算。</li>
      </ul>
      <details class="wfs-details"><summary>标准配送费与附加费</summary>
        ${table("计费重量", "基础配送费 / 件", standardRates)}
        ${table("类型", "附加费 / 件", [
          ["服饰 / 危险品", "每项 $0.50"], ["售价低于 $10", "$1.00"],
          ["超尺寸 1", "$3.00"], ["超尺寸 2", "$20.00，按 90 lb 起算"]])}
        <p class="wfs-note">大件基础配送费 $155。实际重量向上取整后，超出 90 lb 的部分每磅 $0.80。</p>
      </details>
      <details class="wfs-details"><summary>仓储费率</summary>
        ${table("库存场景", "费率 / 立方英尺 / 月", wfsFees.storageRates.map(([name, rate]) => [name, money(rate)]))}
      </details>
      <details class="wfs-details"><summary>预处理服务费</summary>
        ${table("服务", "计划内 / 不合规补处理", [["套袋", "$0.60 / $0.80"], ["贴标", "$0.45 / $0.65"]])}
      </details>
      <details class="wfs-details"><summary>类目佣金费率</summary>
        ${table("商品类目", "估算费率", [...wfsFees.categories].map(([name, rate]) => [name, rate.label]))}
      </details>
      <div class="wfs-source-links">
        <a href="https://marketplacelearn.walmart.com/guides/Walmart%20Fulfillment%20Services%20(WFS)/WFS%20basics/WFS-fees" target="_blank" rel="noopener noreferrer">Walmart WFS 费率</a>
        <a href="https://marketplace.walmart.com/pricing/" target="_blank" rel="noopener noreferrer">Walmart 类目佣金</a>
        <a href="https://marketplacelearn.walmart.com/guides/Walmart%20Fulfillment%20Services%20%28WFS%29/Shipping%20to%20WFS/WFS-prep-services?locale=en-US" target="_blank" rel="noopener noreferrer">Walmart 预处理费</a>
      </div>
    </details>`;

  function setup(view) {
    const el = id => view.querySelector("#wfs-" + id);
    for (const button of view.querySelectorAll("[data-wfs-mode]")) {
      button.addEventListener("click", () => {
        const mode = button.dataset.wfsMode;
        for (const tab of view.querySelectorAll("[data-wfs-mode]")) {
          tab.setAttribute("aria-pressed", String(tab === button));
        }
        el("single").hidden = mode !== "single";
        el("bulk").hidden = mode !== "bulk";
      });
    }
    const form = el("form");
    const dimensions = ["length", "width", "height", "weight"];
    let unit = el("unit").value;
    let live = false;
    const setUnitLabels = () => {
      for (const [kind, metric, imperial] of [["length", "cm", "in"], ["weight", "kg", "lb"]]) {
        for (const label of view.querySelectorAll(`.wfs-${kind}-unit`)) label.textContent = unit === "cm/kg" ? metric : imperial;
      }
    };

    function renderSingle(result) {
      const valid = result && !result.error;
      const singleError = el("single-error");
      singleError.hidden = !result?.error;
      singleError.textContent = result?.error || "";
      el("tier").hidden = !valid;
      el("tier").textContent = valid ? result.tier : "";
      el("total").textContent = money(valid ? result.total : null);
      el("fees-breakdown").innerHTML = bullets([
        ["配送费", money(valid ? result.fulfillmentFee : null)],
        ["预处理费", money(valid ? result.prepFee : null)],
        ["销售佣金", money(valid ? result.referralFee : null)],
        ...(valid && result.net != null ? [["售价扣除已估费用", money(result.net)]] : [])
      ]);
      el("storage").innerHTML = bullets(valid ? result.storage.map(entry => [entry.label, money(entry.fee)]) :
        wfsFees.storageRates.map(([label]) => [label, "—"]));
      el("result-note").hidden = !valid || !result.notes.length;
      el("result-note").textContent = valid ? result.notes.join(" ") : "";
      el("detail").hidden = !valid;
      el("detail-rows").innerHTML = valid ? bullets([
        ["计费重量", `${result.shippingWeight} lb`],
        ["实际重量 / 体积重", `${result.weight.toFixed(2)} / ${result.dimWeight.toFixed(2)} lb`],
        ["最长边 / 最长边加围长", `${result.longest.toFixed(2)} / ${result.lengthGirth.toFixed(2)} in`],
        ["包装体积", `${result.cubicFeet.toFixed(4)} ft³`],
        ["基础配送费", money(result.baseFee)],
        ...result.surcharges.map(([label, value]) => [label + "附加费", money(value)]),
        ...result.prep.map(([label, value]) => [label, money(value)]),
        ...(result.referralFee != null ? [["类目费率", esc(result.referralRate)]] : [])
      ]) : "";
    }

    function estimate() {
      const input = {unit, price: el("price").value ? el("price").valueAsNumber : null, category: el("category").value};
      for (const name of dimensions) input[name] = el(name).valueAsNumber;
      for (const name of ["apparel", "hazmat", "polybag", "label"]) input[name] = el(name).checked;
      renderSingle(wfsFees.calculate(input));
    }
    form.addEventListener("submit", event => {
      event.preventDefault();
      live = true;
      estimate();
    });
    form.addEventListener("input", event => {
      if (live && event.target !== el("unit")) estimate();
    });
    el("unit").addEventListener("change", event => {
      const next = event.target.value;
      for (const name of dimensions) {
        const input = el(name);
        if (!Number.isFinite(input.valueAsNumber)) continue;
        const factor = name === "weight" ? wfsFees.KG_PER_LB : wfsFees.CM_PER_IN;
        const value = next === "cm/kg" ? input.valueAsNumber * factor : input.valueAsNumber / factor;
        input.value = Number(value.toPrecision(14));
      }
      unit = next;
      setUnitLabels();
      if (live) estimate();
    });
    el("reset-single").addEventListener("click", () => {
      form.reset();
      unit = el("unit").value;
      setUnitLabels();
      live = false;
      renderSingle(null);
    });
    el("example").addEventListener("click", () => {
      for (const [key, value] of Object.entries({length: 12, width: 10, height: 10, weight: 6})) {
        const factor = key === "weight" ? wfsFees.KG_PER_LB : wfsFees.CM_PER_IN;
        el(key).value = unit === "cm/kg" ? Number((value * factor).toPrecision(14)) : value;
      }
      el("price").value = "29.99";
      el("category").value = "Sporting Goods";
      for (const key of ["apparel", "hazmat", "polybag", "label"]) el(key).checked = false;
      live = true;
      estimate();
    });
    setUnitLabels();
    renderSingle(null);

    let rows = [], page = 1, loadId = 0;
    function renderBulk() {
      const invalid = rows.filter(row => row.result.error).length;
      const selected = el("bulk-filter").value === "invalid" ? rows.filter(row => row.result.error) : rows;
      const pages = Math.max(1, Math.ceil(selected.length / pageSize));
      page = Math.min(page, pages);
      el("bulk-results").hidden = !rows.length;
      el("bulk-counts").innerHTML = `<strong>${rows.length} 件商品</strong>
        <span>${rows.length - invalid} 件已估算</span><span class="${invalid ? "wfs-error" : ""}">${invalid} 件待修正</span>`;
      el("pagination").hidden = pages === 1;
      el("page").textContent = `${page} / ${pages}`;
      el("prev").disabled = page === 1;
      el("next").disabled = page === pages;
      el("bulk-rows").innerHTML = selected.slice((page - 1) * pageSize, page * pageSize).map(({row, id, result}) => {
        const first = `<td>${row}</td><th scope="row">${esc(id)}</th>`;
        if (result.error) return `<tr>${first}<td colspan="9" class="wfs-error">${esc(result.error)}</td></tr>`;
        return `<tr>${first}<td>${esc(result.tier)}</td><td>${result.shippingWeight}</td><td>${money(result.fulfillmentFee)}</td>
          <td>${money(result.prepFee)}</td><td>${money(result.referralFee)}</td><td><strong>${money(result.total)}</strong></td>
          <td>${money(result.storage[0].fee)}</td><td>${money(result.storage[1].fee)}</td>
          <td class="wfs-row-notes">${esc(result.notes.join(" ")) || "—"}</td></tr>`;
      }).join("") || '<tr><td colspan="11">没有待修正的商品。</td></tr>';
    }
    function status(message, error = false) {
      const element = el("bulk-status");
      element.hidden = !message;
      element.textContent = message;
      element.classList.toggle("wfs-error", error);
    }
    async function importFile(file) {
      const id = ++loadId;
      el("file").value = "";
      rows = [];
      page = 1;
      el("bulk-filter").value = "all";
      renderBulk();
      status("正在读取文件…");
      try {
        if (!/\.xlsx$/i.test(file.name)) throw new Error("请选择 .xlsx 文件。");
        if (file.size > wfsBulk.maxBytes) throw new Error("文件超过 5 MB。");
        const bytes = await file.arrayBuffer();
        if (id !== loadId) return;
        rows = wfsBulk.read(bytes);
        status(file.name);
        renderBulk();
      } catch (error) {
        if (id === loadId) status(error.message || "无法读取 XLSX 文件。", true);
      }
    }
    const drop = el("drop");
    el("browse").addEventListener("click", () => el("file").click());
    el("file").addEventListener("change", event => {
      const file = event.target.files[0];
      if (file) importFile(file);
    });
    drop.addEventListener("dragover", event => { event.preventDefault(); drop.classList.add("wfs-over"); });
    drop.addEventListener("dragleave", event => {
      if (!drop.contains(event.relatedTarget)) drop.classList.remove("wfs-over");
    });
    drop.addEventListener("drop", event => {
      event.preventDefault();
      drop.classList.remove("wfs-over");
      const file = event.dataTransfer.files[0];
      if (file) importFile(file);
    });
    el("bulk-filter").addEventListener("change", () => { page = 1; renderBulk(); });
    el("prev").addEventListener("click", () => { page--; renderBulk(); });
    el("next").addEventListener("click", () => { page++; renderBulk(); });
    el("download").addEventListener("click", () => {
      if (!rows.length) return;
      try { wfsBulk.download(rows); }
      catch { status("导出失败，请重试。", true); }
    });
    el("clear-bulk").addEventListener("click", () => {
      loadId++;
      rows = [];
      page = 1;
      status("");
      renderBulk();
    });
  }

  let view;
  globalThis.wfsView = {
    mount(root) {
      if (!view) {
        view = document.createElement("div");
        view.className = "wfs-view";
        view.innerHTML = template;
        setup(view);
      }
      root.replaceChildren(view);
    }
  };
})();
