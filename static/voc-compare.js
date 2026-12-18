"use strict";
globalThis.vocCompareDesk=(()=>{
  const colors=["#087e75","#4966bf","#ad6617","#a04983","#6958b0"];
  const methods={all:"全部标签",rule:"规则标签",ai:"已有 AI 标签"};
  const names={issue:"改良优先级",need:"未满足需求",scene:"人群与场景",bad:"差评原文"};
  const filters=[
    ["days","发表日期",{"30":"近 30 天","90":"近 90 天","180":"近 180 天","360":"近 360 天",all:"全部日期"}],
    ["variant","商品变体",{all:"全部变体",current:"仅当前变体"}],["method","来源",methods]
  ];
  const site=r=>r.host==="business.walmart.com"?"商业站":"消费者站";
  const group=r=>[site(r),r.source==="import"?"文件导入":"浏览器采集",r.sort==="relevancy"?"相关度":"最新发布"].join(" · ");
  const title=r=>r.name||"Item "+r.item_id;
  const marker=i=>`<span class="vc-marker" style="--vc-accent:${colors[i]}">${String.fromCharCode(65+i)}</span>`;
  const rate=p=>p.rate===null?"—":num(p.rate,1)+"%";
  const stamp=v=>new Date(v).toLocaleString("zh-CN",{timeZone:"Asia/Shanghai",year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hour12:false});
  let incoming=null,remembered=null;
  function seed(params){incoming=params;}
  function request(params){
    const q=new URLSearchParams(params);
    return api("/api/voc-compare?"+q);
  }
  function controls(data){
    const s=data.selection;
    return `<section class="panel vc-panel"><div class="vc-line">
      <div class="vc-row">${filters.map(([key,label,values])=>`<label>${label}
        <select class="input" id="vc-${key}">${Object.entries(values).map(([k,v])=>
          `<option value="${k}" ${k===s[key]?"selected":""}>${v}</option>`).join("")}</select></label>`).join("")}</div>
      <div class="vc-row"><button class="btn small" data-vc="voc">新增报告</button>
        ${data.products?`<button class="btn small" data-vc="edit">调整商品（${s.ids.length}）</button>
        <button class="btn primary small" data-vc="ask" ${data.summary.total?"":"disabled"}>AI 解读</button>`:""}</div></div>
      <div id="vc-picker" hidden></div></section>`;
  }
  function cards(d){
    return `<section class="vc-cards" aria-label="分商品样本">${d.products.map((r,i)=>`
      <article class="panel vc-panel"><div class="vc-line">${marker(i)}
        <button class="row-action" data-report="${esc(r.id)}" title="打开商品评论报告">${esc(r.item_id)} ↗</button></div>
        <h3 title="${esc(title(r))}">${esc(title(r))}</h3>
        <div class="vc-line"><div><small>样本差评率</small><b class="vc-rate">${rate(r)}</b></div>
        <button class="vc-link" data-bad="${i}" ${r.bad?"":"disabled"}>${num(r.bad)} 条差评</button></div>
        <small>有效评分 ${num(r.rated)} 条 · 已有 AI 标签 ${num(r.ai)} 条</small>
        <small>报告时间 ${esc(stamp(r.at))}</small></article>`).join("")}</section>`;
  }
  function trend(d){
    // Every column uses the exact same time interval for all products. A blank bar is not 0%.
    const keys=d.products.map((r,i)=>`<span>${marker(i)} ${esc(r.item_id)}</span>`);
    const overview=d.summary;
    return `<section class="panel vc-panel"><div class="vc-line">
        <h2>差评趋势</h2><span class="vc-muted">${d.start} 至 ${d.end} · ${group(d.products[0])}</span></div>
        <p>按评论发表日，以最早一份报告的采集日为截止日。${num(overview.total)} 条评论中有 ${num(overview.rated)} 条有效评分，${num(overview.bad)} 条为 1–2 星。</p>
        <div class="vc-scroll" tabindex="0" aria-label="差评率及各期差评条数">
        <table><thead><tr><th>商品</th>${d.periods.map(p=>`<th title="${p.start} 至 ${p.end}">${p.start.slice(5)} – ${p.end.slice(5)}</th>`).join("")}</tr></thead>
        <tbody>${d.products.map((r,i)=>`<tr><th scope="row">${marker(i)} ${esc(r.item_id)}</th>
          ${r.trend.map((point,j)=>`<td><button class="vc-point" data-bad="${i}" data-period="${j}" ${point.bad?"":"disabled"}
          aria-label="${esc(r.item_id)}，${d.periods[j].start} 至 ${d.periods[j].end}，${point.bad} 条差评，${point.rated} 条有效评分">
          <span>${rate(point)} <small>${num(point.bad)}/${num(point.rated)}</small></span>
          <i style="--vc-accent:${colors[i]}">${point.rate!==null?`<b style="width:${point.rate}%"></b>`:""}</i></button></td>`).join("")}</tr>`).join("")}
        </tbody></table></div>
        <p>横条为差评率，数字为差评数 / 有效评分数。各段不足 ${d.min_rated} 条有效评分时仅显示数量。点击有差评的格子可看原文。</p>
        <details class="vc-notes"><summary>已排除 ${num(d.shared)} 个跨商品重复评论 ID · 查看样本口径</summary>
          <p>只使用所选报告中有发表日期且落在共同时间段内的评论。重复 ID 从各份报告同时移除，再按标签来源筛选。各商品采集量和评论覆盖期可能不同，样本不能代表全部买家。</p>
          ${d.products.map((r,i)=>`<small>${keys[i]}　报告 ${num(r.count)} 条 → 期内所选变体 ${num(r.in_range)} 条 → 去重筛选后 ${num(r.total)} 条</small>`).join("")}</details></section>`;
  }
  function issues(d){
    if(!d.issue.length)return `<section class="panel vc-panel"><h2>改良优先级</h2>
      <p>当前范围未识别到差评或高星评论中的负面标签。可在上方查看差评原文或扩大样本范围。</p></section>`;
    return `<section class="panel vc-panel">
      <div class="vc-line"><h2>改良优先级</h2><span class="badge">${d.issue.filter(t=>t.affected>1).length} 项共同痛点</span></div>
      <p>优先看有该问题的差评覆盖了几件商品，再看差评数。高星抱怨来自 4–5 星评论，单条评论同一主题只计一次。</p>
      <div class="vc-split"><div class="vc-issues">${d.issue.map((t,i)=>`
        <button class="vc-issue" data-issue="${i}" aria-pressed="${i===0}" aria-controls="vc-plan">
        <span class="vc-line"><strong>${String(i+1).padStart(2,"0")}　${esc(t.label)}</strong>
        <span class="vc-tag">${t.affected>1?"共同痛点":"单品反馈"}</span></span>
        <span>${t.low_items} 件商品有相关差评 · ${num(t.bad)} 条差评 · ${num(t.count-t.bad)} 条高星抱怨</span>
        </button>`).join("")}</div><article id="vc-plan" aria-live="polite">${plan(d,0)}</article></div>
      <small>各类最多展示前 30 项，标签取自本账号的规则或已有 AI 标注。建议用于安排复核，发布前请验证实物与服务条款。</small></section>`;
  }
  function plan(d,i){
    const t=d.issue[i];
    return `<div class="vc-line"><h3>${esc(t.label)}</h3>
      <button class="btn small" data-detail="issue" data-topic="${i}">查看 ${num(t.count)} 条原文 →</button></div>
      <div class="vc-chips">${d.products.map((r,j)=>`<button class="vc-chip" data-detail="issue" data-topic="${i}" data-index="${j}"
        ${t.by_product[j]?"":"disabled"} title="${esc(title(r))}">${marker(j)} ${esc(r.item_id)} · ${num(t.by_product[j])}</button>`).join("")}</div>
      <dl>${t.actions.map((a,j)=>`<dt>${["产品改良","Listing 优化","FAQ 建议问题"][j]}</dt><dd>${esc(a)}</dd>`).join("")}</dl>`;
  }
  function insights(d,k){
    return `<section class="panel vc-panel"><h2>${names[k]}</h2>
      <p>${k==="scene"?"按使用场景、人群和购买动机汇总。":"复核买家明确提出的期望与改进建议。"}点击查看原文。</p>
      <div class="vc-list">${d[k].map((t,i)=>`<button class="vc-insight" data-detail="${k}" data-topic="${i}">
      <strong>${esc(t.label)}</strong><span>${t.affected} 件商品 · ${num(t.count)} 条 →</span></button>`).join("")||"<p>当前范围暂无相关证据。</p>"}</div></section>`;
  }
  function study(d){
    if(!d.products)return "";
    return cards(d)+trend(d)+(d.summary.total
      ?issues(d)+`<div class="vc-pair">${insights(d,"scene")}${insights(d,"need")}</div>`
      :`<section class="panel vc-panel"><h2>当前范围暂无独立样本</h2><p>请检查报告是否共享评论池、是否有发表日期，或尝试全部日期、全部变体和全部标签。</p></section>`);
  }
  function picker(root,d,load){
    const box=$("#vc-picker",root), chosen=d.selection.ids.slice();
    const byId=id=>d.catalog.find(r=>r.id===id);
    const editor=!!d.products;
    box.hidden=false;
    if(editor){
      $("#vc-results",root).hidden=true;
      for(const b of $$('[data-vc="edit"],[data-vc="ask"]',root))b.disabled=true;
    }
    box.innerHTML=`<div class="vc-line"><div><h2>选择 2–5 件商品</h2>
      <p>每件选一份同站点、同排序、同来源的报告。下方列出最近 200 份有评论且已停止采集和分析的报告。</p></div>
      <input class="input" id="vc-search" type="search" maxlength="100" aria-label="搜索报告" placeholder="搜索商品名或 Item ID"></div>
      <div class="vc-options"></div><div class="vc-line"><div class="vc-chips" aria-live="polite"></div>
      <div class="vc-row"><button class="row-action" id="vc-clear">清空</button>
      ${editor?'<button class="btn small" id="vc-cancel">取消</button>':""}
      <button class="btn primary" id="vc-apply">开始对比</button></div></div>`;
    const search=$("#vc-search",box), list=$(".vc-options",box), chips=$(".vc-chips",box);
    const apply=$("#vc-apply",box),clear=$("#vc-clear",box);
    function update(){
      const picked=chosen.map(byId);
      apply.disabled=chosen.length<2;
      apply.textContent=`开始对比（${chosen.length}/5）`;
      clear.disabled=!chosen.length;
      for(const el of $$("input",list)){
        const r=byId(el.value);
        el.checked=chosen.includes(el.value);
        const note=!picked.length||el.checked?"":group(picked[0])!==group(r)?"采集条件不同":
          picked.some(p=>p.item_id===r.item_id)?"已选同商品":chosen.length===5?"已选满":"";
        el.disabled=!!note;
        $(".vc-reason",el.parentElement).textContent=note;
      }
      chips.innerHTML=picked.map((r,i)=>`<button class="vc-chip" data-drop="${esc(r.id)}" aria-label="移除 ${esc(r.item_id)}">${marker(i)} ${esc(r.item_id)} ×</button>`).join("");
    }
    function draw(){
      const term=search.value.toLowerCase().trim();
      list.innerHTML=d.catalog.filter(r=>[r.item_id,r.name,group(r)].join(" ").toLowerCase().includes(term)).map(r=>`
        <label><input type="checkbox" value="${esc(r.id)}"><span>
          <strong>${esc(title(r))}</strong>
          <small>${esc(r.item_id)} · ${num(r.count)} 条 · ${esc(stamp(r.at))}</small>
          <small>${group(r)}</small></span><span class="vc-reason"></span></label>`).join("")
        ||`<p>${d.catalog.length?"没有符合条件的报告。":"暂无可用报告。请先在「商品评论 VOC」采集或导入至少两件商品的评论。"}</p>`;
      update();
    }
    const remove=id=>{const pos=chosen.indexOf(id);if(pos>=0)chosen.splice(pos,1);update();};
    list.onchange=e=>{if(e.target.checked)chosen.push(e.target.value);else remove(e.target.value);update();};
    chips.onclick=e=>{const b=e.target.closest("[data-drop]");if(b)remove(b.dataset.drop);};
    search.oninput=draw;
    clear.onclick=()=>{chosen.length=0;update();};
    if(editor)$("#vc-cancel",box).onclick=()=>load(d.selection);
    apply.onclick=()=>load({ids:chosen,...filterValues(root)});
    draw();
  }
  const filterValues=root=>Object.fromEntries(filters.map(([k])=>[k,$("#vc-"+k,root).value]));
  function evidence(d,button){
    const arg=button.dataset;
    const detail=arg.detail||"bad", label=d[detail]?.[arg.topic]?.label||"";
    const index=arg.bad??arg.index??-1, period=arg.period??-1;
    const range=d.periods[period]||d;
    const sub=[d.products[index]?.item_id||"全部商品",range.start+" 至 "+range.end,"按商品分组"].join(" · ");
    modal(label||names[detail],sub,'<section class="vc-evidence" aria-live="polite"></section>');
    const host=$(".vc-evidence");
    async function page(n){
      host.innerHTML="<p>正在读取评论原文…</p>";
      const data=await request({...d.selection,detail,label,index,period,page:n});
      if(!host.isConnected||!$("#modal").open||globalThis.serverSignedOut)return;
      host.innerHTML=`<div class="vc-line"><strong>${num(data.total)} 条原文</strong>
        <div class="vc-row"><button class="btn small" data-page="${n-1}" ${n===1?"disabled":""}>上一页</button>
        <span>${n} / ${data.pages||1}</span><button class="btn small" data-page="${n+1}" ${n>=data.pages?"disabled":""}>下一页</button></div></div>
        ${data.rows.map(r=>`<article><div class="vc-line"><button class="row-action" data-report="${esc(r.report)}">${esc(r.item)} · 查看报告 ↗</button>
          <span>${r.rating?r.rating+" ★":"未评分"} · ${esc(r.date)} · ${methods[r.method]}</span></div>
          ${r.quote?`<blockquote>${esc(r.quote)}</blockquote>`:""}
          ${r.title?`<b>${esc(r.title)}</b>`:""}<p>${esc(r.text)}</p>
          <small>评论 ID ${esc(r.review_id)} · 变体 ${esc(r.variant||"未知")}</small></article>`).join("")||"<p>当前报告已变化，请刷新后重新对比。</p>"}`;
      $("#modal").scrollTop=0;
      for(const b of $$("[data-page]",host))b.onclick=()=>action(()=>page(Number(b.dataset.page)));
      for(const b of $$("[data-report]",host))b.onclick=()=>open(b.dataset.report);
    }
    return page(1);
  }
  function open(id){vocView.choose(id);setView("voc");}
  function mount(host){
    const root=document.createElement("div");
    root.className="vc-desk";
    host.replaceChildren(root);
    const initial=incoming||remembered||{};
    incoming=null;
    let sequence=0;
    function paint(d,s){
      const missing=(s.items||[]).filter(x=>!d.products?.some(r=>r.item_id===x)&&
        !d.selection.ids.some(id=>d.catalog.some(r=>r.id===id&&r.item_id===x)));
      root.innerHTML=controls(d)+(missing.length?`<div class="vc-alert" role="status">以下商品暂无可同组对比的报告，点击编号可前往采集。
        ${missing.map(id=>`<button class="row-action" data-new="${esc(id)}">${esc(id)} ↗</button>`).join("")}</div>`:"")+
        `<div id="vc-results">${study(d)}</div>`;
      if(!d.products)picker(root,d,load);
      root.onchange=e=>{
        if(e.target.matches("select")&&$("#vc-picker",root).hidden)load({...d.selection,...filterValues(root)});
      };
      root.onclick=e=>action(async()=>{
        const b=e.target.closest("button");
        if(!b||b.disabled)return;
        const arg=b.dataset;
        if(arg.vc==="voc")setView("voc");
        else if(arg.new)openProductVoc(arg.new,s.site_host);
        else if(arg.report)open(arg.report);
        else if(arg.vc==="edit"){picker(root,d,load);$("#vc-search",root).focus();}
        else if(arg.vc==="ask")await marketDesk.ask({kind:"voc-compare",id:"current",selection:d.selection},
          "请根据多竞品 VOC 汇总，比较差评趋势、共同痛点和单品风险，按优先级给出产品改良、Listing 与 FAQ 验证清单。标出样本量、证据限制和待核实的假设，不要虚构原文或承诺。");
        else if(arg.issue!==undefined){
          for(const el of $$(".vc-issue",root))el.setAttribute("aria-pressed",String(el===b));
          const box=$("#vc-plan",root);
          box.innerHTML=plan(d,Number(arg.issue));
          if(box.getBoundingClientRect().top>=innerHeight)box.scrollIntoView({block:"nearest"});
        }else if(arg.detail||arg.bad!==undefined)await evidence(d,b);
      });
    }
    async function load(s){
      const n=++sequence, live=()=>n===sequence&&root.isConnected&&!globalThis.serverSignedOut;
      if(!root.hasChildNodes())root.innerHTML='<section class="panel vc-panel" role="status">正在读取评论报告…</section>';
      root.setAttribute("aria-busy","true");
      root.inert=true;
      try{
        const d=await request(s);
        if(!live())return;
        remembered=d.selection;
        paint(d,s);
      }catch(e){
        if(!live())return;
        root.innerHTML=`<section class="panel vc-panel"><p role="alert">${esc(e.message)}</p>
          <button class="btn small" id="vc-retry">重试</button> <button class="btn primary small" id="vc-reset">重新选择</button></section>`;
        $("#vc-retry",root).onclick=()=>load(s);
        $("#vc-reset",root).onclick=()=>load({});
      }finally{
        if(live()){root.removeAttribute("aria-busy");root.inert=false;}
      }
    }
    return load(initial);
  }
  return {mount,seed};
})();
