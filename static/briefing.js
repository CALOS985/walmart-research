"use strict";
// This view only reads the account's saved observations. The user explicitly
// chooses whether to preview a brief with the assistant or subscribe by email.
globalThis.briefingDesk=(()=>{
  const kinds={
    rank:{name:"自然排名",label:"自家商品跌出前",field:"rank_limit",unit:"名",default:10},
    price:{name:"竞品降价",label:"竞品降价达到",field:"price_drop",unit:"%",default:10},
    stock:{name:"库存下降",label:"关注商品库存参考降幅达到",field:"stock_drop",unit:"%",default:20},
    voc:{name:"近期差评",label:"近 30 天差评率达到",field:"bad_rate",unit:"%",default:30},
    opportunity:{name:"低评高排",label:"自然排名进入前",field:"high_rank",unit:"名",default:10}
  };
  const tabs={all:"全部",unread:"未读",risk:"风险",opportunity:"机会",read:"已读"};
  const glyphs={
    rank:"M3 6l6 6 4-4 8 9m-7 0h7v-7",
    price:"M3 4h9l9 9-8 8-10-10z M8 8h.1",
    stock:"M3 7l9-5 9 5v10l-9 5-9-5z M3 7l9 5 9-5 M12 12v10 M8 4.4l9 5",
    voc:"M3 4h18v13H9l-5 4v-4H3z M7 9h10 M7 12h6",
    opportunity:"M12 2l2.4 7.6L22 12l-7.6 2.4L12 22l-2.4-7.6L2 12l7.6-2.4z",
    mail:"M3 5h18v14H3z M3 6l9 7 9-7",
    settings:"M3 6h5m4 0h9M3 12h10m4 0h4M3 18h3m4 0h11 M8 4h4v4H8z M13 10h4v4h-4z M6 16h4v4H6z",
    refresh:"M20 11a8 8 0 1 0-2 7 M20 4v7h-7",
    left:"M15 5l-7 7 7 7",right:"M9 5l7 7-7 7",
    download:"M12 3v12 M7 10l5 5 5-5 M4 16v5h16v-5"
  };
  const icon=name=>`<svg class="bf-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${glyphs[name]}"/></svg>`;
  const shift=(end,days)=>new Date(Date.parse(end+"T00:00:00Z")+days*86400000).toISOString().slice(0,10);
  const stamp=v=>v?captureDate(v)+" "+captureTime(v):"—";
  const range=d=>d.days===7?d.start_date+" 至 "+d.end_date:d.end_date;
  const city=e=>[siteName(e.site_host),e.keyword,e.zip_code?(e.zip_code==="unknown"?"邮编未知":"邮编 "+e.zip_code):"",e.group].filter(Boolean).join(" · ");
  const measure=(e,v)=>v==null?"—":e.type==="price"?money(v):e.type==="voc"?num(v,1)+"%":e.type==="stock"?num(v):"#"+num(v);
  const scope=d=>d.rules.group?"关注组 · "+d.rules.group:"全部分组";
  const bullets=r=>({
    rank:"自家跌出前 "+num(r.rank_limit)+" 名",
    price:"竞品降价 ≥ "+num(r.price_drop)+"%",
    stock:"关注商品库存下降 ≥ "+num(r.stock_drop)+"%",
    voc:"近 30 天差评率 ≥ "+num(r.bad_rate)+"%",
    opportunity:"前 "+num(r.high_rank)+" 名且评论 ≤ "+num(r.low_reviews)+" 条"
  });
  let days=1,end="",tab="all",type="",query="",page=1,version=0;
  function seed(input={}){
    days=Number(input.days)===7?7:1;end=input.end_date||"";
    tab=Object.hasOwn(tabs,input.tab)?input.tab:"all";
    type=query="";page=1;
  }
  function editor(data,save){
    const rules=data.rules;
    const fields=Object.entries(kinds).map(([key,r])=>`
      <div class="bf-rule">
        <label><input type="checkbox" class="checkbox" name="enabled" value="${key}" ${rules.enabled.includes(key)?"checked":""}>${r.name}</label>
        <div><label>${r.label}<input aria-label="${r.label}" type="number" name="${r.field}" class="input" value="${Number(rules[r.field])}" step="1" min="1" max="100" required>${r.unit}</label>
        ${key==="opportunity"?`<label>且文字评论数不超过<input aria-label="文字评论数上限" class="input" type="number" min="0" max="100000" name="low_reviews" value="${Number(rules.low_reviews)}" required>条</label>`:""}</div>
      </div>`).join("");
    modal("个性化预警","仅影响当前账号的经营简报和通知。保存后会按新规则重新计算。",`
      <form id="bf-editor">
        <label class="field"><span>监测范围</span><select name="group" class="input">
          <option value="">全部分组</option>
          ${[...new Set([...data.groups,rules.group])].filter(Boolean).map(g=>`<option value="${esc(g)}" ${rules.group===g?"selected":""}>仅关注组 · ${esc(g)}</option>`).join("")}
        </select></label>
        <p class="bf-help">选择分组后，所有规则只看该组的商品。选“全部分组”时，近期差评与低评高排也会检查未关注商品。</p>
        ${fields}
        <p class="bf-help" id="bf-hint"></p>
        <div class="bf-actions"><button type="button" class="row-action" id="bf-default">恢复默认</button>
        <button type="button" class="btn" id="bf-cancel">取消</button><button class="btn primary" type="submit">保存规则</button></div>
      </form>`);
    const form=$("#bf-editor");
    const checks=$$(".bf-rule .checkbox",form);
    const sync=()=>{
      for(const c of checks){
        for(const f of $$("input[type=number]",c.closest(".bf-rule")))f.disabled=!c.checked;
      }
      $("#bf-hint").textContent=checks.some(c=>c.checked)?"库存仅比较同邮编的数据。差评率至少需要 5 条近 30 天评论。":"已取消全部规则，保存后将不再显示通知。";
    };
    sync();
    form.onchange=sync;
    $("#bf-cancel").onclick=()=>$("#modal").close();
    $("#bf-default").onclick=()=>{
      for(const c of checks){
        c.checked=true;
        const r=kinds[c.value];
        form.elements.namedItem(r.field).value=r.default;
      }
      form.elements.low_reviews.value=100;
      form.elements.group.value="";
      sync();
    };
    form.onsubmit=e=>{
      e.preventDefault();
      const result={...rules,enabled:checks.filter(c=>c.checked).map(c=>c.value),group:form.elements.group.value};
      for(const el of $$("input[type=number]",form)){
        if(!el.disabled)result[el.name]=Number(el.value);
      }
      action(()=>save({action:"rules",rules:result},form));
    };
  }
  function evidence(event){
    const e=event,kind=kinds[e.type],hasPrevious=e.before!=null;
    const point=(when,at,v,id)=>`<div><small>${when}</small><strong>${measure(e,v)}</strong><span>${stamp(at)}</span>
      ${id?`<button class="row-action" data-bf-log="${esc(id)}">查看采集记录 ↗</button>`:""}</div>`;
    modal(e.title,e.name||"Item "+e.item_id,`<div class="bf-evidence">
      <div>${esc(city(e))} · Item ${esc(e.item_id)}</div>
      <h3>${kind.name}${e.type==="opportunity"?" · 自然排名":""}${e.type==="stock"?" · 库存参考":""}</h3>
      <div class="bf-compare">
        ${hasPrevious?point("上次",e.previous_at,e.before,e.previous_id):""}
        ${point("本次",e.at,e.after,e.run_id)}
      </div>
      <p>${esc(e.detail)}</p>
      <p class="bf-help">时间均为北京时间。${e.type==="stock"?"库存参考可能受配送地和限购影响，变化量不能用于推算销量。":e.type==="voc"?"请结合样本量和评论原文判断。":e.type==="opportunity"?"低评指文字评论数量较少，商品星级需另行核实。":""}</p>
      <div class="bf-actions"><button class="btn" id="bf-back">返回简报</button>
      <button class="btn primary" id="bf-source">${e.report_id?"查看原始评论":"查看产品趋势"} →</button></div>
    </div>`);
    for(const b of $$("[data-bf-log]"))b.onclick=()=>action(()=>showLog(b.dataset.bfLog));
    $("#bf-back").onclick=()=>$("#modal").close();
    $("#bf-source").onclick=()=>{
      if(e.report_id){vocView.choose(e.report_id);setView("voc");return;}
      if(e.keyword_id){
        kid=e.keyword_id;
        resetHistory(e.scope||"");
        if(e.scope?.endsWith("|unknown"))historySnapshot=e.run_id;
        period="all";
      }
      metric=({stock:"order_limit",price:"price"})[e.type]||"rank";
      setView("product",e.item_id);
    };
  }
  function download(data){
    const {metrics:m,rules:r}=data;
    marketDesk.exportReport("经营"+(data.days===7?"周报":"日报")+"-"+data.end_date,[
      {name:"本期概览",rows:[["日期",range(data)],["范围",scope(data)],["关键词",m.keywords],["完整快照",m.samples],["关注商品",m.watched],["评论报告",m.reports],["风险",m.risk],["机会",m.opportunity],
        ...Object.entries(bullets(r)).map(([k,v])=>[kinds[k].name,r.enabled.includes(k)?v:"关闭"]),...data.notes.map(v=>["提示",v])]},
      {name:"通知明细",rows:[["类型","状态","信号","商品","Item ID","触发条件","详情","来源","上次（北京时间）","上次数值","本次（北京时间）","本次数值"],
        ...data.events.map(e=>[e.level==="risk"?"风险":"机会",e.read?"已读":"未读",kinds[e.type].name,e.name,String(e.item_id),e.title,e.detail,city(e),stamp(e.previous_at),measure(e,e.before),stamp(e.at),measure(e,e.after)])]}
    ]);
  }
  function overview(d){
    const m=d.metrics,r=d.rules,week=d.days===7;
    const seen=new Set(d.events.map(e=>e.site_host+"|"+e.item_id)).size;
    const heading=!r.enabled.length?"所有预警规则已关闭":d.events.length?`${num(seen)} 件商品值得查看`:m.samples||m.reports?"本期暂无符合规则的变化":"本期暂无可分析的记录";
    const info=`${num(m.keywords)} 个关键词 · ${num(m.samples)} 次完整快照 · ${num(m.watched)} 件关注商品 · ${num(m.reports)} 份评论报告`;
    return `<section class="panel bf-top">
      <div class="bf-period">
        <div class="bf-pills">${[1,7].map(n=>`<button data-bf-days="${n}" aria-pressed="${d.days===n}">${n===1?"日报":"周报"}</button>`).join("")}</div>
        <div class="bf-calendar">
          <button id="bf-prev" class="btn" aria-label="上一${week?"周":"天"}" ${d.end_date==="1970-01-07"?"disabled":""}>${icon("left")}</button>
          <label>${week?"截至":"日期"}<input class="input" id="bf-date" type="date" value="${esc(d.end_date)}" max="${esc(d.today)}" min="1970-01-07" required></label>
          <button id="bf-next" class="btn" aria-label="下一${week?"周":"天"}" ${d.end_date===d.today?"disabled":""}>${icon("right")}</button>
        </div>
        ${d.end_date===d.today?"":'<button class="row-action" id="bf-today">回到今天</button>'}
        <button class="row-action" id="bf-refresh">${icon("refresh")} 刷新</button>
      </div>
      <div class="bf-actions"><button id="bf-rules" class="btn">${icon("settings")}预警设置</button><button id="bf-mail" class="btn">${icon("mail")}邮件订阅</button><button id="bf-export" class="btn">${icon("download")}导出 Excel</button></div>
    </section>
    <section class="panel bf-overview">
      <div class="bf-lead"><span>${esc(range(d))} · 北京时间 · ${esc(scope(d))}</span>
        <h2>${heading}</h2><p>${info}</p>
      </div>
      <div class="bf-stats">${[["risk","风险",m.risk],["opportunity","机会",m.opportunity],["unread","未读",d.unread]].map(([k,label,v])=>`
        <button data-bf-stat="${k}" aria-label="查看${label} ${num(v)} 条"><span>${label}</span><b>${num(v)}</b></button>`).join("")}</div>
      <button class="btn primary" id="bf-ai" ${d.events.length||m.samples||m.reports?"":'disabled title="有快照或报告后可解读"'}>${icon("opportunity")}AI 解读${week?"周报":"日报"}</button>
    </section>`;
  }
  function breakdown(d){
    const total=d.events.length;
    const notices=bullets(d.rules);
    return `<aside class="bf-side">
      <section class="panel">
        <div class="bf-head"><h2>预警分布</h2><button class="row-action" id="bf-adjust">调整规则</button></div>
        ${Object.entries(kinds).map(([key,kind])=>{
          const n=d.events.filter(e=>e.type===key).length,enabled=d.rules.enabled.includes(key);
          return `<button class="bf-dist" data-bf-type="${key}" ${enabled?"":"disabled"}>
            <span><b>${kind.name}</b><strong>${enabled?num(n):"已关闭"}</strong></span>
            <span class="bf-meter"><i style="width:${total?100*n/total:0}%"></i></span>
            <small>${notices[key]}</small>
          </button>`;
        }).join("")}
        <button class="row-action" id="bf-watch">管理我的关注 →</button>
      </section>
      <section class="panel bf-method">
        <h2>统计说明</h2>
        <p>简报按已保存的数据和当前规则生成。排名越小越靠前，库存参考的变化不等于销量。</p>
        ${d.notes.map(note=>`<p>${esc(note)}</p>`).join("")}
        <p>点击“AI 解读”可先预览内容，确认并发送后才会调用模型。</p>
      </section>
    </aside>`;
  }
  function article(e,index){
    const risk=e.level==="risk";
    return `<article class="bf-event" data-level="${risk?"risk":"opportunity"}" data-read="${!!e.read}">
      <span class="bf-marker">${icon(e.type)}</span>
      <div class="bf-description">
        <h3><span>${risk?"风险":"机会"}</span>${esc(e.title)}</h3>
        <p>${esc(e.detail)}</p>
        <small><b>${esc(e.name||e.item_id)}</b> · ${esc(e.item_id)} · ${esc(city(e))}</small>
      </div>
      <div class="bf-follow">
        <time datetime="${esc(e.at)}">${date(e.at)} · ${e.read?"已读":"未读"}</time>
        <div><button class="row-action" data-bf-evidence="${index}">查看依据</button><button class="row-action" data-bf-mark="${index}">标为${e.read?"未读":"已读"}</button></div>
      </div>
    </article>`;
  }
  function empty(d){
    if(d.events.length){
      const clear=!query&&!type&&tab==="unread";
      return `<div class="bf-empty"><h3>${clear?"本期通知已全部读完":"没有匹配的通知"}</h3><button class="btn" id="bf-reset">查看全部通知</button></div>`;
    }
    const noData=!d.metrics.samples&&!d.metrics.reports;
    const off=!d.rules.enabled.length;
    return `<div class="bf-empty"><h3>${off?"已暂停所有预警":noData?"从采集关键词或评论开始":"本期没有触发预警"}</h3>
      <p>${off?"重新启用感兴趣的规则，即可查看提醒。":noData?"也可以调整日期，查看之前保存的记录。":"尝试调整日期或规则，或将自家和竞品加入关注。连续保存同一分组的快照后可比较变化。"}</p>
      ${off?'<button id="bf-enable" class="btn">启用规则</button>':'<button class="btn" data-bf-link="overview">查看关键词</button> <button class="btn" data-bf-link="voc">商品评论 VOC</button>'}
      </div>`;
  }
  async function mount(host){
    const seq=++version;
    const alive=()=>host.isConnected&&version===seq;
    const box=s=>host.querySelector(s);
    const reload=params=>{seed(params);mount(host);};
    host.className="bf-desk";
    host.onclick=null;
    host.innerHTML='<section class="panel bf-empty" role="status">正在整理本期快照和评论…</section>';
    let d,busy=false;
    const req=new URLSearchParams({days});
    if(end)req.set("end_date",end);
    try{d=await api("/api/briefing?"+req);}
    catch(err){
      if(!alive())return;
      host.innerHTML=`<section class="panel bf-empty"><h2>暂时无法生成简报</h2><p>${esc(err.message)}</p><button id="bf-retry" class="btn">重试</button> <button id="bf-latest" class="btn">查看今日日报</button></section>`;
      box("#bf-retry").onclick=()=>mount(host);
      box("#bf-latest").onclick=()=>reload();
      return;
    }
    if(!alive())return;
    let filtered=[];
    const selection=()=>({days:d.days,end_date:d.end_date});
    async function save(payload,form){
      if(busy||!alive())return;
      busy=true;
      host.setAttribute("aria-busy","true");
      if(form)$("[type=submit]",form).disabled=true;
      try{
        const result=await api("/api/briefing",{...selection(),...payload});
        if(!alive())return;
        d=result;
        if(form){
          if(form.isConnected)$("#modal").close();
          seed(selection());
        }
        render();
        toast(({read:"已标为已读",unread:"已恢复为未读",read_all:"筛选范围内的通知已标为已读",rules:"预警规则已保存，简报已更新"})[payload.action]);
      }finally{
        busy=false;
        if(alive())host.removeAttribute("aria-busy");
        if(form?.isConnected)$("[type=submit]",form).disabled=false;
      }
    }
    function refresh(){
      const term=query.toLowerCase().trim();
      const match=d.events.filter(e=>(!type||e.type===type)&&(!term||
        [e.title,e.detail,e.keyword,e.name,e.item_id,e.group].join(" ").toLowerCase().includes(term)));
      const inTab=(e,t)=>t==="all"||t==="unread"&&!e.read||t==="read"&&e.read||t===e.level;
      filtered=match.filter(e=>inTab(e,tab));
      const max=Math.max(1,Math.ceil(filtered.length/12));
      page=Math.min(max,Math.max(1,page));
      box("#bf-tabs").innerHTML=Object.entries(tabs).map(([k,label])=>`<button data-bf-tab="${k}" aria-pressed="${tab===k}">${label} <b>${num(match.filter(e=>inTab(e,k)).length)}</b></button>`).join("");
      const unread=filtered.filter(e=>!e.read).length;
      const all=box("#bf-read-all");
      all.disabled=!unread;
      all.textContent=(type||term||tab!=="all"?"筛选结果":"全部")+"标为已读"+(unread?" ("+num(unread)+")":"");
      for(const b of $$("[data-bf-type]",host))b.setAttribute("aria-pressed",String(b.dataset.bfType===type));
      box("#bf-type").value=type;
      box("#bf-content").innerHTML=filtered.length?filtered.slice((page-1)*12,page*12).map((e,i)=>article(e,i+12*(page-1))).join("")+
        (max>1?`<div class="bf-pages"><span>共 ${num(filtered.length)} 条</span><button class="row-action" data-bf-page="-1" ${page===1?"disabled":""}>上一页</button>${page} / ${max}<button class="row-action" data-bf-page="1" ${page===max?"disabled":""}>下一页</button></div>`:""):empty(d);
    }
    function render(){
      globalThis.briefMail?.setUnread(d.today_unread);
      host.innerHTML=overview(d)+`<div class="bf-grid">
        <section class="panel bf-inbox">
          <div class="bf-head"><h2>通知中心</h2><button class="row-action" id="bf-read-all"></button></div>
          <div class="bf-filters">
            <div id="bf-tabs" class="bf-pills"></div>
            <div class="bf-search">
              <select class="input" id="bf-type" aria-label="筛选预警类型"><option value="">全部类型</option>${Object.entries(kinds).map(([k,v])=>`<option value="${k}">${v.name}</option>`).join("")}</select>
              <input class="input" type="search" id="bf-query" value="${esc(query)}" aria-label="搜索商品、关键词或 Item ID" placeholder="搜索通知">
            </div>
          </div>
          <div id="bf-content" aria-live="polite"></div>
        </section>
        ${breakdown(d)}
      </div>`;
      refresh();
      box("#bf-type").onchange=e=>{type=e.target.value;page=1;refresh();};
      box("#bf-query").oninput=e=>{if(!e.isComposing){query=e.target.value;page=1;refresh();}};
      box("#bf-date").onchange=e=>{
        if(busy||!e.target.checkValidity()){e.target.value=d.end_date;return;}
        reload({days,end_date:e.target.value});
      };
    }
    host.onclick=e=>{
      const b=e.target.closest("button");
      if(!b||busy||!alive())return;
      const k=b.dataset;
      if(k.bfLink)return setView(k.bfLink);
      if(k.bfDays)return reload({days:Number(k.bfDays),end_date:d.end_date});
      if(b.id==="bf-refresh")return mount(host);
      if(b.id==="bf-today")return reload({days});
      if(b.id==="bf-prev"||b.id==="bf-next"){
        const next=shift(d.end_date,b.id==="bf-prev"?-days:days);
        return reload({days,end_date:next>d.today?d.today:next<"1970-01-07"?"1970-01-07":next});
      }
      if(b.id==="bf-watch")return setView("product");
      if(["bf-adjust","bf-rules","bf-enable"].includes(b.id))return editor(d,save);
      if(b.id==="bf-mail")return action(()=>briefMail.open());
      if(b.id==="bf-export")return download(d);
      if(b.id==="bf-ai")return marketDesk.ask({kind:"briefing",id:"current",selection:selection()},
        "请按影响程度整理本期经营简报，分别列出优先处理的风险、值得验证的机会和下一步行动。每项给出商品、日期和数据依据，指出待补采的信息。不要从库存变化推算销量。");
      if(b.id==="bf-read-all")return action(()=>save({action:"read_all",ids:filtered.filter(e=>!e.read).map(e=>e.id)}));
      if(k.bfMark!=null){
        const row=filtered[Number(k.bfMark)];
        return action(()=>save({action:row.read?"unread":"read",id:row.id}));
      }
      if(k.bfEvidence!=null)return evidence(filtered[Number(k.bfEvidence)]);
      if(k.bfTab){tab=k.bfTab;page=1;}
      else if(k.bfPage)page+=Number(k.bfPage);
      else if(k.bfType||k.bfStat||b.id==="bf-reset"){
        type=k.bfType&&type!==k.bfType?k.bfType:"";
        tab=k.bfStat||"all";query=box("#bf-query").value="";page=1;
      }else return;
      refresh();
      if(k.bfTab)box(`[data-bf-tab="${tab}"]`).focus({preventScroll:true});
      else box(".bf-inbox").scrollIntoView({block:"start"});
    };
    render();
  }
  return {seed,mount};
})();
