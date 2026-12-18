// 极简 .xlsx 生成器：单个工作表 + 嵌入单元格位置的图片，不依赖任何第三方库。
// .xlsx 本质是一个 zip 包，里面是若干 XML 和图片文件。
//
// WmXlsx.build({
//   sheetName: '名称',
//   columns: [{ header: '排名', width: 8 }, …],
//   rows: [[cell, cell, …], …],      cell = null | { v: 值, t: 's'|'n', s: 样式号 }
//   rowHeight: 78,                    数据行高度（磅）
//   images: [{ row: 0, col: 2, data: Uint8Array(JPEG) }, …]   row 从 0 开始，指数据行
//   imageBox: 90,                     图片在单元格里显示的边长（像素）
// }) → Uint8Array
//
// 样式号：0 普通  1 表头  2 美元金额  3 自动换行  4 千分位整数
const WmXlsx = (() => {
  const enc = new TextEncoder();
  const EMU = 9525; // 1 像素 = 9525 EMU

  const esc = (s) => String(s)
    .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F￾￿]/g, '')
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

  const colName = (i) => {
    let s = '';
    for (let n = i + 1; n > 0; n = Math.floor((n - 1) / 26)) s = String.fromCharCode(65 + ((n - 1) % 26)) + s;
    return s;
  };

  // ── zip（仅存储、不压缩：图片本身已压缩，XML 很小）──
  const CRC = (() => {
    const t = new Uint32Array(256);
    for (let n = 0; n < 256; n++) {
      let c = n;
      for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
      t[n] = c >>> 0;
    }
    return t;
  })();
  const crc32 = (u8) => {
    let c = 0xffffffff;
    for (let i = 0; i < u8.length; i++) c = CRC[(c ^ u8[i]) & 0xff] ^ (c >>> 8);
    return (c ^ 0xffffffff) >>> 0;
  };

  function zip(files) {
    const now = new Date();
    const time = (now.getHours() << 11) | (now.getMinutes() << 5) | (now.getSeconds() >> 1);
    const date = ((now.getFullYear() - 1980) << 9) | ((now.getMonth() + 1) << 5) | now.getDate();
    const parts = [];
    const central = [];
    let offset = 0;
    for (const f of files) {
      const name = enc.encode(f.name);
      const crc = crc32(f.data);
      const local = new DataView(new ArrayBuffer(30));
      local.setUint32(0, 0x04034b50, true);
      local.setUint16(4, 20, true);
      local.setUint16(6, 0x0800, true);
      local.setUint16(8, 0, true);
      local.setUint16(10, time, true);
      local.setUint16(12, date, true);
      local.setUint32(14, crc, true);
      local.setUint32(18, f.data.length, true);
      local.setUint32(22, f.data.length, true);
      local.setUint16(26, name.length, true);
      local.setUint16(28, 0, true);
      parts.push(new Uint8Array(local.buffer), name, f.data);

      const cd = new DataView(new ArrayBuffer(46));
      cd.setUint32(0, 0x02014b50, true);
      cd.setUint16(4, 20, true);
      cd.setUint16(6, 20, true);
      cd.setUint16(8, 0x0800, true);
      cd.setUint16(10, 0, true);
      cd.setUint16(12, time, true);
      cd.setUint16(14, date, true);
      cd.setUint32(16, crc, true);
      cd.setUint32(20, f.data.length, true);
      cd.setUint32(24, f.data.length, true);
      cd.setUint16(28, name.length, true);
      cd.setUint32(42, offset, true);
      central.push(new Uint8Array(cd.buffer), name);
      offset += 30 + name.length + f.data.length;
    }
    const cdSize = central.reduce((n, p) => n + p.length, 0);
    const end = new DataView(new ArrayBuffer(22));
    end.setUint32(0, 0x06054b50, true);
    end.setUint16(8, files.length, true);
    end.setUint16(10, files.length, true);
    end.setUint32(12, cdSize, true);
    end.setUint32(16, offset, true);

    const all = parts.concat(central, [new Uint8Array(end.buffer)]);
    const out = new Uint8Array(all.reduce((n, p) => n + p.length, 0));
    let pos = 0;
    for (const p of all) { out.set(p, pos); pos += p.length; }
    return out;
  }

  // ── 各个 XML 部件 ──
  const HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n';
  const NS_MAIN = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main';
  const NS_REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships';
  const NS_PKG = 'http://schemas.openxmlformats.org/package/2006/relationships';

  const STYLES = HEAD +
    `<styleSheet xmlns="${NS_MAIN}">` +
    '<numFmts count="1"><numFmt numFmtId="164" formatCode="&quot;$&quot;#,##0.00"/></numFmts>' +
    '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>' +
    '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>' +
    '<fill><patternFill patternType="solid"><fgColor rgb="FFE4ECF7"/><bgColor indexed="64"/></patternFill></fill></fills>' +
    '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>' +
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>' +
    '<cellXfs count="5">' +
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="center"/></xf>' +
    '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment vertical="center"/></xf>' +
    '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyAlignment="1"><alignment vertical="center"/></xf>' +
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf>' +
    '<xf numFmtId="3" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyAlignment="1"><alignment vertical="center"/></xf>' +
    '</cellXfs>' +
    '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>' +
    '</styleSheet>';

  function cellXml(ref, c) {
    if (!c || c.v == null || c.v === '') return '';
    const s = c.s ? ` s="${c.s}"` : '';
    if (c.t === 'n' && typeof c.v === 'number' && isFinite(c.v)) return `<c r="${ref}"${s}><v>${c.v}</v></c>`;
    return `<c r="${ref}"${s} t="inlineStr"><is><t xml:space="preserve">${esc(c.v)}</t></is></c>`;
  }

  function sheetXml(spec, hasDrawing) {
    const nCols = spec.columns.length;
    const lastRef = colName(nCols - 1) + (spec.rows.length + 1);
    let x = HEAD + `<worksheet xmlns="${NS_MAIN}" xmlns:r="${NS_REL}">`;
    x += `<dimension ref="A1:${lastRef}"/>`;
    x += '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>';
    x += '<sheetFormatPr defaultRowHeight="15"/>';
    x += '<cols>' + spec.columns.map((c, i) =>
      `<col min="${i + 1}" max="${i + 1}" width="${c.width || 12}" customWidth="1"/>`).join('') + '</cols>';
    x += '<sheetData>';
    x += '<row r="1" ht="22" customHeight="1">' +
      spec.columns.map((c, i) => cellXml(colName(i) + '1', { v: c.header, t: 's', s: 1 })).join('') + '</row>';
    spec.rows.forEach((row, ri) => {
      const r = ri + 2;
      x += `<row r="${r}" ht="${spec.rowHeight || 15}" customHeight="1">` +
        row.map((c, ci) => cellXml(colName(ci) + r, c)).join('') + '</row>';
    });
    x += '</sheetData>';
    x += `<autoFilter ref="A1:${lastRef}"/>`;
    x += '<pageMargins left="0.7" right="0.7" top="0.75" bottom="0.75" header="0.3" footer="0.3"/>';
    if (hasDrawing) x += '<drawing r:id="rId1"/>';
    return x + '</worksheet>';
  }

  function drawingXml(images, box) {
    const pad = 5 * EMU;
    const size = box * EMU;
    let x = HEAD + '<xdr:wsDr xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"' +
      ` xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="${NS_REL}">`;
    images.forEach((im, i) => {
      const row = im.row + 1; // 第 0 行是表头
      x += '<xdr:twoCellAnchor editAs="oneCell">' +
        `<xdr:from><xdr:col>${im.col}</xdr:col><xdr:colOff>${pad}</xdr:colOff><xdr:row>${row}</xdr:row><xdr:rowOff>${pad}</xdr:rowOff></xdr:from>` +
        `<xdr:to><xdr:col>${im.col}</xdr:col><xdr:colOff>${pad + size}</xdr:colOff><xdr:row>${row}</xdr:row><xdr:rowOff>${pad + size}</xdr:rowOff></xdr:to>` +
        `<xdr:pic><xdr:nvPicPr><xdr:cNvPr id="${i + 2}" name="Picture ${i + 1}"/>` +
        '<xdr:cNvPicPr><a:picLocks noChangeAspect="1"/></xdr:cNvPicPr></xdr:nvPicPr>' +
        `<xdr:blipFill><a:blip r:embed="rId${i + 1}"/><a:stretch><a:fillRect/></a:stretch></xdr:blipFill>` +
        `<xdr:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="${size}" cy="${size}"/></a:xfrm>` +
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></xdr:spPr></xdr:pic>' +
        '<xdr:clientData/></xdr:twoCellAnchor>';
    });
    return x + '</xdr:wsDr>';
  }

  function build(spec) {
    const images = spec.images || [];
    const has = images.length > 0;
    const files = [];
    const add = (name, text) => files.push({ name, data: typeof text === 'string' ? enc.encode(text) : text });

    add('[Content_Types].xml', HEAD +
      '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">' +
      '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>' +
      '<Default Extension="xml" ContentType="application/xml"/>' +
      '<Default Extension="jpeg" ContentType="image/jpeg"/>' +
      '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>' +
      '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' +
      '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>' +
      (has ? '<Override PartName="/xl/drawings/drawing1.xml" ContentType="application/vnd.openxmlformats-officedocument.drawing+xml"/>' : '') +
      '</Types>');
    add('_rels/.rels', HEAD + `<Relationships xmlns="${NS_PKG}">` +
      `<Relationship Id="rId1" Type="${NS_REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>`);
    add('xl/workbook.xml', HEAD + `<workbook xmlns="${NS_MAIN}" xmlns:r="${NS_REL}">` +
      `<sheets><sheet name="${esc(spec.sheetName || 'Sheet1')}" sheetId="1" r:id="rId1"/></sheets></workbook>`);
    add('xl/_rels/workbook.xml.rels', HEAD + `<Relationships xmlns="${NS_PKG}">` +
      `<Relationship Id="rId1" Type="${NS_REL}/worksheet" Target="worksheets/sheet1.xml"/>` +
      `<Relationship Id="rId2" Type="${NS_REL}/styles" Target="styles.xml"/></Relationships>`);
    add('xl/styles.xml', STYLES);
    add('xl/worksheets/sheet1.xml', sheetXml(spec, has));
    if (has) {
      add('xl/worksheets/_rels/sheet1.xml.rels', HEAD + `<Relationships xmlns="${NS_PKG}">` +
        `<Relationship Id="rId1" Type="${NS_REL}/drawing" Target="../drawings/drawing1.xml"/></Relationships>`);
      add('xl/drawings/drawing1.xml', drawingXml(images, spec.imageBox || 90));
      add('xl/drawings/_rels/drawing1.xml.rels', HEAD + `<Relationships xmlns="${NS_PKG}">` +
        images.map((im, i) =>
          `<Relationship Id="rId${i + 1}" Type="${NS_REL}/image" Target="../media/image${i + 1}.jpeg"/>`).join('') +
        '</Relationships>');
      images.forEach((im, i) => add(`xl/media/image${i + 1}.jpeg`, im.data));
    }
    return zip(files);
  }

  return { build };
})();

if (typeof module !== 'undefined') module.exports = WmXlsx;
