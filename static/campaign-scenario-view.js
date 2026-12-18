(() => {
  "use strict";

  const esc = value => String(value ?? "").replace(/[&<>"']/g, c =>
    ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"})[c]);
  const dollar = new Intl.NumberFormat("en-US", {style: "currency", currency: "USD"});
  const micro = new Intl.NumberFormat("en-US", {style: "currency", currency: "USD", maximumFractionDigits: 4});
  const num = new Intl.NumberFormat("en-US", {maximumFractionDigits: 2});
  const fmt = (value, type = "money") => {
    if (!Number.isFinite(value)) return "—";
    if (type === "money") return dollar.format(value);
    if (type === "cpc") return micro.format(value);
    return num.format(value) + (type === "percent" ? "%" : type === "roas" ? "×" : "");
  };

  const input = (group, key, label, unit = "", options = {}) => {
    const {max = 1e12, min = 0, int = false, hint = ""} = options;
    return `<label class="campaign-field"><span>${label} <small>${unit}</small></span>
      <input class="input" id="campaign-${group}-${key}" type="number" min="${min}" max="${max}"
        step="${int ? 1 : "any"}" inputmode="${int ? "numeric" : "decimal"}"
        data-group="${group}" data-key="${key}" placeholder="—">
      ${hint ? `<small>${hint}</small>` : ""}</label>`;
  };
  const select = (group, key, label, choices) => `<label class="campaign-field"><span>${label}</span>
    <select class="input" id="campaign-${group}-${key}" data-group="${group}" data-key="${key}">
      ${choices.map(([value, name]) => `<option value="${esc(value)}">${esc(name)}</option>`).join("")}
    </select></label>`;
  const windowOptions = [3, 14, 30].map(days => [days, `点击后 ${days} 天`]);
  const groupFields = (title, children, open = false) => `<details class="campaign-fields" ${open ? "open" : ""}>
    <summary>${title}</summary><div class="campaign-fields-grid">${children.join("")}</div></details>`;
  const daysInput = group => input(group, "days", group === "plan" ? "投放天数" : "报表周期", "天", {min: 1, max: 3650, int: true});

  const fields = {
    actual: groupFields("Ad Center 报表数据", [
      daysInput("actual"), select("actual", "window", "点击归因窗口", windowOptions),
      input("actual", "spend", "广告花费", "USD"), input("actual", "clicks", "点击量", "次", {int: true}),
      input("actual", "impressions", "曝光量", "次", {int: true}),
      input("actual", "directUnits", "广告商品归因件数", "件", {int: true}),
      input("actual", "directSales", "广告商品归因销售额", "USD", {hint: "填退款前金额"}),
      input("actual", "onlineSales", "线上归因总销售额", "USD", {hint: "报表总额，选填"}),
    ], true) + groupFields("其他归因与结算 · 选填", [
      input("actual", "directOrders", "广告商品订单", "单", {int: true, hint: "用于转化链路和 CPA"}),
      input("actual", "onlineOrders", "线上归因总订单", "单", {int: true}),
      input("actual", "otherSales", "同品牌其他商品归因", "USD"),
      input("actual", "inStoreSales", "线下归因销售额", "USD"),
      input("actual", "storeSales", "同期店铺总销售额", "USD"),
      input("actual", "refund", "广告商品退款总额", "USD"),
      input("actual", "commission", "广告商品结算净佣金", "USD"),
    ]),
    plan: groupFields("预算与转化假设", [
      input("plan", "daily", "计划日预算", "USD"), daysInput("plan"),
      input("plan", "utilization", "预算使用率", "%", {max: 100}),
      input("plan", "totalBudget", "活动总预算上限", "USD", {hint: "选填"}),
      input("plan", "cpc", "预计平均 CPC", "USD", {hint: "可用实际报表校准"}),
      input("plan", "unitRate", "每 100 次点击售出", "件"),
      input("plan", "ctr", "预计 CTR", "%", {max: 100}),
    ], true) + groupFields("投放设置与订单假设", [
      select("plan", "targeting", "定向方式", [["auto", "自动定向"], ["manual", "手动关键词"]]),
      select("plan", "strategy", "竞价策略", [["fixed", "固定竞价"], ["dynamic", "动态竞价"]]),
      input("plan", "bid", "基础出价", "USD", {hint: "用于核对出价门槛"}),
      select("plan", "window", "参考归因窗口", windowOptions),
      input("plan", "unitsPerOrder", "每单平均件数", "件", {min: 1}),
      input("plan", "organicSales", "同期非广告销售估计", "USD"),
    ])
  };
  const costFields = groupFields("商品成本与退货", [
    `<div class="campaign-zero-options" id="campaign-zero-options">
      <p id="campaign-zero-list"></p>
      <button class="btn small" type="button" id="campaign-zero" aria-describedby="campaign-zero-list">确认以上费用为 0</button>
    </div>`,
    select("cost", "category", "Walmart 合同类目", [["", "选择类目"], ...[...wfsFees.categories.keys()].map(name => [name, name])]),
    input("cost", "customRate", "自填佣金率", "%", {max: 100, hint: "选填，填后优先使用"}),
    input("cost", "cogs", "采购成本", "USD/件"), input("cost", "inbound", "头程运费", "USD/件"),
    input("cost", "duty", "关税", "USD/件"), input("cost", "fulfillment", "配送与预处理", "USD/件"),
    input("cost", "storage", "仓储分摊", "USD/件"),
    input("cost", "refundRate", "预计全额退款率", "%", {max: 100}),
    input("cost", "returnFee", "每件退货处理费", "USD"),
    input("cost", "fixed", "周期内其他费用", "USD"),
  ]);
  const template = `
    <div class="campaign-toolbar">
      <div class="campaign-modes" role="group" aria-label="广告测算模式">
        <button type="button" data-mode="actual" aria-pressed="true">实际核算</button>
        <button type="button" data-mode="plan" aria-pressed="false">情景测算</button>
      </div>
      <div class="campaign-actions">
        <button class="btn small primary" type="button" id="campaign-enter">填写报表</button>
        <button class="btn small" type="button" id="campaign-example">试用示例</button>
        <button class="btn small" type="button" id="campaign-copy" hidden>复制到我的测算</button>
        <button class="btn small" type="button" id="campaign-import">导入备份</button>
        <input id="campaign-file" type="file" accept=".json,.csv" hidden>
        <details class="campaign-export" data-dropdown><summary class="btn small">导出</summary>
          <div><button type="button" data-export="csv">导出 CSV</button><button type="button" data-export="json">导出 JSON</button></div>
        </details>
      </div>
    </div>
    <div class="campaign-context">
      <span id="campaign-mine" class="campaign-context-tag">我的测算 · 仅在当前标签页暂存</span>
      <span id="campaign-demo" class="campaign-badge" hidden>示例数据 · 试算不影响我的测算</span>
      <span id="campaign-context"></span>
    </div>
    <p class="campaign-status" role="status" id="campaign-status" hidden></p>
    <div class="campaign-audit campaign-review" id="campaign-review" hidden>
      <span id="campaign-review-message"></span>
      <button class="btn small" type="button" id="campaign-confirm">确认已核对带入数据</button>
    </div>
    <div class="campaign-audit" id="campaign-audit" hidden>
      <div><strong id="campaign-summary"></strong> <span id="campaign-audit-hint"></span></div>
      <button class="btn small" type="button" id="campaign-jump">核对成本</button>
    </div>
    <div class="campaign-metrics" id="campaign-metrics" aria-label="核心指标"></div>
    <section class="panel campaign-panel campaign-price-panel" aria-labelledby="campaign-price-title">
      <div>
        <h2 id="campaign-price-title">产品售价</h2>
        <p id="campaign-price-note" class="campaign-muted"></p>
      </div>
      ${input("cost", "productPrice", "共用产品售价", "USD/件")}
      <div id="campaign-report-source">
        ${select("actual", "salesSource", "销售额来源", [["report", "Ad Center 报表金额"], ["unit", "产品售价 × 归因件数"]])}
      </div>
      <div id="campaign-price-override" hidden>
        ${input("plan", "price", "情景售价", "USD/件", {hint: "留空时使用共用产品售价"})}
      </div>
      <div class="campaign-effective-price"><span id="campaign-price-label">计算采用单价</span><strong id="campaign-effective-price">—</strong></div>
    </section>
    <div id="campaign-checks" class="campaign-checks" hidden></div>
    <section class="panel campaign-panel campaign-flow-panel" aria-labelledby="campaign-flow-title">
      <div class="campaign-panel-head"><h2 id="campaign-flow-title">流量与转化链路</h2><span class="campaign-context-tag" id="campaign-flow-mode"></span></div>
      <div id="campaign-flow"></div>
    </section>
    <div class="campaign-layout">
      <section class="panel campaign-panel" aria-labelledby="campaign-input-title">
        <div class="campaign-panel-head"><h2 id="campaign-input-title">输入数据</h2><button class="row-action" type="button" id="campaign-calibrate" hidden>沿用实际数据</button></div>
        <p id="campaign-input-hint" class="campaign-muted"></p>
        <div id="campaign-actual-fields">${fields.actual}</div>
        <div id="campaign-plan-fields" hidden>${fields.plan}</div>
        ${costFields}
        <div class="campaign-actions campaign-input-actions">
          <button class="btn small" type="button" id="campaign-baseline">记录比较基准</button>
          <button class="row-action" type="button" id="campaign-remove-baseline" hidden>移除基准</button>
          <button class="row-action" type="button" id="campaign-reset">清空</button>
        </div>
        <p id="campaign-baseline-label" class="campaign-muted" hidden></p>
      </section>
      <div class="campaign-panels">
        <section class="panel campaign-panel" aria-labelledby="campaign-profit-title">
          <div class="campaign-panel-head"><h2 id="campaign-profit-title">每一笔销售的去向</h2><span class="campaign-muted">广告商品 · USD</span></div>
          <div id="campaign-profit"></div>
        </section>
        <details class="panel campaign-panel campaign-report">
          <summary>投放报表明细</summary>
          <div id="campaign-funnel"></div>
        </details>
        <section class="panel campaign-panel" id="campaign-sensitivity-panel" hidden aria-labelledby="campaign-sensitivity-title">
          <div class="campaign-panel-head"><h2 id="campaign-sensitivity-title">CPC 变化对利润的影响</h2></div>
          <p class="campaign-muted">固定预算使用率、转化率和成本。</p>
          <div id="campaign-sensitivity"></div>
        </section>
      </div>
    </div>
    <details class="panel campaign-panel campaign-rules">
      <summary>计费规则与统计口径</summary>
      <ul>
        <li>手工填写成本或明确确认 0 后，才会计算利润和保本指标。采购成本请单独填写。其他空白费用可一起确认，已填金额保持不变。</li>
        <li>我的测算与示例分开暂存。关闭标签页前可导出备份，导入仅支持本工具生成的文件。</li>
        <li>美国站 Sponsored Products 按点击计费，采用结合竞价与相关性的二价竞价。情景测算使用报表平均 CPC 或手动输入的平均 CPC。</li>
        <li>预算按日预算 × 天数与总预算上限中较小的金额，再乘使用率。真实活动的日预算结转与消耗以 Ad Center 为准。</li>
        <li>使用同一广告商品、报表范围和点击归因窗口的数据。Snapshot v2 中的 advertisedSkuSales 和 advertisedSkuUnits 分别对应广告商品线上归因销售额与件数。利润只使用广告商品收入，计入整笔广告花费。</li>
        <li>实际核算可采用报表金额或按共用售价 × 归因件数估算。按售价估算时退款和佣金使用设定的费率。情景测算默认使用共用售价，填写情景售价可单独调价。</li>
        <li>利润使用扣退款后的销售，减采购、头程、关税、履约、仓储、预计退货处理、佣金、周期费用和广告费。实际退款、净佣金可用结算数据覆盖。佣金用平均成交价估算，退货的已发生商品和履约成本保留。</li>
        <li>保本 CPC 和保本 ROAS 使用当前销量、成本和流量，适合比较情景。归因销售与广告带来的增量销售是两个不同指标。</li>
      </ul>
      <div class="campaign-source-links">
        <a target="_blank" rel="noopener noreferrer" href="https://marketplacelearn.walmart.com/guides/Growth%20opportunities/Walmart%20Connect/Advertise-with-Walmart-Connect-sponsored-search">竞价规则</a>
        <a target="_blank" rel="noopener noreferrer" href="https://developer.walmart.com/advertising-partners-search/docs/create-new-campaign">预算与策略</a>
        <a target="_blank" rel="noopener noreferrer" href="https://developer.walmart.com/advertising-partners-search/docs/add-new-item-to-an-ad-group">出价门槛</a>
        <a target="_blank" rel="noopener noreferrer" href="https://developer.walmart.com/advertising-partners-search/docs/parameters-generated-by-snapshot-reports-v2-updated">报表归因指标</a>
        <a target="_blank" rel="noopener noreferrer" href="https://marketplace.walmart.com/pricing/">类目佣金</a>
      </div>
    </details>`;

  const rowList = rows => `<dl class="campaign-lines">${rows.map(([label, value]) =>
    `<div><dt>${label}</dt><dd>${value}</dd></div>`).join("")}</dl>`;
  const metric = (label, value, flavor, difference = null) => `
    <div class="campaign-metric ${flavor || ""}"><span>${label}</span><strong>${value}</strong>
    ${difference ? `<small>较基准 ${difference}</small>` : ""}</div>`;

  function conversionFlow(result) {
    const steps = [["impressions", "曝光", "次"], ["clicks", "点击", "次"],
      ["units", "广告商品售出件数", "件"], ["directOrders", "广告商品订单", "单"]];
    const highest = Math.log1p(Math.max(1, ...steps.map(([key]) => result[key] ?? 0)));
    return `<ol class="campaign-flow-steps">${steps.map(([key, label, unit]) => {
      const value = result[key];
      const height = value > 0 ? Math.max(6, Math.log1p(value) / highest * 100) : 0;
      return `<li data-step="${key}"><span>${label}</span>
        <div class="campaign-step-value"><strong>${fmt(value, "number")}</strong><small>${unit}</small></div>
        <div class="campaign-step-track" aria-hidden="true"><span style="height:${height}%"></span></div></li>`;
    }).join("")}</ol>
    <div class="campaign-flow-footer"><span>柱高为对数比例</span>
      ${result.directOrders == null ? "<span>广告商品订单缺失时显示 —</span>" : ""}</div>
    <div class="campaign-flow-rates">
      ${metric("CTR 点击率", fmt(result.ctr, "percent"))}
      ${metric("每百次点击售出", result.unitRate == null ? "—" : fmt(result.unitRate, "number") + " 件")}
      ${metric("CPC 平均点击成本", fmt(result.cpc, "cpc"))}
      ${metric("CPA 每单广告成本", fmt(result.directCpa))}
    </div>`;
  }

  const costLines = [
    ["purchaseCost", "采购成本", "#648e88"], ["inboundCost", "头程运费", "#8db3a7"],
    ["dutyCost", "关税", "#b3cabc"], ["fulfillmentCost", "配送与预处理", "#6789a5"],
    ["storageCost", "仓储分摊", "#a1b8cd"], ["refund", "退款", "#cb9c64"],
    ["commission", "净佣金", "#a890bc"], ["returnCost", "预计退货处理费", "#e3c499"],
    ["fixed", "周期内其他费用", "#b1bfc3"], ["spend", "广告花费", "#3e7591"],
  ];
  function salesAllocation(result, actual) {
    const share = amount => result.sales > 0 && Number.isFinite(amount) ? fmt(amount / result.sales * 100, "percent") : "—";
    const loss = result.profit < 0;
    const profitLabel = loss ? "亏损" : actual ? "贡献利润" : "预计贡献利润";
    const total = result.sales - (loss ? result.profit : 0);
    const showStack = result.sales > 0 && Number.isFinite(result.profit) && Number.isFinite(total);
    const lines = [...costLines, ["profit", profitLabel, loss ? "#ad5041" : "#116b52"]];
    const stack = showStack ? `<div class="campaign-sales-stack" aria-hidden="true">
      ${lines.filter(([key]) => result[key] > 0).map(([key, label, color]) => `<span data-allocation="${key}"
        style="width:${result[key] / total * 100}%;background:${color}" title="${label} ${fmt(result[key])}"></span>`).join("")}
      ${loss ? `<i class="campaign-sales-limit" style="left:${result.sales / total * 100}%"></i>` : ""}
    </div>` : "";
    const summaryRow = (label, amount, tone = "") => `<tr class="campaign-allocation-summary ${tone}"><th scope="row">${label}</th>
      <td>${fmt(amount)}</td><td>${share(amount)}</td></tr>`;
    return `<div class="campaign-sales-amount"><span>退货前归因销售额</span><strong>${fmt(result.sales)}</strong></div>
    ${stack}
    ${loss && showStack ? '<p class="campaign-allocation-note campaign-deficit">竖线为销售额，右侧为未被收入覆盖的支出。</p>' : ""}
    <table class="campaign-allocation"><thead><tr><th scope="col">销售去向</th><th scope="col">金额</th><th scope="col">占销售额</th></tr></thead>
    <tbody>${costLines.map(([key, label, color]) => `<tr data-cost="${key}"><th scope="row"><i aria-hidden="true" style="--cost-color:${color}"></i>${label}</th>
      <td>${fmt(result[key])}</td><td>${share(result[key])}</td></tr>`).join("")}</tbody>
    <tfoot>${summaryRow("扣退款净销售额", result.net)}${summaryRow("扣广告前利润", result.before)}
      ${summaryRow(profitLabel, result.profit, loss ? "campaign-deficit" : result.profit == null ? "" : "campaign-allocation-final")}</tfoot></table>
    <p class="campaign-allocation-note">占比以退货前销售额为分母。</p>`;
  }

  function setup(view, draft, example, showExample) {
    const el = key => view.querySelector("#campaign-" + key);
    let state = showExample ? example : draft;
    let fileSeq = 0;
    const fieldNodes = [...view.querySelectorAll("[data-group][data-key]")];
    const optional = new Set(["impressions", "clicks", "spend", "directUnits", "directSales", "directOrders", "onlineSales",
      "onlineOrders", "otherSales", "inStoreSales", "storeSales", "refund", "commission", "totalBudget",
      "cpc", "bid", "ctr", "unitRate", "price", "productPrice", "organicSales", "customRate", ...Object.keys(adsScenario.costs)]);
    const originNodes = new Map();
    for (const control of fieldNodes) {
      const text = document.createElement("small");
      text.className = "campaign-origin";
      control.closest("label").firstElementChild.append(text);
      originNodes.set(control, text);
    }
    function status(message, error = false) {
      el("status").textContent = message;
      el("status").hidden = !message;
      el("status").classList.toggle("campaign-invalid", error);
    }
    const save = () => {
      if (globalThis.serverSignedOut) return;
      if (state.demo) example = state;
      else draft = state;
      browserPrefs.set(structuredClone({walmartAdScenario: draft, walmartAdExample: example,
        walmartAdExampleOpen: state.demo})).catch(() => status("当前标签页暂存失败。离开前请导出备份。", true));
    };
    const invalid = () => !!view.querySelector('[aria-invalid="true"]');
    const emptyExtras = () => Object.keys(adsScenario.costs).filter(key => key !== "cogs" && state.cost[key] == null);
    function renderAudit(result) {
      const missing = result.missingCosts;
      const extras = emptyExtras();
      const needCommission = result.commission == null && !result.commissionSource;
      el("review").hidden = !state.review;
      el("review-message").textContent = state.review === "legacy" ?
        "旧版数据可能保留了示例。默认零值已留空，请核对实际数据、情景参数和成本。" :
        "已复制示例。请核对实际数据、情景参数和成本，确认后才会显示利润。";
      el("audit").hidden = !missing.length && !needCommission;
      el("summary").textContent = missing.length ? `${missing.length} 项成本待确认` : "佣金待确认";
      el("audit-hint").textContent = missing.length ?
        "成本缺失时暂不计算利润和保本指标。可先查看流量与 ROAS。" : "请选择合同类目、填写佣金率或录入适用的结算净佣金。";
      el("zero-options").hidden = !extras.length;
      el("zero-list").textContent = "可一并按 0 计的空项 · " + extras.map(key => adsScenario.costs[key]).join("、");
      for (const control of fieldNodes) {
        const {group, key} = control.dataset;
        const source = state.origins[group + "." + key];
        const label = originNodes.get(control);
        const pending = group === "cost" && missing.includes(key);
        const preset = group === "plan" && ["daily", "utilization", "unitsPerOrder"].includes(key);
        label.textContent = pending ? "未填" : adsScenario.sources[source] || (preset ? "默认" : "");
        label.classList.toggle("campaign-origin-pending", pending || source === "example" || source === "legacy");
      }
    }
    function renderFields() {
      for (const control of fieldNodes) {
        const {group, key} = control.dataset;
        const value = state[group][key];
        control.value = typeof value === "number" ? Number(value.toFixed(8)) : value ?? "";
        control.removeAttribute("aria-invalid");
      }
    }
    function render() {
      const actual = state.mode === "actual";
      const badInput = invalid();
      const result = adsScenario.compute(state);
      // A temporarily invalid edit must not leave a previous profit on screen.
      if (badInput) {
        for (const key of ["profit", "margin", "unitProfit", "before", "breakEvenCpc", "breakEvenRoas", "breakEvenAcos"]) result[key] = null;
      }
      el("zero").disabled = el("calibrate").disabled = el("copy").disabled = el("confirm").disabled = badInput;
      renderAudit(result);
      const linked = actual && state.actual.salesSource === "unit";
      const baseline = state.baseline;
      const compare = baseline && baseline.window === result.window && baseline.days === result.days;
      const delta = (value, base, type) => {
        if (!compare || !Number.isFinite(value) || !Number.isFinite(base)) return null;
        const change = Math.abs(value - base) < .005 ? 0 : value - base;
        return (change > 0 ? "+" : "") + fmt(change, type);
      };
      for (const button of view.querySelectorAll("[data-mode]")) {
        button.setAttribute("aria-pressed", String(button.dataset.mode === state.mode));
      }
      el("context").textContent = `美国站 · Sponsored Products · ${result.days} 天周期 / ${result.window} 天点击归因${linked ? " · 按售价估算" : ""}`;
      el("demo").hidden = !state.demo;
      el("mine").hidden = state.demo;
      el("enter").hidden = state.demo;
      el("enter").textContent = actual ? "填写报表" : "填写参数";
      el("example").textContent = state.demo ? "返回我的测算" : "试用示例";
      el("reset").textContent = state.demo ? "还原示例" : "清空";
      el("copy").hidden = !state.demo;
      el("actual-fields").hidden = !actual;
      el("plan-fields").hidden = actual;
      el("report-source").hidden = !actual;
      el("price-override").hidden = actual;
      el("effective-price").textContent = fmt(result.unitPrice);
      el("price-label").textContent = actual ? (linked ? "估算采用单价" : "报表平均成交价") : "测算采用单价";
      el("price-note").textContent = actual ? (linked ? "按售价和归因件数估算收入、退款及佣金。" : "当前采用报表金额。切换销售额来源即可按售价估算。") :
        (state.plan.price == null ? "当前情景跟随共用产品售价。" : "当前情景采用单独填写的售价。");
      for (const key of ["directSales", "refund", "commission"]) el("actual-" + key).closest("label").hidden = linked;
      el("flow-mode").textContent = actual ? "实际流量" : "情景预估";
      el("flow").innerHTML = conversionFlow(result);
      el("input-title").textContent = actual ? "实际数据" : "测算参数";
      el("input-hint").textContent = actual ? "填同一广告商品、统计周期与归因窗口的报表数据。" :
        "修改预算、平均 CPC 或转化假设，查看预估变化。";
      el("calibrate").hidden = actual;
      el("baseline").disabled = badInput || !!state.review || (result.sales == null && result.spend == null);
      el("remove-baseline").hidden = !baseline;
      el("baseline-label").hidden = !baseline;
      el("baseline-label").textContent = baseline ? `基准 · ${baseline.mode === "actual" ? "实际核算" : "情景测算"} ·
        ${baseline.days} 天周期 / ${baseline.window} 天归因${compare ? "" : " · 切回相同口径可比较"}` : "";
      el("metrics").innerHTML = [
        metric(linked || !actual ? "估算贡献利润" : "广告商品贡献利润", fmt(result.profit), result.profit == null ? "" : result.profit < 0 ? "campaign-negative" : "campaign-key",
          delta(result.profit, baseline?.profit, "money")),
        metric("广告商品归因销售", fmt(result.sales), "", delta(result.sales, baseline?.directSales, "money")),
        metric("广告花费", fmt(result.spend), "", delta(result.spend, baseline?.spend, "money")),
        metric("广告商品 ROAS", fmt(result.directRoas, "roas"), "", delta(result.directRoas, baseline?.directRoas, "roas")),
      ].join("");
      const hints = result.checks.filter(message => !result.costChecks.includes(message));
      el("checks").hidden = !hints.length;
      el("checks").innerHTML = `<ul>${hints.map(message => `<li>${esc(message)}</li>`).join("")}</ul>`;

      el("profit").innerHTML = salesAllocation(result, actual && !linked) + `<div class="campaign-profit-kpis">
        ${metric("利润率", fmt(result.margin, "percent"))}
        ${metric("保本 CPC", fmt(result.breakEvenCpc, "cpc"))}
        ${metric("保本 ROAS", fmt(result.breakEvenRoas, "roas"))}
      </div>` + (result.commissionSource ? `<p class="campaign-muted">佣金口径 · ${esc(result.commissionSource)}</p>` : "");

      el("funnel").innerHTML = rowList([
        ...(!actual ? [["周期预算", fmt(result.budget)]] : []),
        ["曝光 / 点击", `${fmt(result.impressions, "number")} / ${fmt(result.clicks, "number")}`],
        ["平均 CPC / CTR", `${fmt(result.cpc, "cpc")} / ${fmt(result.ctr, "percent")}`],
        ["广告商品销量 / 每百次点击售出", `${fmt(result.units, "number")} / ${fmt(result.unitRate, "number")}`],
        [actual ? "线上归因总订单 / 订单转化率" : "预计广告商品订单 / 转化率", `${fmt(result.orders, "number")} / ${fmt(result.orderRate, "percent")}`],
        ["每单广告花费", fmt(result.cpa)],
        ["广告商品 ACOS / 保本 ACOS", `${fmt(result.directAcos, "percent")} / ${fmt(result.breakEvenAcos, "percent")}`],
        ...(!actual ? [["预计店铺总销售 / TACOS", `${fmt(result.storeSales)} / ${fmt(result.storeAcos, "percent")}`]] : [
          ["线上归因总销售 / ROAS", `${fmt(result.onlineSales)} / ${fmt(result.onlineRoas, "roas")}`],
          ["同品牌其他商品归因", fmt(result.otherSales)], ["线下归因", fmt(result.inStoreSales)],
          ["同期店铺销售 / TACOS", `${fmt(result.storeSales)} / ${fmt(result.storeAcos, "percent")}`],
        ]), ["广告商品归因销售占店铺销售", fmt(result.salesShare, "percent")],
      ]);

      const sensitivity = !actual && state.plan.cpc > 0 && result.spend > 0 && result.profit != null;
      el("sensitivity-panel").hidden = !sensitivity;
      if (sensitivity) {
        const scenarios = [["下降 20%", .8], ["当前假设", 1], ["上升 20%", 1.2]].map(([label, factor]) => {
          const cpc = state.plan.cpc * factor;
          return {label, cpc, value: adsScenario.compute(state, "plan", cpc).profit};
        });
        const magnitude = Math.max(1, ...scenarios.map(scenario => Math.abs(scenario.value)));
        el("sensitivity").innerHTML = scenarios.map(({label, cpc, value}) => `<div class="campaign-scenario-row">
          <div><span>${label}</span><small>${fmt(cpc, "cpc")}</small></div>
          <span class="campaign-bar" aria-hidden="true"><span class="${value < 0 ? "campaign-loss" : ""}" style="width:${Math.abs(value) * 100 / magnitude}%"></span></span>
          <strong>${fmt(value)}</strong></div>`).join("");
      }
    }

    for (const control of fieldNodes) {
      control.addEventListener("input", () => {
        fileSeq++;
        const {group, key} = control.dataset;
        const value = control.tagName === "SELECT" ? (key === "window" ? Number(control.value) : control.value) :
          control.value === "" && !control.validity.badInput ? (optional.has(key) ? null : Number(control.min)) : control.valueAsNumber;
        if (control.tagName === "INPUT" && !control.validity.valid) {
          control.setAttribute("aria-invalid", "true");
          status("请检查标记字段的数字范围。", true);
          render();
          return;
        }
        control.removeAttribute("aria-invalid");
        state[group][key] = value;
        adsScenario.assignOrigin(state, group, key, group === "cost" && value === 0 ? "zero" :
          group === "actual" && typeof value === "number" && !["window", "days"].includes(key) ? "report" : "input");
        if (!invalid()) status("");
        save();
        render();
      });
    }
    for (const toggle of view.querySelectorAll("[data-mode]")) {
      toggle.addEventListener("click", () => {
        state.mode = toggle.dataset.mode;
        renderFields();
        render();
        save();
        status("");
      });
    }
    function replace(next, message) {
      state = next;
      renderFields();
      render();
      save();
      status(message);
    }
    function changedMode(next) {
      next.mode = state.mode;
      return next;
    }
    el("example").addEventListener("click", () => {
      fileSeq++;
      replace(state.demo ? draft : example, "");
    });
    const canReplaceDraft = () => !(Object.keys(draft.origins).length || draft.baseline || draft.review) ||
      window.confirm("此操作会替换「我的测算」中的当前草稿。需要保留时请先导出备份。确定替换？");
    el("copy").addEventListener("click", () => {
      if (!canReplaceDraft()) return;
      fileSeq++;
      const next = structuredClone(state);
      next.demo = false;
      next.review = "example";
      next.baseline = null;
      replace(next, "");
    });
    el("confirm").addEventListener("click", () => {
      state.review = "";
      replace(state, "已核对带入数据。各字段保留原始来源。");
    });
    function focusField(field) {
      field.closest("details").open = true;
      field.focus({preventScroll: true});
      field.scrollIntoView({block: "center"});
    }
    el("enter").addEventListener("click", () => {
      focusField(el(state.mode === "actual" ? "actual-spend" : "plan-daily"));
    });
    el("jump").addEventListener("click", () => {
      const key = Object.keys(adsScenario.costs).find(name => state.cost[name] == null) || "category";
      focusField(el("cost-" + key));
    });
    el("zero").addEventListener("click", () => {
      const keys = emptyExtras();
      for (const key of keys) {
        state.cost[key] = 0;
        adsScenario.assignOrigin(state, "cost", key, "zero");
      }
      replace(state, `已确认 ${keys.length} 项空白费用为 0。${state.cost.cogs == null ? "采购成本请单独填写。" : ""}`);
      if (state.cost.cogs == null) el("cost-cogs").focus();
    });
    el("reset").addEventListener("click", () => {
      fileSeq++;
      if (state.demo) replace(changedMode(adsScenario.demo()), "已还原示例。");
      else replace(changedMode(adsScenario.fresh()), "已清空。");
    });
    el("calibrate").addEventListener("click", () => {
      const actual = adsScenario.compute(state, "actual");
      if (!(actual.cpc > 0)) {
        status("先在实际核算中填写广告花费和点击量。", true);
        return;
      }
      const previous = state.plan;
      state.plan = adsScenario.calibrate(state);
      for (const key of Object.keys(state.plan)) {
        if (previous[key] !== state.plan[key]) adsScenario.assignOrigin(state, "plan", key, "calibrated");
      }
      renderFields();
      render();
      save();
      status("已带入实际周期及可用的 CPC、转化率。请核对本次预算和售价。");
    });
    el("baseline").addEventListener("click", () => {
      const r = adsScenario.compute(state);
      state.baseline = {mode: state.mode, window: r.window, days: r.days,
        profit: r.profit, spend: r.spend, directSales: r.sales, directRoas: r.directRoas};
      render();
      save();
      status("已记录当前比较基准。");
    });
    el("remove-baseline").addEventListener("click", () => {
      state.baseline = null;
      render();
      save();
      status("已移除比较基准。");
    });
    el("import").addEventListener("click", () => el("file").click());
    el("file").addEventListener("change", async () => {
      const file = el("file").files[0];
      el("file").value = "";
      if (!file) return;
      const seq = ++fileSeq;
      try {
        const {data, legacy} = await adsScenarioFiles.importFile(file);
        if (seq !== fileSeq || globalThis.serverSignedOut) return;
        if (!data.demo && !canReplaceDraft()) return;
        for (const [field, origin] of Object.entries(data.origins)) {
          if (["report", "input", "calibrated"].includes(origin)) data.origins[field] = "backup";
        }
        replace(data, legacy ? "已带入旧版预算、转化和通用成本。请补填 Walmart 类目、履约仓储和平均 CPC。" : "已恢复广告情景备份。");
      } catch (error) {
        if (seq === fileSeq) status(error.message || "无法读取备份。", true);
      }
    });
    for (const button of view.querySelectorAll("[data-export]")) {
      button.addEventListener("click", () => {
        if (view.querySelector('[aria-invalid="true"]')) {
          status("请先修正标记字段，再导出。", true);
          return;
        }
        const csv = button.dataset.export === "csv";
        const suffix = state.demo ? "-example" : adsScenario.compute(state).profit == null ? "-draft" : "";
        extensionDownload("walmart-ads-scenario" + suffix + (csv ? ".csv" : ".json"),
          csv ? adsScenarioFiles.toCsv(state) : adsScenarioFiles.backup(state), csv ? "text/csv;charset=utf-8" : "application/json");
        closeDropdown(button.closest("details"));
      });
    }
    renderFields();
    render();
  }

  let view, loading;
  globalThis.adsScenarioView = {
    async mount(root) {
      if (!view) {
        view = document.createElement("div");
        view.className = "campaign-view";
        view.innerHTML = template;
        loading = browserPrefs.get(["walmartAdScenario", "walmartAdExample", "walmartAdExampleOpen"])
          .catch(() => ({})).then(saved => {
            const restore = raw => {
              try { return adsScenario.validate(raw); }
              catch { return null; }
            };
            const current = restore(saved.walmartAdScenario);
            // Older tabs had one storage slot shared by the sample and the user's draft.
            const example = current?.demo ? current : restore(saved.walmartAdExample);
            setup(view, current && !current.demo ? current : adsScenario.fresh(),
              example?.demo ? example : adsScenario.demo(), current?.demo || saved.walmartAdExampleOpen === true);
          });
      }
      root.replaceChildren(view);
      await loading;
    }
  };
})();
