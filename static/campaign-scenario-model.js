(() => {
  "use strict";

  const schema = "walmart-connect-scenario-v2";
  const previousSchema = "walmart-connect-scenario-v1";
  const costs = {cogs: "采购成本", inbound: "头程运费", duty: "关税", fulfillment: "配送与预处理",
    storage: "仓储分摊", refundRate: "预计全额退款率", returnFee: "每件退货处理费", fixed: "周期内其他费用"};
  const sources = {example: "示例", backup: "备份导入", legacy: "旧版数据", input: "手工填写",
    report: "报表手填", zero: "已确认 0", calibrated: "实际数据校准"};
  const days = [3, 14, 30];
  const groups = {
    actual: {window: 14, days: 30, impressions: null, clicks: null, spend: null, directUnits: null,
      directSales: null, salesSource: "report", directOrders: null, onlineSales: null, onlineOrders: null, otherSales: null, inStoreSales: null,
      storeSales: null, refund: null, commission: null},
    plan: {window: 14, days: 30, daily: 50, totalBudget: null, utilization: 80, targeting: "auto",
      strategy: "fixed", bid: null, cpc: null, ctr: null, unitRate: null, unitsPerOrder: 1, price: null, organicSales: null},
    cost: {productPrice: null, category: "", customRate: null, cogs: null, inbound: null, duty: null, fulfillment: null,
      storage: null, refundRate: null, returnFee: null, fixed: null}
  };
  const fresh = () => ({schema, mode: "actual", demo: false, review: "", origins: {}, baseline: null, ...structuredClone(groups)});
  function assignOrigin(data, group, key, origin) {
    const path = group + "." + key;
    if (data[group][key] == null || data[group][key] === "") delete data.origins[path];
    else data.origins[path] = origin;
  }
  const demo = () => {
    const data = fresh();
    data.demo = true;
    Object.assign(data.actual, {impressions: 180000, clicks: 2400, spend: 1440, directUnits: 216,
      directSales: 6477.84, directOrders: 180, onlineSales: 7197.84, onlineOrders: 200, otherSales: 720, inStoreSales: 280, storeSales: 12000});
    Object.assign(data.plan, {daily: 60, utilization: 80, bid: .8, cpc: .6, ctr: 1.333333333, unitRate: 9,
      unitsPerOrder: 1.2, organicSales: 4800});
    Object.assign(data.cost, {productPrice: 29.99, category: "Home & Garden", cogs: 8, inbound: 1.2, duty: .6,
      fulfillment: 4.95, storage: .35, refundRate: 5, returnFee: 2, fixed: 60});
    for (const group of Object.keys(groups)) for (const key of Object.keys(data[group])) {
      assignOrigin(data, group, key, "example");
    }
    return data;
  };

  const enums = {window: days, targeting: ["auto", "manual"], strategy: ["fixed", "dynamic"], salesSource: ["report", "unit"]};
  const percentKeys = new Set(["utilization", "ctr", "refundRate", "customRate"]);
  const integerKeys = new Set(["days", "impressions", "clicks", "directUnits", "directOrders", "onlineOrders"]);
  const additiveFields = new Set(["actual.salesSource", "actual.directOrders", "cost.productPrice"]);
  function validate(input) {
    if (!input || ![schema, previousSchema].includes(input.schema) || !["actual", "plan"].includes(input.mode)) {
      throw Error("请选择新版广告情景测算备份。");
    }
    const data = fresh();
    data.mode = input.mode;
    data.demo = input.demo === true;
    const previous = input.schema === previousSchema;
    if (!data.demo) {
      if (previous) data.review = "legacy";
      else if (["example", "legacy"].includes(input.review)) data.review = input.review;
    }
    for (const [group, defaults] of Object.entries(groups)) {
      const values = input[group];
      if (!values || typeof values !== "object") throw Error("备份缺少参数。");
      for (const key of Object.keys(defaults)) {
        const value = !Object.hasOwn(values, key) && additiveFields.has(group + "." + key) ? defaults[key] : values[key];
        const optional = defaults[key] === null;
        if (Object.hasOwn(enums, key)) {
          if (!enums[key].includes(value)) throw Error("归因窗口或投放方式无效。");
        } else if (key === "category") {
          if (value !== "" && !wfsFees.categories.has(value)) throw Error("商品类目无效。");
        } else if (!(optional && value === null)) {
          if (!Number.isFinite(value) || value < 0 || value > 1e12 ||
              (percentKeys.has(key) && value > 100) || (integerKeys.has(key) && !Number.isSafeInteger(value)) ||
              ((key === "days" || key === "unitsPerOrder") && value < 1) ||
              (key === "days" && value > 3650)) throw Error("存在超出范围的参数，请检查输入。");
        }
        // v1 persisted defaults as zero, with no way to distinguish an untouched field.
        const oldZero = previous && group === "cost" && Object.hasOwn(costs, key) && value === 0;
        data[group][key] = oldZero ? null : value;
        const origin = input.origins?.[group + "." + key];
        if (previous) assignOrigin(data, group, key, data.demo ? "example" : "legacy");
        else if (typeof origin === "string" && Object.hasOwn(sources, origin) && (origin !== "zero" || value === 0)) {
          assignOrigin(data, group, key, origin);
        }
      }
    }
    // Earlier backups saved the only entered price in the plan.
    if (!Object.hasOwn(input.cost, "productPrice") && data.plan.price > 0) {
      data.cost.productPrice = data.plan.price;
      data.plan.price = null;
      assignOrigin(data, "cost", "productPrice", data.origins["plan.price"] || "backup");
      delete data.origins["plan.price"];
    }
    const baseline = input.baseline;
    if (baseline != null) {
      if (!["actual", "plan"].includes(baseline.mode) || !days.includes(baseline.window) ||
          !Number.isSafeInteger(baseline.days) || baseline.days < 1 || baseline.days > 3650 ||
          !["profit", "spend", "directSales", "directRoas"].every(key =>
            baseline[key] === null || Number.isFinite(baseline[key]))) throw Error("比较基准无效。");
      data.baseline = Object.fromEntries(["mode", "window", "days", "profit", "spend", "directSales", "directRoas"]
        .map(key => [key, baseline[key]]));
      if (previous || data.review) data.baseline.profit = null;
    }
    return data;
  }

  const finite = value => Number.isFinite(value) ? value : null;
  const ratio = (a, b) => a != null && b != null && b > 0 ? finite(a / b) : null;
  const times = (a, b) => a != null && b != null ? finite(a * b) : null;
  const percent = value => times(value, 100);

  function economics(d, data, actual) {
    const c = data.cost;
    const issues = [], costChecks = [];
    const missingCosts = Object.keys(costs).filter(key => c[key] == null);
    if (missingCosts.length) costChecks.push("待确认成本 · " + missingCosts.map(key => costs[key]).join("、"));
    if (data.review) costChecks.push("请先核对带入的数据，确认后再查看利润和保本指标。");
    const refundRatio = times(c.refundRate, .01);
    const estimatedRefund = times(d.sales, refundRatio);
    const refund = actual?.refund ?? estimatedRefund;
    const net = d.sales == null || refund == null || refund > d.sales ? null : d.sales - refund;
    if (refund != null && d.sales != null && refund > d.sales) issues.push("退款额超过广告商品归因销售额，请核对数据口径。");

    const parts = [c.cogs, c.inbound, c.duty, c.fulfillment, c.storage];
    const unitCost = parts.every(Number.isFinite) ? parts.reduce((sum, n) => sum + n, 0) : null;
    const productCost = times(d.units, unitCost);
    const purchaseCost = times(d.units, c.cogs);
    const inboundCost = times(d.units, c.inbound);
    const dutyCost = times(d.units, c.duty);
    const fulfillmentCost = times(d.units, c.fulfillment);
    const storageCost = times(d.units, c.storage);
    const returnCost = times(d.units, times(refundRatio, c.returnFee));
    if (d.sales != null && d.units == null) issues.push("请填写广告商品归因件数，以核算商品成本。");
    if (d.sales > 0 && d.units === 0) issues.push("归因销售额大于 0，但归因件数为 0，请核对报表。");
    const rule = wfsFees.categories.get(c.category);
    const unitCommission = d.unitPrice === null ? null : rule?.fee(d.unitPrice);
    let estimate = null;
    if (net === 0) estimate = 0;
    else if (net != null && c.customRate != null) estimate = times(net, c.customRate / 100);
    else if (net != null && unitCommission != null && d.sales > 0) estimate = times(d.units, unitCommission * (net / d.sales));
    const commission = actual?.commission ?? estimate;
    const commissionSource = actual?.commission != null ? "结算净佣金" :
      c.customRate != null ? "自填费率" : rule ? rule.label : "";
    if (!commissionSource && commission == null) costChecks.push("请选择合同类目、填写佣金率或录入适用的结算净佣金。");

    const ready = !data.review && !missingCosts.length && [net, productCost, returnCost, commission].every(Number.isFinite) &&
      !(d.sales > 0 && d.units === 0);
    const before = ready ? finite(net - productCost - returnCost - commission - c.fixed) : null;
    const profit = before == null || d.spend == null ? null : finite(before - d.spend);
    return {
      refund, net, unitCost, productCost, returnCost, commission, commissionSource, fixed: c.fixed, before, profit,
      purchaseCost, inboundCost, dutyCost, fulfillmentCost, storageCost,
      margin: percent(ratio(profit, net)), unitProfit: ratio(profit, d.units),
      breakEvenCpc: before > 0 ? ratio(before, d.clicks) : null,
      breakEvenRoas: ratio(d.sales, before),
      breakEvenAcos: before > 0 ? percent(ratio(before, d.sales)) : null, issues, missingCosts, costChecks
    };
  }

  function compute(data, mode = data.mode, cpcOverride = null) {
    let d, checks = [];
    const p = data.plan, a = data.actual;
    const productPrice = data.cost.productPrice > 0 ? data.cost.productPrice : null;
    const linkedActual = mode === "actual" && a.salesSource === "unit";
    if (mode === "actual") {
      const sales = linkedActual ? (a.directUnits === 0 ? 0 : times(a.directUnits, productPrice)) : a.directSales;
      d = {window: a.window, days: a.days, impressions: a.impressions, clicks: a.clicks, spend: a.spend,
        sales, unitPrice: linkedActual ? productPrice : ratio(sales, a.directUnits), units: a.directUnits,
        directOrders: a.directOrders, orders: a.onlineOrders, onlineSales: a.onlineSales,
        otherSales: a.otherSales, inStoreSales: a.inStoreSales, storeSales: a.storeSales};
      if (a.clicks != null && a.impressions != null && a.clicks > a.impressions) checks.push("点击多于曝光，请核对统计范围。");
      if (!linkedActual && a.directSales != null && a.onlineSales != null && a.directSales > a.onlineSales) checks.push("广告商品销售额高于线上归因总销售额，请核对日期、窗口和报表范围。");
      if (linkedActual && a.directUnits > 0 && productPrice === null) checks.push("填写产品售价后可估算归因销售额。");
      if (a.directUnits != null && a.directOrders > a.directUnits) checks.push("广告商品订单多于售出件数，请核对统计范围。");
    } else {
      const budget = Math.min(p.daily * p.days, p.totalBudget ?? Infinity);
      const spend = budget * p.utilization / 100;
      const cpc = cpcOverride ?? p.cpc;
      const clicks = spend === 0 ? 0 : ratio(spend, cpc);
      const units = clicks === 0 ? 0 : times(clicks, times(p.unitRate, .01));
      const price = p.price ?? productPrice;
      const unitPrice = price > 0 ? price : null;
      const sales = units === 0 ? 0 : times(units, unitPrice);
      const impressions = clicks === 0 ? 0 : ratio(clicks, times(p.ctr, .01));
      const orders = ratio(units, p.unitsPerOrder);
      d = {window: p.window, days: p.days, budget, impressions, clicks, units, sales, spend, unitPrice,
        directOrders: orders, orders, storeSales: sales == null || p.organicSales == null ? null : sales + p.organicSales,
        onlineSales: null, otherSales: null, inStoreSales: null};
      if (spend > 0 && clicks == null) checks.push("填写大于 0 的预计平均 CPC，才能测算点击和销量。");
      if (clicks > 0 && units == null) checks.push("填写每 100 次点击的预计售出件数。");
      if (units > 0 && unitPrice === null) checks.push("填写大于 0 的产品售价或情景售价。");
      if (clicks > 0 && !p.ctr) checks.push("填写大于 0 的预计 CTR 后可估算曝光。");
      if (p.daily > 0 && p.daily < 10) checks.push("第三方 Marketplace 卖家的 Partner API 日预算参考最低 $10。");
      if (p.totalBudget != null && (p.totalBudget < 50 || p.totalBudget < p.daily)) checks.push("Partner API 总预算参考至少 $50，且不得低于日预算。");
      const bidFloor = p.targeting === "manual" ? .3 : .2;
      if (p.bid != null && p.bid < bidFloor) checks.push(`当前定向的基础出价参考最低 $${bidFloor.toFixed(2)}，请核对 Ad Center。`);
      if (p.targeting === "manual" && p.bid > 100) checks.push("手动关键词基础出价参考上限为 $100。");
    }
    const econ = economics(d, data, mode === "actual" && !linkedActual ? a : null);
    return {...d, ...econ, checks: [...checks, ...econ.issues, ...econ.costChecks],
      cpc: ratio(d.spend, d.clicks), ctr: percent(ratio(d.clicks, d.impressions)),
      unitRate: percent(ratio(d.units, d.clicks)), orderRate: percent(ratio(d.orders, d.clicks)),
      cpa: ratio(d.spend, d.orders), directCpa: ratio(d.spend, d.directOrders),
      directRoas: ratio(d.sales, d.spend), directAcos: percent(ratio(d.spend, d.sales)),
      onlineRoas: ratio(d.onlineSales, d.spend), storeAcos: percent(ratio(d.spend, d.storeSales)),
      salesShare: linkedActual ? null : percent(ratio(d.sales, d.storeSales))};
  }

  function calibrate(data) {
    const a = data.actual;
    const r = compute(data, "actual");
    const p = {...data.plan, window: a.window, days: a.days};
    if (r.cpc > 0) p.cpc = r.cpc;
    if (r.ctr != null && r.ctr <= 100) p.ctr = r.ctr;
    if (r.unitRate != null) p.unitRate = r.unitRate;
    if (p.price == null && !(data.cost.productPrice > 0) && r.unitPrice > 0) p.price = r.unitPrice;
    const budget = Math.min(p.daily * p.days, p.totalBudget ?? Infinity);
    if (budget > 0 && a.spend != null) p.utilization = Math.min(100, a.spend / budget * 100);
    return p;
  }
  globalThis.adsScenario = {schema, previousSchema, fresh, demo, validate, compute, calibrate, additiveFields,
    costs, sources, assignOrigin};
})();
