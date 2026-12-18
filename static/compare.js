"use strict";
// The selected products stay in memory for this page. Only an explicit save creates a private group.
globalThis.compareDesk=(()=>{
  const ranges={"7d":"近 7 天","30d":"近 30 天","90d":"近 90 天","180d":"近 180 天","365d":"近 365 天",all:"全部时间"};
  const metrics={organic_rank:"自然排名",rank:"展示排名",price:"价格",rating:"评分",review_count:"文字评论",order_limit:"库存参考"};
  const palette=["#087e75","#4566cb","#bf7311","#ad4d86","#6e50b1"];
  const fields=[
    ["price","售价 / USD","低价"],["organic_rank","自然排名","靠前"],["organic_delta","自然排名变化","上升"],
    ["rank","展示排名","靠前"],["rank_delta","展示排名变化","上升"],
    ["order_limit","库存参考"],["stock_delta","较上次库存"],["order_limit_at","库存时间"],["stock_zip","库存邮编"],
    ["previous_stock_at","上次库存时间"],["previous_stock_zip","上次库存邮编"],
    ["rating","评分","高分"],["rating_count","评分人数"],["review_count","文字评论"],
    ["review_delta","文字评论增量","增长"],["bad_rate","差评率 · VOC"],["bad_total","VOC 样本量"],
    ["voc_at","VOC 时间"],["seller","卖家"],["variant","商品变体"],["last_seen_at","最近出现"]
  ];
  const stamp=v=>v?captureDate(v)+" "+captureTime(v):"—";
  const fmt=(key,v)=>{
    if(v==null||v==="")return "—";
    if(key.endsWith("_at"))return stamp(v);
    if(key.endsWith("_delta"))return (v>0?"+":"")+num(v);
    if(key==="price")return money(v);
    if(key==="rating")return num(v,1)+" ★";
    if(key==="bad_rate")return num(v,1)+"%";
    if(key==="seller"||key.endsWith("_zip")||key==="variant")return String(v);
    return num(v);
  };
  const dot=i=>`<i class="cmp-dot" style="background:${palette[i]}"></i>`;
  const group=d=>d.groups.find(x=>x.id===d.source);
  const isTop=d=>group(d)?.kind==="top100";
  const columns=d=>isTop(d)?fields.filter(([k])=>!k.startsWith("organic")&&!k.startsWith("review")).map(field=>
    field[0]==="rating_count"?["rating_count","评分 / 评论总数"]:field):fields;
  const axes=d=>isTop(d)?{rank:"展示排名",price:"价格",rating:"评分",rating_count:"评分 / 评论总数",order_limit:"库存参考"}:metrics;
  const selection=d=>({source:d.source,period:d.period,ids:d.ids,mine:d.mine||""});
  const params=(s,q="")=>new URLSearchParams({source:s.source||"",period:s.period||"30d",ids:(s.ids||[]).join(","),mine:s.mine||"",q});
  const title=r=>r.name||"商品 "+r.item_id;
  const photo=r=>image(r,"cmp-image")||'<span class="cmp-image cmp-none" aria-hidden="true">◇</span>';
  const basePhrase=d=>d.baseline_at?`${stamp(d.baseline_at)} → ${stamp(d.at)}`:"暂缺可比较的历史快照";
  const warnings=d=>[...new Set([...(d.warnings||[]),...d.rows.flatMap(r=>(r.warnings||[]).map(v=>r.item_id+" · "+v))])];
  const caption="变化值比较时段内首末快照，排名为正表示上升。库存按最近两次有效记录计算，邮编、卖家和变体差异可能影响对比。库存变化不能直接推算销量。VOC 差评率取最近报告中 1–2 星评论占有效评分的比例。";
  let incoming=null, remembered=null;
  function seed(s){
    incoming={source:s.source||s.run_id,period:s.period||"30d",ids:[...new Set((s.ids||[]).map(String))].slice(0,5),mine:s.mine||""};
  }
  function exportData(d){
    const head=d.rows.map(r=>r.item_id===d.mine?"我的商品 · "+r.item_id:r.item_id);
    const raw=(k,v)=>v==null?"":k.endsWith("_at")?stamp(v):v;
    return marketDesk.exportReport("竞品调研报告",[
      {name:"竞品对比",rows:[["指标",...head],["商品名称",...d.rows.map(title)],
        ...columns(d).map(([k,name])=>[name+(k==="bad_rate"?" (%)":""),...d.rows.map(r=>raw(k,r[k]))])]},
      {name:"历史趋势",rows:[["快照时间（北京时间）","快照 ID","Item ID","商品",...Object.values(axes(d)),"库存时间（北京时间）","库存邮编"],
        ...d.history.flatMap(h=>d.rows.map((r,i)=>[stamp(h.at),h.id,r.item_id,title(r),...Object.keys(axes(d)).map(k=>h.points[i]?.[k]??""),
          raw("order_limit_at",h.points[i]?.order_limit_at),h.points[i]?.stock_zip??""]))]},
      {name:"数据说明",rows:[["项目","说明"],["样本分组",group(d)?.label||""],["时间范围",ranges[d.period]],["快照时间（北京时间）",d.baseline_at?basePhrase(d):stamp(d.at)],
        ["快照数",d.history.length],["统计口径",caption],["缺失值","空白代表无记录"],...warnings(d).map(x=>["提示",x])]}
    ]);
  }
  function controls(d,current){
    const saved=d.saved.find(x=>x.id===current),ready=d.rows.length>=2;
    return `<section class="panel cmp-filters"><div class="cmp-row">
      <label>数据分组 <select class="input" id="cmp-source" ${!d.groups.length?"disabled":""}>${["keyword","top100"].map(k=>{
        const groups=d.groups.filter(g=>g.kind===k);
        return groups.length?`<optgroup label="${k==="top100"?"TOP100 榜单":"关键词快照"}">${groups.map(g=>`<option value="${esc(g.id)}" ${g.id===d.source?"selected":""}>${esc(g.label)}</option>`).join("")}</optgroup>`:"";
      }).join("")}</select></label>
      <label>对比时段 <select class="input" id="cmp-period">${Object.entries(ranges).map(([v,t])=>`<option value="${v}" ${v===d.period?"selected":""}>${t}</option>`).join("")}</select></label>
      <label>我的组合 <select class="input" id="cmp-saved"><option value="">新对比</option>${d.saved.map(x=>`<option value="${esc(x.id)}" ${x.id===current?"selected":""}>${esc(x.name)}</option>`).join("")}</select></label>
      <button class="btn" data-cmp="refresh">刷新</button></div>
      <div class="cmp-line"><span class="cmp-sub">${d.at?"快照时间（北京时间） "+stamp(d.at)+(d.history.length?" · "+d.history.length+" 次观测":""):"该时段内暂无快照，可切换时间范围或分组"}</span>
      <div class="cmp-actions">${saved?'<button class="btn small danger" data-cmp="delete">删除组合</button><button class="btn small" data-cmp="copy">另存为</button>':""}
      <button class="btn small" data-cmp="save" ${ready?"":"disabled"}>${saved?"更新组合":"保存组合"}</button>
      <button class="btn small" data-cmp="voc-compare" ${ready?"":"disabled"}>对比评论</button>
      <button class="btn small" data-cmp="export" ${ready?"":"disabled"} title="下载 Excel 对比报告">导出报告</button>
      <button class="btn small primary" data-cmp="ask" ${ready?"":"disabled"}>✧ AI 分析</button></div></div></section>`;
  }
  function matrix(d){
    const rows=d.rows,notes=warnings(d);
    return `<section class="panel cmp-card"><div class="cmp-line"><div><h2>指标对比 <small>${rows.length} 件商品</small></h2>
      <p class="cmp-sub">${basePhrase(d)} · 标记有至少两个有效值的领先项</p></div>
      <div class="cmp-actions"><label class="cmp-mine">我的商品 <select id="cmp-mine" class="input">
      <option value="">未指定</option>${rows.map(r=>`<option value="${esc(r.item_id)}" ${d.mine===r.item_id?"selected":""}>${esc(r.item_id)} · ${esc(title(r))}</option>`).join("")}</select></label>
      <button class="btn small" data-cmp="edit">调整商品</button><button class="btn small" data-cmp="trend">历史趋势 ↓</button></div></div>
      ${notes.length?`<details class="cmp-note"><summary>${esc(notes[0])}${notes.length>1?" 等 "+notes.length+" 条提示":""}</summary>
        <ul>${notes.map(x=>`<li>${esc(x)}</li>`).join("")}</ul></details>`:""}
      <div class="cmp-scroll" tabindex="0" aria-label="横向滚动查看对比"><table class="cmp-grid">
      <thead><tr><th scope="col">指标</th>${rows.map((r,i)=>`<th scope="col" class="${r.item_id===d.mine?"cmp-own":""}">
        <div class="cmp-item">${photo(r)}<div><b>${dot(i)}${r.item_id===d.mine?"我的商品":"竞品 "+rows.slice(0,i+1).filter(x=>x.item_id!==d.mine).length}</b>
        <button class="row-action" data-product="${esc(r.item_id)}" title="进入产品追踪">${esc(r.item_id)} ↗</button></div></div>
        <span class="cmp-name" title="${esc(title(r))}">${esc(title(r))}</span></th>`).join("")}</tr></thead>
      <tbody>${columns(d).map(([k,n,mode])=>{
        const vals=rows.map(r=>r[k]).filter(Number.isFinite);
        const best=mode==="低价"||mode==="靠前"?Math.min(...vals):Math.max(...vals);
        const mark=mode&&vals.length>=2&&Math.max(...vals)!==Math.min(...vals)&&(!k.endsWith("_delta")||best>0);
        return `<tr><th scope="row">${n}</th>${rows.map(r=>{
          const v=r[k],delta=k.endsWith("_delta")&&v!==0&&Number.isFinite(v);
          return `<td class="${r.item_id===d.mine?"cmp-own":""}"><span class="${delta?(v>0?"cmp-up":"cmp-down"):""}">${esc(fmt(k,v))}</span>${mark&&best===v?`<span class="cmp-best">${mode}</span>`:""}</td>`;
        }).join("")}</tr>`;
      }).join("")}</tbody></table></div><p class="cmp-sub cmp-foot">${caption} “—” 表示暂无数据。</p></section>`;
  }
  function trend(el,d,metric){
    const rows=d.rows,hist=d.history,hidden=new Set(),series=axes(d);
    let position=hist.length-1;
    el.innerHTML=`<div class="cmp-line"><div><h2>历史趋势</h2><p class="cmp-sub">按快照先后等距排列，缺失观测保留空档</p></div>
      <div class="cmp-tabs">${Object.entries(series).map(([k,t])=>`<button data-metric="${k}" aria-pressed="${k===metric}">${t}</button>`).join("")}</div></div>
      <div class="cmp-legend">${rows.map((r,i)=>`<button data-series="${i}" title="${esc(title(r))}" aria-pressed="true">${dot(i)}${d.mine===r.item_id?"我的商品 · ":""}${esc(r.item_id)}</button>`).join("")}</div>
      <div class="cmp-plot"></div><div class="cmp-read"></div>`;
    const plot=$(".cmp-plot",el),read=$(".cmp-read",el);
    function paint(){
      const vals=hist.map(h=>rows.map((r,i)=>hidden.has(i)?null:h.points[i]?.[metric]));
      const good=vals.flat().filter(Number.isFinite);
      read.innerHTML="";
      if(!good.length){
        plot.innerHTML='<p class="cmp-blank">当前指标暂无有效观测，试试其他指标或更长时段。</p>';
        return;
      }
      const reverse=metric.endsWith("rank"),small=el.clientWidth<620;
      const w=small?440:920,H=small?230:190,L=78,R=w-22;
      const min=Math.min(...good),max=Math.max(...good),scale=metric==="price"?100:metric==="rating"?10:1;
      const ticks=Math.min(4,Math.round((max-min)*scale));
      const x=i=>hist.length===1?(L+R)/2:L+(R-L)*i/(hist.length-1);
      const y=v=>20+H*(min===max?0.5:(reverse?v-min:max-v)/(max-min));
      let svg="";
      for(let j=0;j<=ticks;j++){
        let v=ticks?min+(max-min)*j/ticks:min;
        if(metric!=="price"&&metric!=="rating")v=Math.round(v);
        svg+=`<path d="M${L} ${y(v)}H${R}" stroke="#d9e5eb" stroke-dasharray="4 5"/><text x="${L-8}" y="${y(v)+4}" text-anchor="end">${fmt(metric,v)}</text>`;
      }
      const count=Math.min(hist.length,small?3:6),sameDate=captureDate(hist[0].at)===captureDate(hist.at(-1).at);
      for(let i=0;i<count;i++){
        const j=Math.round(i*(hist.length-1)/Math.max(1,count-1));
        svg+=`<text x="${x(j)}" y="${H+46}" text-anchor="middle">${sameDate?captureTime(hist[j].at):day(hist[j].at)}</text>`;
      }
      rows.forEach((_,i)=>{
        let points="",line="",prev=false;
        vals.forEach((point,j)=>{
          const v=point[i];
          if(Number.isFinite(v)){
            line+=(prev?"L":"M")+x(j)+" "+y(v);
            points+=`<circle cx="${x(j)}" cy="${y(v)}" r="${hist.length>50?1.8:3.5}" stroke="white" fill="${palette[i]}"/>`;
          }
          prev=Number.isFinite(v);
        });
        svg+=`<path d="${line}" stroke="${palette[i]}" stroke-width="2.5" fill="none" stroke-linejoin="round"/>${points}`;
      });
      plot.innerHTML=`<svg viewBox="0 0 ${w} ${H+55}" role="slider" tabindex="0" aria-label="${series[metric]}趋势，左右方向键查看快照" aria-valuemin="1" aria-valuemax="${hist.length}">${svg}<path class="cmp-guide" stroke="#788a99" stroke-dasharray="3 3"/></svg>`;
      const chart=$("svg",plot);
      const select=i=>{
        position=Math.max(0,Math.min(i,hist.length-1));
        const label=stamp(hist[position].at);
        const details=rows.map((r,k)=>{
          if(hidden.has(k))return "";
          const point=hist[position].points[k];
          const stock=metric==="order_limit"&&point?.order_limit!=null?
            ` · 库存采于 ${stamp(point.order_limit_at)} · 邮编 ${esc(point.stock_zip||"未知")}`:"";
          return `<span>${dot(k)}${esc(r.item_id)} <b>${fmt(metric,vals[position][k])}</b>${stock}</span>`;
        }).join("");
        $(".cmp-guide",chart).setAttribute("d",`M${x(position)} 9V${H+27}`);
        read.innerHTML=`<strong>${label}</strong>${details}`;
        chart.setAttribute("aria-valuenow",String(position+1));
        chart.setAttribute("aria-valuetext",read.innerText);
      };
      chart.onpointermove=chart.onpointerdown=e=>{
        const v=(e.clientX-chart.getBoundingClientRect().left)*w/chart.getBoundingClientRect().width;
        select(Math.round((v-L)/(R-L)*(hist.length-1)));
      };
      chart.onkeydown=e=>{
        if(!["Home","End","ArrowLeft","ArrowRight"].includes(e.key))return;
        e.preventDefault();
        select(e.key==="Home"?0:e.key==="End"?hist.length-1:position+(e.key==="ArrowLeft"?-1:1));
      };
      select(position);
    }
    for(const b of $$("[data-metric]",el))b.onclick=()=>{
      metric=b.dataset.metric;
      for(const t of $$("[data-metric]",el))t.setAttribute("aria-pressed",String(t===b));
      paint();
    };
    for(const b of $$("[data-series]",el))b.onclick=()=>{
      const i=Number(b.dataset.series);
      if(hidden.has(i))hidden.delete(i);
      else if(hidden.size<rows.length-1)hidden.add(i);
      else return toast("请至少保留一件商品");
      b.setAttribute("aria-pressed",String(!hidden.has(i)));
      paint();
    };
    paint();
  }

  function mount(host){
    const root=document.createElement("div");
    root.className="cmp-desk";
    root.innerHTML='<section class="panel panel-padding">正在读取已保存的调研快照…</section>';
    host.replaceChildren(root);
    const initial=incoming||remembered||{};
    incoming=null;
    let current=initial.savedId||"",data=null,revision=0;
    const live=n=>n===revision&&root.isConnected&&!globalThis.serverSignedOut;
    function editor(){
      const box=$("#cmp-picker",root),d=data,n=revision;
      let items=d.candidates,ids=d.ids.slice(),timer,serial=0;
      box.hidden=false;
      for(const b of $$('[data-cmp="save"],[data-cmp="copy"],[data-cmp="ask"],[data-cmp="export"],[data-cmp="voc-compare"],[data-cmp="edit"],#cmp-mine',root))b.disabled=true;
      box.innerHTML=`<div class="cmp-line"><div><h2>选择商品 <small>每组 2–5 件</small></h2>
        <p class="cmp-sub">在当前分组勾选商品，可按商品名或 Item ID 搜索。最多展示 120 项。</p></div>
        <input class="input" type="search" id="cmp-search" maxlength="80" aria-label="搜索商品" placeholder="搜索商品名或 Item ID"></div>
        <div class="cmp-options"></div>
        <div class="cmp-line cmp-foot"><div class="cmp-chips"></div><div class="cmp-actions">
        <button class="row-action" id="cmp-clear">清空</button>${d.ids.length>=2?'<button class="btn small" id="cmp-cancel">取消</button>':""}
        <button class="btn primary" id="cmp-apply">开始对比</button></div></div>`;
      const list=$(".cmp-options",box),apply=$("#cmp-apply",box),search=$("#cmp-search",box);
      function update(){
        apply.textContent=`开始对比（${ids.length}/5）`;
        apply.disabled=ids.length<2;
        $("#cmp-clear",box).disabled=!ids.length;
        for(const cb of $$("input",list)){
          cb.checked=ids.includes(cb.value);
          cb.disabled=!cb.checked&&ids.length>=5;
        }
        $(".cmp-chips",box).innerHTML=ids.map(id=>`<button class="cmp-chip" data-remove="${esc(id)}" aria-label="移除 ${esc(id)}">${esc(id)} ×</button>`).join("")||'<span class="cmp-sub">请至少勾选两件商品</span>';
      }
      function draw(){
        list.innerHTML=items.map(r=>`<label><input class="checkbox" type="checkbox" aria-label="选择 ${esc(r.item_id)}" value="${esc(r.item_id)}">${photo(r)}
          <span><b class="cmp-name" title="${esc(title(r))}">${esc(title(r))}</b><small>${r.rank?"#"+num(r.rank)+" · ":""}${esc(r.item_id)}
          ${esc(({mine:"自家",rival:"竞品",candidate:"候选"})[r.kind]||"")}</small></span></label>`).join("")||'<p class="cmp-sub">未找到匹配的商品，请尝试其他关键词或分组。</p>';
        list.scrollTop=0;
        update();
      }
      search.oninput=()=>{
        clearTimeout(timer);
        const q=search.value.trim(),seq=++serial;
        if(!q){items=d.candidates;draw();return;}
        list.textContent="正在搜索…";
        timer=setTimeout(async()=>{
          if(!live(n)||!search.isConnected)return;
          try{
            const result=await api("/api/compare?"+params({source:d.source,period:d.period},q));
            if(!live(n)||!search.isConnected||seq!==serial)return;
            items=result.candidates;draw();
          }catch(e){if(seq===serial)list.textContent=e.message;}
        },240);
      };
      list.onchange=e=>{
        if(e.target.checked)ids.push(e.target.value);
        else ids=ids.filter(id=>id!==e.target.value);
        update();
      };
      $(".cmp-chips",box).onclick=e=>{
        const b=e.target.closest("[data-remove]");
        if(b){ids=ids.filter(id=>id!==b.dataset.remove);update();}
      };
      $("#cmp-clear",box).onclick=()=>{ids=[];update();};
      if($("#cmp-cancel",box))$("#cmp-cancel",box).onclick=()=>paint();
      apply.onclick=()=>{
        const mine=ids.includes(d.mine)?d.mine:"";
        load({...selection(d),ids,mine});
      };
      draw();
    }
    function confirmGroup(op,id=current){
      const group=data.saved.find(s=>s.id===id);
      const remove=op==="delete",replace=op==="save"&&group;
      const label=remove?"删除组合":replace?"更新组合":"保存组合";
      const text=remove?"删除后会保留已采集的商品快照。":"仅当前账号可见。再次打开会读取同分组最新快照。";
      modal(label,text,`<form id="cmp-form">${remove?`<p>确认删除「${esc(group.name)}」？</p>`:
        `<label class="field"><span>组合名称</span><input class="input" id="cmp-name" maxlength="50" required placeholder="如 沙发核心竞品" value="${replace?esc(group.name):""}"></label>`}
        <div class="form-actions"><button type="button" class="btn">取消</button>
        <button type="submit" class="btn ${remove?"danger":"primary"}">${label}</button></div></form>`);
      const form=$("#cmp-form"),submit=$("[type=submit]",form);
      $("[type=button]",form).onclick=()=>$("#modal").close();
      $("#cmp-name",form)?.focus();
      const n=revision;
      form.onsubmit=e=>{
        e.preventDefault();
        if(!live(n)||submit.disabled)return;
        const payload=remove?{action:"delete",id}:{...selection(data),action:"save",id:replace?id:undefined,name:$("#cmp-name",form).value.trim()};
        if(remove||replace)payload.updated_at=group.updated_at;
        submit.disabled=true;
        action(async()=>{
          try{
            const result=await api("/api/compare",payload);
            if(form.isConnected)$("#modal").close();
            if(!live(n))return;
            data.saved=result.saved;
            current=remove?(current===id?"":current):result.id;
            paint();
            toast(remove?"已删除对比组合":"已保存对比组合");
          }finally{submit.disabled=false;}
        });
      };
    }
    function paint(){
      const d=data,ready=d.ids.length>=2;
      remembered={...selection(d),savedId:current};
      root.innerHTML=controls(d,current)+`<section class="panel cmp-card" id="cmp-picker" hidden></section>`;
      if(!d.groups.length){
        root.insertAdjacentHTML("beforeend",`<section class="panel cmp-blank"><h2>暂无可对比的分组</h2>
          <p>先采集一次关键词或 TOP100 榜单，再选择 2–5 件商品进行对比。</p>
          <button class="btn primary" data-cmp="overview">去关键词总览</button> <button class="btn" data-cmp="top100">去 TOP100 榜单</button></section>`);
      }else if(ready){
        root.insertAdjacentHTML("beforeend",matrix(d)+'<section class="panel cmp-card" id="cmp-trend"></section>');
        $("#cmp-mine",root).onchange=e=>load({...selection(d),mine:e.target.value});
        trend($("#cmp-trend",root),d,"rank");
      }else editor();
      $("#cmp-source",root).onchange=e=>load({source:e.target.value,period:d.period},"");
      $("#cmp-period",root).onchange=e=>load({...selection(d),period:e.target.value});
      $("#cmp-saved",root).onchange=e=>{
        const saved=d.saved.find(s=>s.id===e.target.value);
        load(saved||{source:d.source,period:d.period},saved?.id||"");
      };
      $('[data-cmp="refresh"]',root).onclick=()=>load(selection(d));
      for(const el of $$("[data-product]",root))el.onclick=()=>setView("product",el.dataset.product);
      for(const el of $$("[data-cmp]",root)){
        const op=el.dataset.cmp;
        if(op==="refresh")continue;
        el.onclick=()=>action(async()=>{
          if(op==="edit"){
            editor();
            $("#cmp-picker",root).scrollIntoView({block:"nearest"});
            $("#cmp-search",root).focus({preventScroll:true});
          }else if(op==="trend")$("#cmp-trend",root).scrollIntoView({block:"center"});
          else if(["save","copy","delete"].includes(op))confirmGroup(op);
          else if(op==="voc-compare"){
            vocCompareDesk.seed({items:d.ids.slice(),site_host:group(d)?.site_host});
            setView(op);
          }
          else if(op==="export")await exportData(d);
          else if(op==="ask")await marketDesk.ask({kind:"compare",id:"current",selection:selection(d)},
            "结合竞品对比数据，按价格、排名、库存参考、评分与评论分析竞争优劣势，并列出优先核实的三项行动。请标明数据日期、样本量和不可比项。");
          else setView(op);
        });
      }
    }
    async function load(s,savedId=current){
      const n=++revision;
      root.inert=true;
      root.setAttribute("aria-busy","true");
      try{
        const result=await api("/api/compare?"+params(s));
        if(!live(n))return;
        data=result;
        current=savedId;
        paint();
      }catch(e){
        if(!live(n))return;
        if(data){
          paint();
          const old=data.saved.find(x=>x.id===savedId);
          if(old){
            const note=document.createElement("div");
            note.className="notice warn cmp-line";
            note.setAttribute("role","alert");
            note.innerHTML=`<span>未载入「${esc(old.name)}」。${esc(e.message)} 下方仍是上一次的选择。</span><button class="btn small danger">删除此组合</button>`;
            $("button",note).onclick=()=>confirmGroup("delete",savedId);
            root.prepend(note);
          }else toast(e.message,true);
        }
        else{
          root.innerHTML=`<div class="panel cmp-blank"><p role="alert">${esc(e.message)}</p>
            <button class="btn" id="cmp-retry">重试</button> <button class="btn primary" id="cmp-reset">重新选择分组</button></div>`;
          $("#cmp-retry",root).onclick=()=>load(s,savedId);
          $("#cmp-reset",root).onclick=()=>load({},"");
        }
      }finally{
        if(live(n)){root.inert=false;root.removeAttribute("aria-busy");}
      }
    }
    return load(initial);
  }
  return {mount,seed};
})();
