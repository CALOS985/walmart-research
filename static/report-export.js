"use strict";
// Offline export. Only the fields in the saved report are used. No live account,
// API settings, model credentials, source URLs or conversation state are read.
globalThis.reportExport = (() => {
  const W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main";
  const S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main";
  const R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";
  const prefix = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>';
  const clean = value => String(value ?? "").replace(/\r\n?/g,"\n")
    .replace(/[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]/gu,"")
    .replace(/\b(?:sk-[\w-]{12,}|bearer[ \t]+\S+|(?:api[_-]?key|access[_-]?token)[ \t]*[:=][ \t]*\S+)/gi,"〔已隐藏〕");
  const escape = value => String(value).replace(/[&<>"]/g, c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
  const date = value => {
    if(!value || !Number.isFinite(Date.parse(value)))return "—";
    return new Date(value).toLocaleString("sv-SE",{timeZone:"Asia/Shanghai",hourCycle:"h23"});
  };
  const plain = str => str.replace(/\*\*([^*\n]+)\*\*|`([^`\n]+)`/g,"$1$2");
  const length = str => Array.from(String(str)).reduce((n,c)=>n+(c.codePointAt(0)>255?2:1),0);

  function splitRow(line){
    // Keep escaped pipes inside a cell. Ignore optional Markdown edge delimiters.
    let s=line.trim().replace(/^\|/,"");
    if(s.endsWith("|")&&!s.endsWith("\\|"))s=s.slice(0,-1);
    return s.split(/(?<!\\)\|/).map(v=>plain(v.trim().replace(/\\\|/g,"|")));
  }
  function parse(answer){
    const lines=answer.split("\n"),blocks=[];
    let code=false;
    for(let i=0;i<lines.length;i++){
      const line=lines[i], text=line.trim();
      if(/^```/.test(text)){code=!code;continue;}
      if(code){blocks.push({kind:"code",text:line});continue;}
      if(!text||/^(?:-{3,}|\*{3,}|_{3,})$/.test(text))continue;
      if(text.includes("|")&&lines[i+1]?.includes("|")){
        const head=splitRow(text),rule=splitRow(lines[i+1]);
        if(head.length>1&&head.length<=64&&head.length===rule.length&&rule.every(cell=>/^:?-{2,}:?$/.test(cell))){
          const rows=[head];
          i++;
          while(lines[i+1]?.includes("|")){
            const cells=splitRow(lines[i+1]);
            if(cells.length!==head.length)break;
            rows.push(cells);i++;
          }
          blocks.push({kind:"table",rows});continue;
        }
      }
      const h=/^#{1,6}\s+(.+)$/.exec(text);
      if(h)blocks.push({kind:"heading",text:plain(h[1])});
      else if(/^[*+-]\s/.test(text))blocks.push({kind:"bullet",text:"•  "+plain(text.slice(2))});
      else if(text.startsWith("> "))blocks.push({kind:"quote",text:plain(text.slice(2))});
      else blocks.push({kind:"paragraph",text:plain(text)});
    }
    return blocks;
  }
  function normalize(report){
    const title=clean(report?.title).trim()||"AI 调研报告";
    const question=clean(report?.question),answer=clean(report?.answer);
    if(!answer.trim())throw Error("此报告没有可导出的分析内容。");
    const created=date(report.created_at),updated=date(report.updated_at||report.created_at);
    const answered=report.answered_at?date(report.answered_at):"";
    const sources=(report.sources||[]).map((s,index)=>{
      const charts=[];
      for(const chart of s.charts||[]){
        if(!Array.isArray(chart?.labels)||!Array.isArray(chart.values))continue;
        chart.labels.forEach((label,i)=>charts.push([clean(chart.title),clean(label),
          Number.isFinite(chart.values[i])?chart.values[i]:"—",clean(chart.unit)]));
      }
      return {label:"["+(index+1)+"] "+clean(s.label||"调研资料"),text:clean(s.text),charts};
    });
    const body=parse(answer),blocks=[
      {kind:"brand",text:"沃尔玛调研    /    AI 调研报告"},
      {kind:"title",text:title},
      {kind:"meta",text:`${answered?"回答于 "+answered+"    ·    ":""}保存于 ${created}    ·    北京时间    ·    ${sources.length} 份来源`},
      ...(question?[{kind:"section",text:"调研问题"},{kind:"quote",text:question}]:[]),
      {kind:"section",text:"分析与建议"},...body,
      {kind:"section",text:"数据来源"},
      {kind:"meta",text:sources.length?"以下为报告保存时引用的摘要。请结合样本范围和采集时间核对 AI 结论。":"本次分析未附调研来源，请核实 AI 回答中的数据。"}
    ];
    for(const source of sources){
      blocks.push({kind:"heading",text:source.label});
      for(const line of source.text.split("\n"))if(line)blocks.push({kind:"source",text:line});
      if(source.charts.length)blocks.push({kind:"table",rows:[["指标","样本或时间","数值","单位"],...source.charts]});
    }
    // Keep wide comparison tables readable on a portrait page, repeating the key column.
    const pages=[];
    for(const block of blocks){
      if(block.kind!=="table"||block.rows[0].length<=6){pages.push(block);continue;}
      for(let i=1;i<block.rows[0].length;i+=5){
        pages.push({kind:"table",rows:block.rows.map(row=>[row[0],...row.slice(i,i+5)])});
      }
    }
    return {title,created,updated,answered,question,body,sources,pages};
  }

  // The user selects “Save as PDF” in the browser. The document remains searchable.
  // Print only our dedicated article, even when the caller is inside an open dialog.
  let clearPrint;
  function printReport(model,file){
    clearPrint?.();
    const paper=document.createElement("article");
    paper.id="report-paper";
    const tags={title:"h1",section:"h2",heading:"h3",code:"pre"};
    for(const block of model.pages){
      if(block.kind==="table"){
        const table=document.createElement("table");
        const head=table.createTHead(),body=table.createTBody();
        block.rows.forEach((cells,index)=>{
          const row=(index?body:head).insertRow();
          for(const value of cells){
            const cell=document.createElement(index?"td":"th");
            cell.textContent=value;
            row.append(cell);
          }
        });
        paper.append(table);
      }else{
        const p=document.createElement(tags[block.kind]||"p");
        p.className="rp-"+block.kind;
        p.textContent=block.text;
        paper.append(p);
      }
    }
    document.body.append(paper);
    if(!getComputedStyle(paper).getPropertyValue("--report-ready")){
      paper.remove();
      throw Error("打印样式尚未加载，请刷新页面后再试。");
    }
    const previous=document.title;
    document.title=file;
    document.body.classList.add("report-printing");
    const close=()=>{
      paper.remove();
      if(document.title===file)document.title=previous;
      document.body.classList.remove("report-printing");
      window.removeEventListener("afterprint",close);
      window.removeEventListener("pagehide",close);
      clearPrint=null;
    };
    clearPrint=close;
    window.addEventListener("afterprint",close);
    window.addEventListener("pagehide",close);
    try{window.print();}catch(e){close();throw e;}
  }

  function rels(parts){
    return '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'+
      parts.map(([type,path],i)=>`<Relationship Id="rId${i+1}" Type="${R}/${type}" Target="${path}"/>`).join("")+
      '</Relationships>';
  }
  function archive(main,types,files){
    files["_rels/.rels"]=rels([["officeDocument",main]]);
    files["[Content_Types].xml"]='<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'+
      '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'+
      '<Default Extension="xml" ContentType="application/xml"/>'+
      Object.entries(types).map(([file,t])=>`<Override PartName="/${file}" ContentType="application/vnd.openxmlformats-officedocument.${t}+xml"/>`).join("")+
      '</Types>';
    const entries={};
    for(const [name,xml] of Object.entries(files))entries[name]=fflate.strToU8(prefix+xml);
    return fflate.zipSync(entries,{level:6});
  }

  function word({pages}){
    // Values use half points for font sizes and twips for layout dimensions.
    const specs={
      brand:[19,"007970",true],title:[38,"122F40",true],
      meta:[18,"496578"],section:[28,"006E66",true],heading:[24,"123C4A",true],
      quote:[22,"155D5A"],code:[19,"254B60"],paragraph:[22,"183B4A"],
      bullet:[22,"183B4A"],source:[19,"365565"],cell:[19,"183B4A"],head:[19,"FFFFFF",true]
    };
    function paragraph(text,kind){
      const [size,color,bold]=specs[kind];
      const cell=kind==="cell"||kind==="head";
      const callout=kind==="quote"||kind==="code";
      const heading=kind==="section"||kind==="heading";
      const properties=[
        bold?'<w:keepNext/>':"",
        kind==="section"?'<w:pBdr><w:bottom w:val="single" w:sz="6" w:space="5" w:color="BFDAD8"/></w:pBdr>':"",
        callout?'<w:shd w:val="clear" w:fill="EDF7F6"/>':"",
        '<w:wordWrap w:val="0"/>',
        `<w:spacing w:before="${heading?260:cell?56:40}" w:after="${kind==="section"?200:cell?56:94}" w:line="320" w:lineRule="auto"/>`,
        callout?'<w:ind w:left="100" w:right="100"/>':kind==="bullet"?'<w:ind w:left="280" w:hanging="220"/>':"",
        heading?`<w:outlineLvl w:val="${kind==="section"?0:1}"/>`:""
      ].join("");
      const font=kind==="code"?"Consolas":"Calibri";
      const payload=String(text).split("\n").map(line=>`<w:t xml:space="preserve">${escape(line)}</w:t>`).join("<w:br/>");
      return `<w:p><w:pPr>${properties}</w:pPr><w:r><w:rPr><w:rFonts w:ascii="${font}" w:hAnsi="${font}" w:eastAsia="Microsoft YaHei"/>${bold?"<w:b/>":""}<w:color w:val="${color}"/><w:sz w:val="${size}"/><w:lang w:val="en-US" w:eastAsia="zh-CN"/></w:rPr>${payload}</w:r></w:p>`;
    }
    function table(rows){
      const width=Math.floor(9600/rows[0].length);
      const grid=rows[0].map(()=>`<w:gridCol w:w="${width}"/>`).join("");
      const edges=["top","left","bottom","right","insideV","insideH"].map(e=>
        `<w:${e} w:val="single" w:sz="4" w:color="D8E6E5"/>`).join("");
      const content=rows.map((row,i)=>{
        const fill=i?(i%2?"FFFFFF":"F1F7F7"):"166761";
        const cells=row.map(v=>`<w:tc><w:tcPr><w:tcW w:w="${width}" w:type="dxa"/><w:shd w:val="clear" w:fill="${fill}"/></w:tcPr>${paragraph(v,i?"cell":"head")}</w:tc>`).join("");
        return "<w:tr>"+(i?"":"<w:trPr><w:tblHeader/></w:trPr>")+cells+"</w:tr>";
      }).join("");
      return `<w:tbl><w:tblPr><w:tblW w:w="9600" w:type="dxa"/><w:tblBorders>${edges}</w:tblBorders><w:tblLayout w:type="fixed"/></w:tblPr><w:tblGrid>${grid}</w:tblGrid>${content}</w:tbl><w:p><w:pPr><w:spacing w:line="60" w:lineRule="exact"/></w:pPr></w:p>`;
    }
    const body=pages.map(p=>p.kind==="table"?table(p.rows):paragraph(p.text,p.kind)).join("");
    const section='<w:sectPr><w:footerReference w:type="default" r:id="rId1"/>'+
      '<w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1040" w:right="1153" w:bottom="1200" w:left="1153" w:header="500" w:footer="600" w:gutter="0"/></w:sectPr>';
    return archive("word/document.xml",{
      "word/document.xml":"wordprocessingml.document.main","word/footer1.xml":"wordprocessingml.footer"
    },{
      "word/document.xml":`<w:document xmlns:w="${W}" xmlns:r="${R}"><w:body>${body}${section}</w:body></w:document>`,
      "word/_rels/document.xml.rels":rels([["footer","footer1.xml"]]),
      "word/footer1.xml":`<w:ftr xmlns:w="${W}"><w:p><w:pPr><w:jc w:val="right"/></w:pPr><w:r><w:rPr><w:color w:val="536D7C"/><w:sz w:val="17"/></w:rPr><w:t xml:space="preserve">沃尔玛调研   /   </w:t></w:r><w:fldSimple w:instr="PAGE"/></w:p></w:ftr>`
    });
  }

  // Write inline strings explicitly. Excel must never infer a formula from a
  // title, ID, price string, Markdown cell, source label or model response.
  function excelStyles(){
    const font=(color,bold)=>`<font>${bold?"<b/>":""}<sz val="11"/><color rgb="FF${color}"/><name val="Microsoft YaHei"/></font>`;
    const fill=color=>`<fill><patternFill patternType="solid"><fgColor rgb="FF${color}"/><bgColor indexed="64"/></patternFill></fill>`;
    const style=(fontId,fillId)=>`<xf numFmtId="0" fontId="${fontId}" fillId="${fillId}" borderId="0" xfId="0" applyAlignment="1" applyFont="1" applyFill="1"><alignment vertical="center" wrapText="1"/></xf>`;
    return `<styleSheet xmlns="${S}"><fonts count="3">${font("183B4A",false)}${font("FFFFFF",true)}${font("006D68",true)}</fonts><fills count="4"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>${fill("176761")}${fill("EEF6F5")}</fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="4">${style(0,0)}${style(1,2)}${style(0,3)}${style(2,3)}</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>`;
  }
  function column(n){
    let label="";
    for(;n;n=Math.floor((n-1)/26))label=String.fromCharCode(65+(n-1)%26)+label;
    return label;
  }
  function worksheet({widths,rows}){
    const cols=widths.map((w,i)=>`<col min="${i+1}" max="${i+1}" width="${w}" customWidth="1"/>`).join("");
    const output=[];
    for(const row of rows){
      // Split unusually long paragraphs across consecutive rows. No truncation
      // at the Excel cell limit, no partial surrogate pairs, no hidden suffix.
      const pieces=row.map((value,i)=>{
        if(typeof value==="number")return [value];
        const chunks=[],limit=Math.floor((widths[i]-4)*8);
        let chunk="",width=0;
        for(const c of String(value)){
          if(width>=limit){chunks.push(chunk);chunk="";width=0;}
          chunk+=c;
          width+=c.codePointAt(0)>255?2:1;
        }
        chunks.push(chunk);
        return chunks;
      });
      for(let line=0;line<Math.max(...pieces.map(v=>v.length));line++){
        const n=output.length+1;
        let height=30;
        const cells=pieces.map((values,i)=>{
          const v=values[line]??"";
          const style=n===1?1:(i===0?3:n%2?2:0);
          const attrs=`r="${column(i+1)}${n}" s="${style}"`;
          if(typeof v==="number")return `<c ${attrs} t="n"><v>${v}</v></c>`;
          height=Math.max(height,Math.ceil(length(v)/(widths[i]-4))*19+10);
          const text=escape(v.replace(/_x[\da-f]{4}_/gi,code=>"_x005F_"+code.slice(1)));
          return `<c ${attrs} t="inlineStr"><is><t xml:space="preserve">${text}</t></is></c>`;
        }).join("");
        output.push(`<row r="${n}" ht="${height}" customHeight="1">${cells}</row>`);
      }
    }
    return `<worksheet xmlns="${S}"><sheetViews><sheetView workbookViewId="0" showGridLines="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>${cols}</cols><sheetData>${output.join("")}</sheetData></worksheet>`;
  }
  function excel(model){
    const main=[["沃尔玛调研","AI 调研报告"],["标题",model.title],["保存时间（北京）",model.created],["更新时间（北京）",model.updated]];
    if(model.answered)main.push(["回答时间（北京）",model.answered]);
    for(const line of model.question.split("\n"))main.push(["调研问题",line]);
    const sources=[["编号","来源","引用摘要"]],charts=[["编号","指标","样本或时间","数值","单位"]],tables=[];
    const kinds={code:"代码",heading:"小标题",quote:"引用",paragraph:"分析",bullet:"要点"};
    for(const block of model.body){
      if(block.kind==="table"){
        const name="分析表 "+(tables.length+1);
        const widths=block.rows[0].map((_,i)=>block.rows.reduce((width,row)=>
          Math.max(width,Math.min(58,length(row[i])+5)),18));
        tables.push({name,widths,rows:block.rows});
        main.push(["数据表",`详见工作表「${name}」`]);
      }else main.push([kinds[block.kind],block.text]);
    }
    model.sources.forEach((s,i)=>{
      for(const line of s.text.split("\n"))sources.push([i+1,s.label,line]);
      for(const row of s.charts)charts.push([i+1,...row]);
    });
    if(!model.sources.length)sources.push(["—","无引用","本次分析未附调研来源，请核实 AI 回答中的数据。"]);
    const sheets=[{name:"调研报告",widths:[25,100],rows:main},...tables,
      {name:"数据来源",widths:[12,38,98],rows:sources}];
    if(charts.length>1)sheets.push({name:"图表数据",widths:[12,42,40,24,16],rows:charts});
    const files={"xl/styles.xml":excelStyles()},relations=[];
    const types={"xl/workbook.xml":"spreadsheetml.sheet.main","xl/styles.xml":"spreadsheetml.styles"};
    const list=sheets.map((sheet,i)=>{
      const path="worksheets/sheet"+(i+1)+".xml";
      files["xl/"+path]=worksheet(sheet);
      types["xl/"+path]="spreadsheetml.worksheet";
      relations.push(["worksheet",path]);
      return `<sheet name="${sheet.name}" sheetId="${i+1}" r:id="rId${i+1}"/>`;
    }).join("");
    relations.push(["styles","styles.xml"]);
    files["xl/_rels/workbook.xml.rels"]=rels(relations);
    files["xl/workbook.xml"]=`<workbook xmlns="${S}" xmlns:r="${R}"><bookViews><workbookView/></bookViews><sheets>${list}</sheets></workbook>`;
    return archive("xl/workbook.xml",types,files);
  }

  async function download(report,format){
    if(!["docx","xlsx","pdf"].includes(format))throw Error("请选择 Word、Excel 或 PDF。");
    const model=normalize(report);
    const safe=Array.from(model.title.replace(/[\x00-\x1f<>:"/\\|?*]/g," ").replace(/\s+/g," ").trim()).slice(0,66).join("");
    const name="调研报告-"+(safe||"AI")+"-"+date(new Date()).slice(0,10);
    if(format==="pdf")return printReport(model,name);
    if(!globalThis.fflate)throw Error("导出组件尚未加载，请刷新页面后再试。");
    const data=format==="docx"?word(model):excel(model);
    const mime=format==="docx"?"wordprocessingml.document":"spreadsheetml.sheet";
    const blob=new Blob([data],{type:"application/vnd.openxmlformats-officedocument."+mime});
    const url=URL.createObjectURL(blob),link=document.createElement("a");
    link.download=name+"."+format;
    link.href=url;
    document.body.append(link);
    try{link.click();}
    finally{link.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);}
  }
  return {download};
})();
