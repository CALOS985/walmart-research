(() => {
  "use strict";

  const limit = 5000;
  const maxBytes = 5 * 1024 * 1024;
  const text = value => String(value ?? "").trim();
  const size = value => {
    if (typeof value === "number") return value;
    const cleaned = text(value);
    return /^\+?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(cleaned) ? Number(cleaned) : NaN;
  };
  const flag = value => {
    const normalized = text(value).toLowerCase();
    if (["", "n", "no", "false", "0", "否"].includes(normalized)) return false;
    if (["y", "yes", "true", "1", "是"].includes(normalized)) return true;
    return null;
  };
  const normalizeHeader = value => text(value).toLowerCase().replace(/\s+/g, " ");
  function read(bytes) {
    if (bytes.byteLength > maxBytes) throw new Error("文件超过 5 MB。");
    const signature = new Uint8Array(bytes, 0, Math.min(4, bytes.byteLength));
    if (signature.join(",") !== "80,75,3,4") throw new Error("请选择有效的 .xlsx 文件。");

    const book = XLSX.read(bytes, {sheetRows: limit + 4, cellFormula: false, cellHTML: false});
    const name = book.SheetNames.find(value => /^seller input\b/i.test(value)) || book.SheetNames[0];
    const sheet = book.Sheets[name];
    if (!sheet?.["!ref"]) throw new Error("工作簿没有可读取的数据。");
    const readCell = (c, r = 2) => sheet[XLSX.utils.encode_cell({r, c})];
    const headers = [1, 2, 3, 4, 5, 6].map(c => normalizeHeader(readCell(c)?.v));
    if (!["item identifier", "unit of measure", "height", "length", "width", "weight"]
      .every((header, index) => headers[index].replace(/\s*\*$/, "") === header)) {
      throw new Error("表头与 WFS 模板不匹配。请用模板的 Seller Input 工作表，保留第 3 行表头。");
    }
    const hasHazmat = /^(?:hazmat|危险品)(?:\s*[（(].*)?$/.test(normalizeHeader(readCell(12)?.v));
    const end = XLSX.utils.decode_range(sheet["!fullref"] || sheet["!ref"]).e.r;
    if (end > limit + 2) throw new Error(`模板第 4 行起最多处理 ${limit} 行，请拆分文件。`);
    const rows = [];
    for (let r = 3; r <= end; r++) {
      const cells = Array.from({length: hasHazmat ? 12 : 11}, (_, index) => readCell(index + 1, r));
      const [identifier, unit, h, l, w, lbs, category, price, apparel, polybag, label, hazmat] = cells.map(cell => cell?.v);
      if (!cells.some(cell => text(cell?.v))) continue;
      const row = r + 1;
      const id = (text(cells[0]?.w ?? identifier) || `第 ${row} 行`).slice(0, 300);
      const input = {
        unit: text(unit).toLowerCase().replace(/\s+/g, ""),
        height: size(h), length: size(l), width: size(w), weight: size(lbs),
        category: text(category).slice(0, 160), price: text(price) ? size(price) : null,
        apparel: flag(apparel), polybag: flag(polybag), label: flag(label), hazmat: flag(hazmat)
      };
      const invalidFlag = ["apparel", "polybag", "label", "hazmat"].some(key => input[key] === null);
      const result = invalidFlag ? {error: "服饰、套袋、贴标和危险品字段请填写 Yes 或 No。"} :
        wfsFees.calculate(input);
      rows.push({row, id, input, result});
    }
    if (!rows.length) throw new Error("模板没有商品数据。请从第 4 行开始填写。");
    return rows;
  }

  function download(rows) {
    const header = [
      "原表行号", "商品编号", "输入单位", "输入长", "输入宽", "输入高", "输入重量", "零售价 USD", "类目",
      "尺寸分级", "计费重量 lb", "基础配送费 USD", "附加费 USD", "配送费 USD", "预处理费 USD",
      "佣金 USD", "已估费用合计 USD/件", "常规仓储 USD/月", "旺季超过30天 USD/月",
      "库龄366–450天 USD/月", "库龄超过450天 USD/月", "说明"
    ];
    const data = rows.map(({row, id, input, result}) => {
      const numbers = [input.length, input.width, input.height, input.weight, input.price]
        .map(value => Number.isFinite(value) ? value : null);
      const source = [row, id, input.unit, ...numbers, input.category];
      if (result.error) return [...source, ...Array(12).fill(null), result.error];
      const notes = [...result.notes, ...result.surcharges.map(([label, amount]) => `${label} +$${amount.toFixed(2)}`)];
      return [...source, result.tier, result.shippingWeight, result.baseFee, result.surchargeTotal,
        result.fulfillmentFee, result.prepFee, result.referralFee, result.total,
        ...result.storage.map(entry => entry.fee), notes.join(" ")];
    });
    const sheet = XLSX.utils.aoa_to_sheet([header, ...data]);
    sheet["!cols"] = header.map((_, index) => ({wch: index === header.length - 1 ? 50 : index === 8 ? 27 : 19}));
    sheet["!autofilter"] = {ref: sheet["!ref"]};
    const book = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(book, sheet, "WFS 费用估算");
    XLSX.writeFile(book, "wfs-bulk-estimate.xlsx");
  }
  globalThis.wfsBulk = {read, download, maxBytes};
})();
