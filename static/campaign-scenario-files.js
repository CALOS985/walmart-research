(() => {
  "use strict";
  const modules = ["actual", "plan", "cost"];
  const actualColumns = [
    ["sales", "广告商品归因销售", "USD"], ["spend", "广告花费", "USD"],
    ["profit", "广告商品贡献利润", "USD"], ["directRoas", "广告商品 ROAS", "倍"],
    ["onlineRoas", "线上归因总 ROAS", "倍"], ["directAcos", "广告商品 ACOS", "%"],
    ["unitPrice", "当前计算单价", "USD/件"], ["refund", "退款", "USD"],
    ["net", "扣退款净销售", "USD"], ["productCost", "商品及履约成本", "USD"],
    ["purchaseCost", "采购成本", "USD"], ["inboundCost", "头程运费", "USD"], ["dutyCost", "关税", "USD"],
    ["fulfillmentCost", "配送与预处理", "USD"], ["storageCost", "仓储分摊", "USD"],
    ["commission", "净佣金", "USD"], ["returnCost", "预计退货处理费", "USD"],
    ["fixed", "周期内其他费用", "USD"], ["before", "扣广告前利润", "USD"],
    ["margin", "利润率", "%"], ["unitProfit", "单件贡献利润", "USD"],
    ["impressions", "曝光", "次"], ["clicks", "点击", "次"],
    ["cpc", "平均 CPC", "USD"], ["ctr", "点击率", "%"], ["units", "广告商品销量", "件"],
    ["unitRate", "每百次点击售出件数", "件"], ["orders", "订单", "单"], ["directOrders", "广告商品订单", "单"],
    ["orderRate", "订单转化率", "%"], ["cpa", "每单广告花费", "USD"],
    ["onlineSales", "线上归因总销售额", "USD"], ["otherSales", "同品牌其他商品归因", "USD"],
    ["inStoreSales", "线下归因销售额", "USD"], ["storeSales", "店铺销售", "USD"],
    ["storeAcos", "总广告销售成本率 TACOS", "%"], ["salesShare", "广告商品归因销售占比", "%"],
    ["breakEvenCpc", "保本 CPC", "USD"],
    ["breakEvenRoas", "保本 ROAS", "倍"], ["breakEvenAcos", "保本 ACOS", "%"]
  ];
  const quote = value => '"' + String(value ?? "").replaceAll('"', '""') + '"';
  const metadata = ["schema", "mode", "demo", "baseline", "review", "origins"];
  function backup(state) {
    const data = adsScenario.validate(state);
    const result = adsScenario.compute(data);
    const scope = data.demo ? "示例数据" : data.review ? "待核对数据" : "我的测算";
    const pending = result.missingCosts.map(key => adsScenario.costs[key]);
    const status = pending.length ? "待确认成本 · " + pending.join("、") :
      data.review ? "数据待核对" : result.profit == null ? "缺少有效核算数据" : "按已填成本测算";
    data.summary = {scope, status, commission: result.commissionSource, checks: result.checks};
    return data;
  }
  function toCsv(state) {
    const data = backup(state);
    const result = adsScenario.compute(data);
    const mode = data.summary.scope + " · " + (data.mode === "actual" ? "实际核算" : "情景测算");
    const rows = [["模式", "币种", "指标", "数值", "单位", "来源", "类型", "字段"],
      [mode, "USD", "利润口径", data.summary.status, "", "", "说明", "status"]];
    for (const message of result.checks) rows.push([mode, "USD", "核对提示", message, "", "", "说明", "check"]);
    for (const [key, label, unit] of actualColumns) {
      if (result[key] != null) rows.push([mode, "USD", label, result[key], unit,
        key === "commission" ? result.commissionSource : "", "指标", key]);
    }
    for (const key of metadata) {
      rows.push([mode, "USD", key, JSON.stringify(data[key]), "", "", "参数", "state." + key]);
    }
    for (const group of modules) for (const [key, value] of Object.entries(data[group])) {
      const field = group + "." + key;
      const source = value == null || value === "" ? "未填" : adsScenario.sources[data.origins[field]] || "默认";
      rows.push([mode, "USD", field, JSON.stringify(value), "", source, "参数", field]);
    }
    return "\ufeff" + rows.map(row => row.map(quote).join(",")).join("\r\n");
  }

  function migrate(legacy) {
    if (![1, 2].includes(legacy.version) || !legacy.plan || !legacy.cost) throw Error("这个文件不是可识别的广告测算备份。");
    if (legacy.currency !== "USD") throw Error("旧版备份请先按实际汇率整理为 USD，再录入沃尔玛测算。");
    const data = adsScenario.fresh();
    data.mode = "plan";
    data.schema = adsScenario.previousSchema;
    const p = legacy.plan, c = legacy.cost;
    for (const [dest, source] of [
      ["daily", "daily"], ["days", "days"], ["utilization", "utilization"], ["ctr", "ctr"], ["unitRate", "cvr"],
      ["unitsPerOrder", "perOrder"], ["organicSales", "organicSales"]
    ]) if (typeof p[source] === "number") data.plan[dest] = p[source];
    if (typeof p.price === "number") data.cost.productPrice = p.price;
    for (const [dest, source] of [
      ["cogs", "cogs"], ["inbound", "seaFreight"], ["duty", "tariff"],
      ["refundRate", "returnRate"], ["fixed", "other"]
    ]) if (typeof c[source] === "number") data.cost[dest] = c[source];
    return adsScenario.validate(data);
  }

  function parseCsv(source) {
    const text = source.replace(/^\uFEFF/, "");
    // The header has no embedded newlines. Count separators outside quoted cells.
    const firstLine = text.split(/\r?\n/, 1)[0].replace(/"(?:[^"]|"")*"/g, "");
    const delimiters = [",", ";", "\t"];
    const delimiter = delimiters.reduce((winner, candidate) =>
      firstLine.split(candidate).length > firstLine.split(winner).length ? candidate : winner);

    const rows = [];
    let row = [], cell = "", quoted = false, closed = false;
    function endCell() {
      row.push(cell);
      cell = "";
      closed = false;
    }
    function endRow() {
      endCell();
      if (row.some(value => value.trim())) rows.push(row);
      if (rows.length > 5000) throw Error("CSV 数据行过多。");
      row = [];
    }
    for (let index = 0; index < text.length; index++) {
      const char = text[index];
      if (quoted) {
        if (char !== '"') cell += char;
        else if (text[index + 1] === '"') {
          cell += '"';
          index++;
        } else {
          quoted = false;
          closed = true;
        }
      } else if (char === delimiter) endCell();
      else if (char === "\r" || char === "\n") {
        if (char === "\r" && text[index + 1] === "\n") index++;
        endRow();
      } else if (closed) {
        if (char !== " " && char !== "\t") throw Error("CSV 引号后的内容无效。");
      } else if (char === '"') {
        if (cell.trim()) throw Error("CSV 引号位置不正确。");
        cell = "";
        quoted = true;
      } else cell += char;
    }
    if (quoted) throw Error("CSV 引号未闭合。");
    if (row.length || cell || closed) endRow();
    if (rows.length < 2) throw Error("CSV 中没有参数。");

    const headers = rows.shift().map(value => value.trim().toLowerCase());
    if (new Set(headers).size !== headers.length) throw Error("CSV 存在重复列名。");
    const type = headers.findIndex(value => ["类型", "type"].includes(value));
    const field = headers.findIndex(value => ["字段", "field"].includes(value));
    const val = headers.findIndex(value => ["数值", "value"].includes(value));
    if (type < 0 || field < 0 || val < 0) throw Error("请选择含参数的完整 CSV 备份。");
    return rows.map(cells => {
      if (cells.length !== headers.length) throw Error("CSV 数据列与表头不一致。");
      return {type: cells[type].trim(), field: cells[field].trim(), value: cells[val].trim()};
    });
  }

  function fromCsv(source) {
    const params = new Map();
    for (const row of parseCsv(source)) {
      if (row.type !== "参数") continue;
      if (params.has(row.field)) throw Error("CSV 包含重复参数。");
      params.set(row.field, row.value);
    }
    const getJson = key => {
      if (!params.has(key)) throw Error("CSV 缺少完整参数，请选择导出的备份。");
      return JSON.parse(params.get(key));
    };
    if (params.has("state.schema")) {
      const data = adsScenario.fresh();
      for (const key of metadata) {
        if (data.schema === adsScenario.previousSchema && ["origins", "review"].includes(key)) continue;
        data[key] = getJson("state." + key);
      }
      for (const group of modules) for (const key of Object.keys(data[group])) {
        const path = group + "." + key;
        if (!params.has(path) && adsScenario.additiveFields.has(path)) delete data[group][key];
        else data[group][key] = getJson(path);
      }
      return {data: adsScenario.validate(data), legacy: false};
    }
    if (params.has("state.version")) {
      const legacy = {version: Number(params.get("state.version")), currency: params.get("state.currency"), plan: {}, cost: {}};
      for (const group of ["plan", "cost"]) for (const key of Object.keys(adsScenario.fresh()[group]).concat(
        group === "plan" ? ["cvr", "perOrder"] : ["seaFreight", "tariff", "returnRate", "other"]
      )) {
        const value = params.get(group + "." + key);
        if (value != null && value.trim() !== "") legacy[group][key] = Number(value);
      }
      return {data: migrate(legacy), legacy: true};
    }
    throw Error("请选择测算工具导出的完整 CSV 或 JSON 备份。");
  }

  async function importFile(file) {
    if (file.size > 2_000_000) throw Error("备份大小超过 2 MB。");
    const bytes = new Uint8Array(await file.arrayBuffer());
    let text;
    if (bytes[0] === 255 && bytes[1] === 254) text = new TextDecoder("utf-16le").decode(bytes);
    else if (bytes[0] === 254 && bytes[1] === 255) text = new TextDecoder("utf-16be").decode(bytes);
    else {
      try { text = new TextDecoder("utf-8", {fatal: true}).decode(bytes); }
      catch { text = new TextDecoder("gb18030").decode(bytes); }
    }
    if (/\.csv$/i.test(file.name)) return fromCsv(text);
    if (!/\.json$/i.test(file.name)) throw Error("请选择 CSV 或 JSON 文件。");
    const raw = JSON.parse(text);
    if ([adsScenario.schema, adsScenario.previousSchema].includes(raw.schema)) return {data: adsScenario.validate(raw), legacy: false};
    return {data: migrate(raw), legacy: true};
  }

  globalThis.adsScenarioFiles = {toCsv, backup, importFile};
})();
