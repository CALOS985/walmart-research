"use strict";
// Selection stays in memory. The server rechecks scope and computes all scores and AI summaries.
globalThis.marketDesk=(()=>{
  const periods=[["7","7 天"],["30","30 天"],["90","90 天"],["180","180 天"],["365","365 天"],["all","全部时间"]];
  const label={低评高排:"低评论高排名",新晋上榜:"新晋上榜",新品增长:"新品增长",连续上升:"连续上升",高价稳位:"高价稳位",改良机会:"改良机会"};
  const tag=t=>label[t]||t;
  const stamp=t=>t?captureDate(t)+" "+captureTime(t):"—";
  const change=v=>v==null?"—":v>0?"↑ "+num(v):v<0?"↓ "+num(-v):"持平";
  const firstView=()=>({days:"30",run_id:"",kind:"",ids:[]});
  let choice=firstView(),filter="",query="",order="score",confidence="",page=1,sequence=0;
  function exportReport(title,sheets){
    try{
      const book=XLSX.utils.book_new();
      for(const {name,rows} of sheets){
        const safe=rows.map(row=>row.map(v=>{
          if(v==null||typeof v==="number"&&!Number.isFinite(v))return null;
          if(typeof v==="number"||typeof v==="boolean")return v;
          // Force every title and ID to a literal Excel string, even when it starts with '='.
          return {t:"s",v:String(v).replace(/[\x00-\x08\x0B\x0C\x0E-\x1F]/g,"").slice(0,32760)};
        }));
        const sheet=XLSX.utils.aoa_to_sheet(safe);
        const width=Math.max(1,...rows.map(row=>row.length));
        sheet["!cols"]=Array.from({length:width},(_,i)=>({wch:Math.min(58,Math.max(14,...rows.slice(0,200).map(r=>String(r[i]??"").replace(/[^\x00-\xff]/g,"XX").length+3)))}));
        XLSX.utils.book_append_sheet(book,sheet,name.slice(0,31));
      }
      XLSX.writeFile(book,title+"-"+captureDate(new Date())+".xlsx",{compression:true});
    }catch(e){toast("报告导出失败，请刷新页面后重试。",true);}
  }
  function ask(source,prompt){
    // Let the originating click finish before the new drawer handles outside clicks.
    const location=view;
    setTimeout(()=>{if(view===location)action(()=>agentDesk.drawer({...source,prompt}));},0);
  }
  function seed(input={}){
    choice={...firstView(),...input,ids:[...(input.ids||[])],days:String(input.days||"30")};
    filter=query=confidence="";order="score";page=1;
  }
  function openGroup(kind,run_id){
    if(!run_id)return;
    seed({kind,run_id,days:"all"});
    setView("opportunities");
  }
  function openCompare(run_id,kind,ids=[],period="all"){
    if(ids.length>5)return toast("对比组合最多 5 件商品，请减少勾选后再试。",true);
    compareDesk.seed({run_id,kind,ids,period});
    setView("compare");
  }
  function trend(points){
    const vals=points.map(p=>p.rank).filter(Number.isFinite);
    if(!vals.length)return "—";
    const min=Math.min(...vals),diff=Math.max(...vals)-min;
    let path="",dots="",prev=false;
    points.forEach((p,i)=>{
      if(!Number.isFinite(p.rank)){prev=false;return;}
      const x=points.length===1?51:4+(94*i/(points.length-1)), y=diff?4+24*(p.rank-min)/diff:16;
      path+=(prev?"L":"M")+x+" "+y;prev=true;
      dots+=`<circle cx="${x}" cy="${y}" r="${i===points.length-1?3:1.8}"><title>${esc(stamp(p.at))} · 第 ${num(p.rank)} 名</title></circle>`;
    });
    return `<svg viewBox="0 0 102 32" class="mk-line" role="img" aria-label="排名走势，越高越靠前，${vals.length} 个有效观测"><path d="${path}"/>${dots}</svg>`;
  }
  function score(row){
    return `<span class="mk-score"><b>${num(row.score)}</b><span class="mk-meter"><i style="width:${Math.min(100,Math.max(0,Number(row.score)))}%"></i></span></span>`;
  }
  function badges(tags){
    return tags.map(t=>`<span class="mk-tag" data-up="${t==="新品增长"||t==="连续上升"}">${esc(tag(t))}</span>`).join("")||'<span class="mk-note">暂无信号</span>';
  }
  const kindName=g=>g.kind==="keyword"?"关键词":"TOP100";
  function summarize(data){
    const m=data.market,items=data.items;
    const cards=[
      ["本期商品",num(items.length)+" 件",num(data.samples)+" 次完整快照"],
      ["新晋上榜",num(items.filter(r=>r.is_new).length)+" 件","其中 "+num(items.filter(r=>r.tags.includes("新品增长")).length)+" 件持续上升"],
      ["价格中位数",money(m.median_price),num(m.price_samples)+" 件有价格"],
      ["文字评论中位数",num(m.median_reviews,Number.isInteger(m.median_reviews)?0:1),num(m.review_samples)+" 件有文字评论数"],
      ["头部第一品牌占比",m.top_share==null?"—":num(m.top_share,1)+"%",(m.top_share!=null&&m.top_brand?m.top_brand+" · ":"")+"已识别 "+num(m.brand_samples)+"/"+num(m.top_size)+" 件"]
    ];
    return `<div class="mk-cards">${cards.map(([a,b,c])=>`<div class="panel"><span>${a}</span><strong>${b}</strong><small title="${esc(c)}">${esc(c)}</small></div>`).join("")}</div>
      ${m.issues?.length?`<section class="panel mk-issues"><b>多个商品的共同反馈</b> ${m.issues.map(x=>`<span>${esc(x.label)} · ${num(x.items)} 件商品 / ${num(x.count)} 条</span>`).join("")}</section>`:""}`;
  }
  function rules(data){
    modal("机会评分与统计口径","满分 100 分。仅用于安排调研优先级，不能推断真实销量或成功概率。",`<div class="mk-rules">
      <h3>样本与比较范围</h3><p>${esc(data.group?.label)} · ${num(data.samples)} 次快照。所有时间均为北京时间。</p>
      <p>价格和文字评论中位数只统计有值的商品。第一品牌占比按头部样本中能识别品牌的商品件数计算，不能等同于市场份额。</p>
      <p>新晋上榜表示在所选样本内首次出现，不代表实际上市时间。排名数字越小越靠前。空白观测不计为零。</p>
      <h3>评分依据</h3>${[...data.rules,...data.notes].map(x=>`<p>${esc(x)}</p>`).join("")}
      </div>`);
  }
  function report(data,rows){
    const m=data.market;
    exportReport("选品机会报告",[
      {name:"选品清单",rows:[["Item ID","商品名称","品牌","机会评分","可信度","信号",data.rank_label,"较上次上升名次","价格 USD","评分","文字评论","首次观测（北京时间）","首次排名","出现次数","连续上升次数"],
        ...rows.map(r=>[String(r.item_id),r.name,r.brand,r.score,r.confidence,r.tags.map(tag).join("、"),r.rank,r.rank_delta,r.price,r.rating,r.review_count,stamp(r.first_at),r.first_rank,r.samples,r.streak])]},
      {name:"评分依据",rows:[["Item ID","维度","得分","满分","说明"],...rows.flatMap(r=>r.factors.map(f=>[String(r.item_id),f.label,f.points,f.max,f.reason]))]},
      {name:"历史趋势",rows:[["Item ID","采集时间（北京时间）",data.rank_label,"价格 USD","文字评论"],...rows.flatMap(r=>r.trend.map(p=>[String(r.item_id),stamp(p.at),p.rank,p.price,p.review_count]))]},
      {name:"样本与口径",rows:[["来源",data.group.label],["本期快照",stamp(data.group.at)],["查看周期",periods.find(([v])=>v===choice.days)?.[1]],["快照数",data.samples],
        ["价格中位数 USD",m.median_price],["文字评论中位数",m.median_reviews],["头部第一品牌占比 %",m.top_share],["第一品牌",m.top_brand],["说明","机会评分仅表示调研优先级。首次观测不代表上架日期。"],...[...data.rules,...data.notes].map(x=>["口径",x])]}
    ]);
  }
  async function mount(host){
    const seq=++sequence;
    const alive=()=>host.isConnected&&seq===sequence;
    const box=s=>host.querySelector(s);
    host.className="mk-desk";
    host.innerHTML='<div class="panel mk-empty" role="status">正在比对本账号已保存的快照…</div>';
    const request=new URLSearchParams({days:choice.days});
    if(choice.kind)request.set("kind",choice.kind);
    if(choice.run_id)request.set("run_id",choice.run_id);
    let data;
    try{data=await api("/api/opportunities?"+request);}
    catch(err){
      if(!alive())return;
      host.innerHTML=`<section class="panel mk-empty"><h2>暂时无法查看选品数据</h2><p>${esc(err.message)}</p><button class="btn" id="mk-reset">重新选择分组</button> <button class="btn" id="mk-retry">重试</button></section>`;
      box("#mk-reset").onclick=()=>{seed();mount(host);};box("#mk-retry").onclick=()=>mount(host);
      return;
    }
    if(!alive())return;
    const g=data.group,items=data.items||[];
    if(!data.groups?.length){
      host.innerHTML=`<section class="panel mk-empty"><h2>从第一份完整快照开始</h2><p>采集关键词或 TOP100 榜单后，即可在此查看机会评分。多次采集同一分组可跟踪新晋商品的增长。</p>
        <button class="btn primary" data-view-link="overview">去采集关键词</button> <button class="btn" data-view-link="top100">查看 TOP100</button></section>`;
      for(const b of $$("[data-view-link]",host))b.onclick=()=>setView(b.dataset.viewLink);
      return;
    }
    if(g){choice.run_id=g.run_id;choice.kind=g.kind;}
    choice.ids=choice.ids.filter(id=>items.some(r=>r.item_id===id)).slice(0,5);
    const byId=new Map(items.map(row=>[row.item_id,row]));
    let visible=[];
    const opts=["keyword","top100"].map(k=>{
      const groups=data.groups.filter(r=>r.kind===k);
      if(!groups.length)return "";
      return `<optgroup label="${kindName(groups[0])}">${groups.map(row=>`<option value="${esc(row.run_id)}" ${choice.run_id===row.run_id?"selected":""}>${esc(row.label)}</option>`).join("")}</optgroup>`;
    }).join("");
    host.innerHTML=`<section class="panel mk-controls">
      <label><span>调研分组</span><select class="input" id="mk-group">${opts}</select></label>
      <label><span>时间范围</span><select class="input" id="mk-days">${periods.map(([v,t])=>`<option value="${v}" ${choice.days===v?"selected":""}>${v==="all"?"":"近 " }${t}</option>`).join("")}</select></label>
      <button class="btn" id="mk-refresh">刷新</button><button class="btn" id="mk-rules">评分说明</button>
      <button class="btn" id="mk-export" disabled>↓ 导出 Excel</button>
      </section>
      ${g&&items.length?summarize(data):""}
      <section class="panel mk-list">
      <div class="mk-title"><div><h2>选品机会</h2><p>${g?kindName(g)+" · "+esc(stamp(g.at))+" 北京时间 · ":""}${num(data.samples)} 次快照 · 首次观测不代表实际上市时间</p></div>
      ${items.length?`<div class="mk-ops"><button id="mk-compare" class="btn" disabled>竞品对比</button><button id="mk-ai" class="btn primary">✧ AI 分析</button></div>`:""}</div>
      ${data.notes.length?`<div class="mk-alert">${data.notes.map(esc).join(" ")}</div>`:""}
      ${items.length?`<div class="mk-filter">
        <div id="mk-chips"></div>
        <div class="mk-lineup"><input type="search" class="input" id="mk-search" placeholder="搜索名称、品牌或 Item ID" aria-label="搜索选品商品">
        <select class="input" id="mk-confidence" aria-label="筛选可信度"><option value="">全部可信度</option><option value="高">高可信度</option><option value="中">中可信度</option><option value="低">低可信度</option></select>
        <select class="input" id="mk-sort" aria-label="排序方式"><option value="score">机会评分优先</option><option value="rank">排名靠前优先</option><option value="rank_delta">排名上升优先</option><option value="first_at">首次出现时间倒序</option><option value="review_count">评论量从少到多</option></select>
        <span id="mk-count" aria-live="polite"></span><button class="row-action" id="mk-clear">清空勾选</button></div>
      </div><div id="mk-content"></div>`:`<div class="mk-empty"><h2>本期没有可分析的完整快照</h2><p>可尝试其他分组或扩大时间范围。</p><button class="btn" id="mk-all">查看全部时间</button></div>`}
      </section>`;
    const reload=changes=>{seed({...choice,ids:[],...changes});mount(host);};
    box("#mk-group").onchange=e=>{
      const row=data.groups.find(g=>g.run_id===e.target.value);
      if(row)reload({kind:row.kind,run_id:row.run_id});
    };
    box("#mk-days").onchange=e=>reload({days:e.target.value});
    box("#mk-refresh").onclick=()=>mount(host);
    box("#mk-rules").onclick=()=>rules(data);
    if(!items.length){box("#mk-all").onclick=()=>reload({days:"all"});return;}
    const useAI=ids=>ask({kind:"opportunities",id:"current",selection:{kind:g.kind,run_id:g.run_id,days:choice.days,ids}},
      "基于选品评分的分项依据、样本量、首次出现和排名趋势，列出值得优先验证的商品与风险，说明下一步需要补采哪些数据。区分首次观测和实际新品，不推断销量。");
    box("#mk-ai").onclick=()=>useAI(choice.ids.length?[...choice.ids]:visible.slice(0,5).map(x=>x.item_id));
    box("#mk-compare").onclick=()=>openCompare(g.run_id,g.kind,[...choice.ids],choice.days==="all"?"all":choice.days+"d");
    box("#mk-export").onclick=()=>report(data,choice.ids.length?choice.ids.map(id=>byId.get(id)):visible);
    box("#mk-clear").onclick=()=>{choice.ids=[];refresh();};
    const search=box("#mk-search"),sort=box("#mk-sort"),conf=box("#mk-confidence");
    search.value=query;sort.value=order;conf.value=confidence;
    search.oninput=()=>{query=search.value;page=1;refresh();};
    sort.onchange=()=>{order=sort.value;page=1;refresh();};
    conf.onchange=()=>{confidence=conf.value;page=1;refresh();};
    const signals=[...new Set([...Object.keys(label),...items.flatMap(r=>r.tags)])];
    function buttons(){
      const n=choice.ids.length;
      const hidden=n-visible.filter(r=>choice.ids.includes(r.item_id)).length;
      box("#mk-count").textContent=`${visible.length} 件 · 已选 ${n}/5`+(hidden?`（含筛选外 ${hidden} 件）`:"");
      box("#mk-clear").hidden=!n;
      box("#mk-export").disabled=!(n||visible.length);
      box("#mk-export").textContent=n?`↓ 导出所选（${n}）`:"↓ 导出 Excel";
      box("#mk-ai").disabled=!(n||visible.length);
      box("#mk-ai").textContent=n?`✧ AI 分析（${n}）`:"✧ AI 分析前 "+Math.min(5,visible.length)+" 件";
      box("#mk-compare").disabled=n<2;
      box("#mk-compare").textContent=n?"竞品对比（"+n+"）":"勾选 2–5 件对比";
      for(const b of $$("[data-mk-id]",host)){
        b.checked=choice.ids.includes(b.dataset.mkId);
        b.disabled=n===5&&!b.checked;
      }
    }
    function refresh(){
      const q=query.trim().toLowerCase();
      const pool=items.filter(row=>(!confidence||confidence===row.confidence)&&(!q||[row.name,row.brand,row.item_id].join(" ").toLowerCase().includes(q)));
      box("#mk-chips").innerHTML=["",...signals].map(t=>{
        const n=t?pool.filter(r=>r.tags.includes(t)).length:pool.length;
        return `<button type="button" data-mk-tag="${esc(t)}" aria-pressed="${filter===t}">${esc(tag(t)||"全部商品")} <b>${n}</b></button>`;
      }).join("");
      visible=pool.filter(r=>!filter||r.tags.includes(filter)).sort((a,b)=>{
        const va=a[order],vb=b[order];
        if(va==null||vb==null)return (va==null)-(vb==null);
        if(order==="first_at")return Date.parse(vb)-Date.parse(va);
        return (["rank","review_count"].includes(order)?va-vb:vb-va)||a.rank-b.rank;
      });
      const total=Math.max(1,Math.ceil(visible.length/20));
      page=Math.max(1,Math.min(total,page));
      box("#mk-content").innerHTML=visible.length?`<div class="table-scroll"><table class="data-table mk-table"><thead><tr><th>对比</th><th>商品</th><th>机会评分</th><th>机会信号</th><th>${esc(data.rank_label)}</th><th>较上次</th><th>价格</th><th>文字评论</th><th>排名趋势</th><th>操作</th></tr></thead>
        <tbody>${visible.slice((page-1)*20,page*20).map(r=>`<tr>
          <td><input type="checkbox" class="checkbox" data-mk-id="${esc(r.item_id)}" aria-label="勾选 ${esc(r.item_id)}"></td>
          <td><button class="mk-product" data-mk-detail="${esc(r.item_id)}">${image(r)}<span><b>${esc(r.name||r.item_id)}</b><small>${esc([r.brand,r.item_id].filter(Boolean).join(" · "))}</small></span></button></td>
          <td><button class="mk-score-btn" data-mk-detail="${esc(r.item_id)}" aria-label="查看 ${esc(r.item_id)} 评分依据">${score(r)}<small>${esc(r.confidence)}可信度 · ${num(r.samples)} 次</small></button></td>
          <td><div class="mk-tags">${badges(r.tags)}</div></td><td>${num(r.rank)}</td>
          <td class="${r.rank_delta>0?"mk-up":r.rank_delta<0?"mk-down":""}">${change(r.rank_delta)}</td>
          <td>${money(r.price)}</td><td>${num(r.review_count)}</td>
          <td>${trend(r.trend)}</td><td><button class="row-action" data-mk-detail="${esc(r.item_id)}">查看依据</button>${watchDesk.star(r.item_id,r.name,g.site_host)}</td>
        </tr>`).join("")}</tbody></table></div>
        <div class="table-foot"><span>评分用于安排调研优先级。缺失值留空，排名越小越靠前。</span>
        <span><button class="row-action" data-mk-page="-1" ${page===1?"disabled":""}>上一页</button> ${page} / ${total} <button class="row-action" data-mk-page="1" ${page===total?"disabled":""}>下一页</button></span></div>`:`<div class="mk-empty"><h3>没有符合筛选条件的商品</h3><button id="mk-reset-filter" class="btn">重置筛选</button></div>`;
      const headings=$$("th",box("#mk-content")).map(h=>h.textContent);
      for(const row of $$(".mk-table tbody tr",host)){
        for(const i of [4,5,6,7])row.cells[i].dataset.label=headings[i];
      }
      buttons();
    }
    box("#mk-content").onchange=e=>{
      const b=e.target;if(!b.dataset.mkId)return;
      if(b.checked&&choice.ids.length<5)choice.ids.push(b.dataset.mkId);
      else choice.ids=choice.ids.filter(id=>id!==b.dataset.mkId);
      buttons();
    };
    host.onclick=e=>{
      const b=e.target.closest("button");if(!b)return;
      if(b.dataset.mkTag!==undefined){filter=b.dataset.mkTag;page=1;refresh();return;}
      if(b.id==="mk-reset-filter"){filter=query=confidence=search.value=conf.value="";page=1;refresh();return;}
      if(b.dataset.mkPage){page+=Number(b.dataset.mkPage);refresh();box("#mk-chips").scrollIntoView({block:"center"});return;}
      const r=byId.get(b.dataset.mkDetail);if(!r)return;
      modal("评分依据 · "+num(r.score)+" / 100",r.name||r.item_id,`<div class="mk-detail">
        <div class="mk-tags">${badges(r.tags)}</div>
        <p>${esc(r.item_id)} · ${esc(r.confidence)}可信度 · 在 ${num(data.samples)} 次快照中出现 ${num(r.samples)} 次</p>
        ${r.factors.map(f=>`<div class="mk-factor"><strong>${esc(f.label)}</strong><b>${num(f.points)} / ${num(f.max)}</b><p>${esc(f.reason)}</p></div>`).join("")}
        ${r.issues?.length?`<p>评论反馈 · ${r.issues.map(x=>esc(x.label)+" "+num(x.count)+" 条").join("、")}</p>`:""}
        <h3>入榜与增长</h3><p>样本内首次出现于 ${esc(stamp(r.first_at))}，第 ${num(r.first_rank)} 名。连续上升 ${num(r.streak)} 次。首次出现不代表实际上市。</p>
        <div class="table-scroll"><table class="data-table"><thead><tr><th>北京时间</th><th>${esc(data.rank_label)}</th><th>价格</th><th>文字评论</th></tr></thead>
        <tbody>${[...r.trend].reverse().map(p=>`<tr><td>${esc(stamp(p.at))}</td><td>${num(p.rank)}</td><td>${money(p.price)}</td><td>${num(p.review_count)}</td></tr>`).join("")}</tbody></table></div>
        <div class="mk-ops"><a class="btn" id="mk-track" href="${dashboardRoutes.path("product",r.item_id)}">产品追踪 ↗</a>
        <button class="btn primary" id="mk-detail-ai">✧ AI 分析此商品</button></div></div>`);
      bindRouteLink($("#mk-track"));
      $("#mk-detail-ai").onclick=()=>{$("#modal").close();useAI([r.item_id]);};
    };
    refresh();
  }
  return {mount,seed,ask,openGroup,openCompare,exportReport};
})();
