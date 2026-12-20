"use strict";
const $ = (s, root=document) => root.querySelector(s);
const $$ = (s, root=document) => [...root.querySelectorAll(s)];
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const num = (v, digits=0) => v == null ? "—" : Number(v).toLocaleString("en-US",{minimumFractionDigits:digits,maximumFractionDigits:digits});
const money = v => v == null ? "—" : "$"+num(v,2);
const date = v => v ? new Date(v).toLocaleString("zh-CN",{timeZone:"Asia/Shanghai",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hour12:false}) : "—";
const day = v => v ? new Date(v).toLocaleDateString("zh-CN",{timeZone:"Asia/Shanghai",month:"2-digit",day:"2-digit"}) : "—";
const captureDate = v => {
  if (!v) return "—";
  const parts = new Intl.DateTimeFormat("en-CA", {timeZone:"Asia/Shanghai",year:"numeric",month:"2-digit",day:"2-digit"}).formatToParts(new Date(v));
  const part = type => parts.find(p=>p.type===type).value;
  return `${part("year")}-${part("month")}-${part("day")}`;
};
const captureTime = v => v ? new Date(v).toLocaleTimeString("zh-CN",{timeZone:"Asia/Shanghai",hour:"2-digit",minute:"2-digit",hour12:false}) : "";
const colors = ["#00877c","#e19a26","#5278d5","#c96989","#8170c7","#54883e","#b9683c","#287c9b","#ac8b39","#794d87","#b44952","#569787"];
const {english:deskEn, text:deskText}=window.uiLanguage;
const periods = deskEn ? [["3d","3d"],["7d","7d"],["15d","15d"],["1m","1mo"],["3m","3mo"],["6m","6mo"],["12m","12mo"],["all","All time"]] : [["3d","3天"],["7d","7天"],["15d","15天"],["1m","1个月"],["3m","3个月"],["6m","6个月"],["12m","12个月"],["all","全部时间"]];
const labels = deskEn ? {
  overview:"Keyword overview", reports:"Reports", briefing:"Daily briefing", agent:"AI assistant",
  product:"Product tracking", compare:"Compare products", opportunities:"Opportunities", top100:"Top 100 lists",
  voc:"Product reviews", "voc-compare":"Compare reviews", ads:"Ad scenarios", wfs:"WFS fees",
  keywords:"Keywords & plans", jobs:"Collection history", settings:"Collection settings", help:"Help & metrics"
} : {reports:"报告中心",briefing:"经营简报","voc-compare":"多竞品 VOC",compare:"竞品对比",opportunities:"智能选品",agent:"AI 助手",overview:"关键词总览",product:"产品追踪",top100:"TOP100 榜单",voc:"商品评论 VOC",wfs:"WFS 费用计算器",ads:"广告情景测算",keywords:"关键词与定时任务",jobs:"采集记录",settings:"采集设置",help:"使用与统计口径"};
const siteName = host => host === "business.walmart.com" ? deskText("商业站","Business") : deskText("消费者站","Consumer");
const statuses = deskEn ? {
  queued:"Queued", running:"Collecting", waiting:"Action needed", completed:"Complete",
  completed_with_warnings:"Complete with notes", partial:"Partial", failed:"Failed", cancelled:"Cancelled", interrupted:"Interrupted"
} : {queued:"排队中",running:"采集中",waiting:"等待人工操作",completed:"已完成",completed_with_warnings:"完成 · 有提示",partial:"部分数据",failed:"失败",cancelled:"已取消",interrupted:"重启中断"};
const metricLabels = deskEn ? {rank:"Rank",price:"Price",rating:"Rating",review_count:"Reviews",rating_count:"Ratings",order_limit:"Inventory"} : {rank:"排名",price:"价格",rating:"评分星级",review_count:"文字评论数",rating_count:"评分人数",order_limit:"库存参考"};
const countLabel = (value, noun) => num(value)+" "+noun+(value===1?"":"s");
const activeStates = ["queued","running","waiting"];
const initialRoute=dashboardRoutes.read()||{view:"overview",item:""};
let dashboardReady=false;
let state = {keywords:[],runs:[],settings:{}}, view=initialRoute.view, kid=null, period="7d", metric="rank", selected=[], iid=initialRoute.item, dashboard=null, hiddenSeries=new Set(), tableFilter="", tablePage=1, requestSeq=0, lastSignature="", modalRun=null;
let keywordQuery="", keywordSearching=false;
let verificationDetails=null;
let historyScope="", historySnapshot="", historyPage=1;
let preferenceWrite=Promise.resolve();
let taskRequest=0;

// Only floating menus use light dismissal. The preset editor opens a modal
// above the menu and must return to the same list when it closes.
const openDropdown="details[data-dropdown][open]";
function closeDropdown(menu){
  menu.open=false;
  $("summary",menu).focus({preventScroll:true});
}
function dismissOutside(event){
  if(event.target.closest?.("dialog"))return;
  for(const menu of $$(openDropdown)){
    if(!menu.contains(event.target))menu.open=false;
  }
}
function placeDropdown(menu){
  const box=menu.querySelector(":scope > div");
  menu.style.removeProperty("--menu-space");
  menu.style.removeProperty("--menu-shift");
  const trigger=menu.getBoundingClientRect();
  const bounds=box.getBoundingClientRect();
  const above=trigger.top-14, below=innerHeight-trigger.bottom-14;
  const flip=below<bounds.height && above>below;
  menu.toggleAttribute("data-above",flip);
  menu.style.setProperty("--menu-space",Math.max(0,flip?above:below)+"px");
  const shift=Math.max(8-bounds.left,Math.min(0,document.documentElement.clientWidth-8-bounds.right));
  menu.style.setProperty("--menu-shift",shift+"px");
}
document.addEventListener("toggle",event=>{
  if(event.target.matches(openDropdown))placeDropdown(event.target);
},true);
document.addEventListener("focusin",dismissOutside,true);
document.addEventListener("pointerdown",dismissOutside,true);
document.addEventListener("click",event=>{
  const finish=event.target.closest?.("[data-dismiss-dropdown]");
  if(finish)closeDropdown(finish.closest(openDropdown));
  else dismissOutside(event);
},true);
document.addEventListener("keydown",event=>{
  if(event.key!=="Escape"||event.isComposing||event.defaultPrevented||$("dialog[open]"))return;
  const menu=$(openDropdown);
  if(!menu)return;
  event.preventDefault();
  closeDropdown(menu);
});

async function api(path,payload){return extensionAPI(path,payload);}

function toast(text, error=false){const el=$("#toast");el.textContent=text;el.className=error?"error":"";el.hidden=false;clearTimeout(toast.timer);toast.timer=setTimeout(()=>el.hidden=true,6500);}
async function action(fn){
  const content=$("#modal[open] #modal-body")?.firstElementChild;
  try{await fn();}
  catch(e){
    if(content?.isConnected && $("#modal").open){
      let feedback=$("#modal-feedback");
      if(!feedback){
        feedback=document.createElement("div");
        feedback.id="modal-feedback";
        feedback.className="notice warn";
        feedback.setAttribute("role","alert");
        $("#modal-body").append(feedback);
      }
      feedback.textContent=e.message;
      feedback.scrollIntoView({block:"nearest"});
    }else toast(e.message,true);
  }
}
function modal(title,subtitle,body){
  taskRequest++;
  modalRun=null;
  const dialog=$("#modal");
  dialog.setAttribute("aria-labelledby","modal-title");
  $("#modal-title").textContent=title;
  $("#modal-subtitle").textContent=subtitle;
  $("#modal-body").innerHTML=body;
  if(!dialog.open)dialog.showModal();
}
function badge(status){return `<span class="badge ${["partial","completed_with_warnings","waiting","interrupted"].includes(status)?"warn":["failed","cancelled"].includes(status)?"error":""} ${activeStates.includes(status)?"busy":""}">${esc(statuses[status]||status)}</span>`;}
function safeImage(url){
  if(typeof url==="string" && /^\/demo-assets\/[0-9]{1,2}\.svg$/.test(url))return url;
  try{const u=new URL(url);return u.protocol==="https:"&&["i5.walmartimages.com","i5.walmart.com"].includes(u.hostname)?esc(u.href):"";}catch{return "";}
}
function image(p, cls=""){const url=safeImage(p?.image);return url?`<img class="${cls}" src="${url}" alt="${esc(p.name)}" loading="lazy" referrerpolicy="no-referrer">`:"";}
function keywordSearchPanel(){
  return `<section class="panel keyword-search-panel"><form id="keyword-search-form" novalidate><label for="keyword-query">${deskText("搜索关键词","Search keywords")}</label><div class="keyword-search-controls"><input class="input" id="keyword-query" name="keyword" value="${esc(keywordQuery)}" placeholder="${deskText("输入要采集的商品关键词","Enter a product keyword")}" maxlength="200" autocomplete="off" list="keyword-suggestions" aria-describedby="keyword-search-help" ${keywordSearching?"readonly":""}><datalist id="keyword-suggestions">${state.keywords.map(k=>`<option value="${esc(k.keyword)}"></option>`).join("")}</datalist><button class="btn primary" id="keyword-search-submit" type="submit" ${keywordSearching?"disabled":""}>${keywordSearching?deskText("正在提交…","Submitting…"):deskText("采集此关键词","Collect keyword")}</button></div><p id="keyword-search-help">${deskEn?`First 3 pages, ${num(state.settings.delay_seconds)} seconds apart. Existing keywords are reused.`:`自动采集前 3 页，间隔 ${num(state.settings.delay_seconds)} 秒。已有关键词会自动复用。`}</p></form><div id="collector-cooldown" class="notice warn" role="status" hidden></div><div id="keyword-search-status" role="status" hidden></div></section>`;
}
function renderSearchStatus(){
  const cooldown=$("#collector-cooldown"),paused=state.collector?.until;
  if(cooldown){cooldown.hidden=!paused;cooldown.textContent=paused?`Walmart 要求验证或限制访问，后台请求暂停至北京时间 ${date(paused)}。此后可重新搜索；当前不会反复请求验证页。`:"";}
  const el=$("#keyword-search-status");
  if(!el)return;
  const run=state.runs.find(r=>r.source!=="legacy"&&r.keyword_id===kid&&(state.settings.zip_mode==="auto"||r.context_zip===state.settings.zip_code)&&(r.sort||"best_seller")===state.settings.sort);
  el.hidden=!run;
  if(!run)return;
  const active=activeStates.includes(run.status);
  const message=run.status==="waiting"?waitingInfo(run).reason:run.error||(run.progress==="采集完成"?deskText("采集完成","Collection complete"):run.progress)||(active?"采集完成后自动更新排名。":"可在采集记录中查看详情。");
  el.innerHTML=`${badge(runStatus(run))}<span>${esc(run.keyword)} · ${esc(message)}${active&&dashboard?.keyword.id===kid&&dashboard.latest_run?" 下方显示上次采集结果。":""}</span><button class="row-action" id="search-jobs" type="button">${deskText("查看采集记录 →","Collection history →")}</button>`;
  $("#search-jobs").onclick=()=>setView("jobs");
}
function bindKeywordSearch(){
  const form=$("#keyword-search-form");
  if(!form)return;
  $("#keyword-query").oninput=e=>{keywordQuery=e.target.value;browserPrefs.set({keywordQuery});};
  form.onsubmit=e=>{
    e.preventDefault();
    if(keywordSearching)return;
    action(async()=>{
      const word=$("#keyword-query").value.trim();
      if(!word||word.length>200)throw new Error("请输入一个 1–200 字符的搜索关键词");
      keywordQuery=word;keywordSearching=true;requestSeq++;
      $("#keyword-query").readOnly=true;
      const button=$("#keyword-search-submit");button.disabled=true;button.textContent=deskText("正在提交…","Submitting…");
      try{
        const result=await api("/api/search",{keyword:word});
        kid=result.keyword.id;keywordQuery=result.keyword.keyword;resetHistory("");
        await rememberDashboard();
        await refreshState();
        if(view==="overview")await loadDashboard();
        toast(result.message);
      }finally{
        keywordSearching=false;
        const input=$("#keyword-query"),submit=$("#keyword-search-submit");
        if(input)input.readOnly=false;
        if(submit){submit.disabled=false;submit.textContent=deskText("采集此关键词","Collect keyword");}
      }
    });
  };
  renderSearchStatus();
}
function historyLabel(group){
  const sort=group.sort==="best_seller"?"Best Seller":deskText("默认搜索","Best Match");
  return `${siteName(group.site_host)} · ${sort} · ${regionLabel(group.zip_code)}`;
}
function snapshotLabel(instant){
  const time=new Date(instant).toLocaleTimeString("zh-CN",{timeZone:"Asia/Shanghai",hour12:false});
  return `${captureDate(instant)} ${time}`;
}

function historyKeywords(){
  return [...state.keywords,...(state.archived_keywords||[]).map(k=>({...k,historyOnly:true}))];
}

function controls(){
  const d=dashboard;
  const options=d.history_groups.map(group=>`<option value="${esc(group.scope)}" ${historyScope===group.scope?"selected":""}>${esc(historyLabel(group))} · ${deskEn?`${group.in_range} in range / ${group.total} total`:`范围内 ${group.in_range} 次 / 累计 ${group.total} 次`}</option>`).join("");
  const unknown=d.unknown_history;
  const dates=unknown?.snapshots.map(run=>`<option value="${esc(run.id)}" ${run.id===d.latest_run?.id?"selected":""}>${snapshotLabel(run.collected_at)} · ${esc(statuses[run.status]||run.status)}</option>`).join("");
  const snapshotPicker=unknown?.snapshots.length?`<div class="history-snapshots">
      <label for="history-snapshot">${deskText("采集时间（北京时间）","Snapshot (Beijing time)")}</label>
      <select class="input" id="history-snapshot"><option value="" disabled>${deskText("选择本页快照","Choose snapshot")}</option>${dates}</select>
      ${unknown.pages>1?`<div class="history-pagination"><button class="btn small" data-history-page="${unknown.page-1}" ${unknown.page===1?"disabled":""}>上一批</button><span>第 ${unknown.page}/${unknown.pages} 批</span><button class="btn small" data-history-page="${unknown.page+1}" ${unknown.page===unknown.pages?"disabled":""}>下一批</button></div>`:""}
    </div>`:"";
  return `<div class="filter-bar history-filters">
    <label><span class="filter-label">${deskText("查看历史","History")}</span><select class="keyword-select" id="keyword-select" aria-label="${deskText("选择关键词","Choose keyword")}">${historyKeywords().map(k=>`<option value="${k.id}" ${k.id===kid?"selected":""}>${esc(k.keyword)}${k.historyOnly?deskText("（仅历史）"," (archived)"):""}</option>`).join("")}</select></label>
    <label class="history-group"><span class="filter-label">${deskText("历史分组","Group")}</span><select class="input" id="history-scope" aria-label="${deskText("历史分组","Group")}">
      <option value="">${deskText("跟随采集设置","Collection settings")}${historyScope?"":" · "+esc(historyLabel(d.context))}</option>${options}
    </select></label>
    <div class="range" role="group" aria-label="${deskText("时间范围","Date range")}">
      ${periods.map(([v,t])=>`<button data-period="${v}" aria-pressed="${period===v}" class="${period===v?"active":""}">${t}</button>`).join("")}
      ${historyRange.button(period)}
    </div>
    ${snapshotPicker}
  </div>`;
}

function resetHistory(scope){
  historyScope=scope;
  historySnapshot="";
  historyPage=1;
  selected=[];
  hiddenSeries.clear();
  tableFilter="";
  tablePage=1;
}

function rememberDashboard(){
  const preferences={keyword_id:kid,period,scope:historyScope};
  preferenceWrite=preferenceWrite.catch(()=>{}).then(()=>api("/api/dashboard/preferences",preferences));
  return preferenceWrite;
}

async function applyHistoryFilters(){
  await rememberDashboard();
  await loadDashboard();
}

function bindControls(){
  $("#keyword-select").onchange=event=>action(async()=>{
    kid=Number(event.target.value);
    resetHistory("");
    await applyHistoryFilters();
  });
  $("#history-scope").onchange=event=>action(async()=>{
    resetHistory(event.target.value);
    await applyHistoryFilters();
  });
  const changePeriod=next=>action(async()=>{
    const before=period;
    const seq=++requestSeq;
    period=next;
    resetHistory(historyScope);
    try{
      await rememberDashboard();
    }catch(error){
      if(seq===requestSeq)period=dashboard?.period||before;
      throw error;
    }
    if(seq!==requestSeq)return;
    const itemDraft=$("#item-input");
    await loadDashboard();
    if(seq+1!==requestSeq)return;
    if(itemDraft && $("#item-input"))$("#item-input").value=itemDraft.value;
    const current=$("#custom-period");
    if(current && next===period && document.activeElement===document.body){
      (historyRange.parse(next)?current:$('[data-period="'+next+'"]'))?.focus({preventScroll:true});
    }
  });
  $$("[data-period]").forEach(button=>button.onclick=()=>changePeriod(button.dataset.period));
  historyRange.bind(period,changePeriod);
  const picker=$("#history-snapshot");
  if(picker){
    if(![...picker.options].some(option=>option.value===dashboard.latest_run?.id))picker.value="";
    picker.onchange=event=>{
      historyScope=[dashboard.context.site_host,dashboard.context.sort,"unknown"].join("|");
      historySnapshot=event.target.value;
      selected=[];
      hiddenSeries.clear();
      tablePage=1;
      return action(applyHistoryFilters);
    };
  }
  $$("[data-history-page]").forEach(button=>button.onclick=()=>action(async()=>{
    historyPage=Number(button.dataset.historyPage);
    await loadDashboard();
  }));
  $("#history-latest-unknown")?.addEventListener("click",()=>action(async()=>{
    const run=dashboard.unconfirmed_latest;
    resetHistory(run.scope);
    historySnapshot=run.id;
    await applyHistoryFilters();
  }));
}

function historyExport(d){
  const query=new URLSearchParams({keyword_id:kid,period});
  if(d.context.zip_code){
    query.set("scope",[d.context.site_host,d.context.sort,d.context.zip_code].join("|"));
  }
  if(d.context.zip_code==="unknown"&&d.latest_run)query.set("snapshot",d.latest_run.id);
  return "/api/export?"+query;
}
function chartWidth(){return window.innerWidth<=850?Math.max(220,window.innerWidth-112):760;}
function chart(series, key, height=240){
  const isInventory=key==="order_limit";
  if(isInventory)series=series.map(s=>({...s,points:s.inventory_points||[]}));
  const visible = series.filter(s=>!hiddenSeries.has(s.item_id));
  const points = visible.flatMap(s=>s.points.filter(p=>p[key]!=null).map(p=>({time:new Date(p.time).getTime(),value:Number(p[key])})));
  if(!points.length && deskEn)return `<div class="chart-empty"><div>No ${metricLabels[key]} data in this period<br><small>${isInventory?"Refresh inventory in Keyword overview.":"Collect more snapshots to see trends."}</small></div></div>`;
  if(!points.length)return `<div class="chart-empty"><div>该时间段暂无${metricLabels[key]}记录<br><small>${isInventory?"可在关键词总览补采库存参考":"采集后自动形成曲线"}</small></div></div>`;
  const times=isInventory?points.map(p=>p.time):series.flatMap(s=>s.points.map(p=>new Date(p.time).getTime()));
  if(view==="product"&&["rank","price"].includes(key))times.push(...(globalThis.productTimeline?.times()||[]));
  let minT=Math.min(...times),maxT=Math.max(...times);const oneTime=minT===maxT;
  if(oneTime){minT-=43200000;maxT+=43200000;}
  let low=Math.min(...points.map(p=>p.value)),high=Math.max(...points.map(p=>p.value));
  const isRank=key==="rank"||key==="organic_rank";
  if(isRank){low=1;high=Math.max(10,Math.ceil(high/10)*10);}else if(key==="rating"){low=Math.max(0,Math.floor((low-.2)*10)/10);high=Math.min(5,Math.ceil((high+.2)*10)/10);}else{const pad=Math.max((high-low)*.15,high*.05,1);low=Math.max(0,low-pad);high+=pad;}
  if(isInventory){low=Math.floor(low);high=Math.max(low+4,Math.ceil(high));}
  if(high===low)high=low+1;
  const W=chartWidth(),H=height;
  const L=Math.max(W<440?31:44, num(high).length*7+12),R=22,T=12,B=32;
  const x=t=>L+(t-minT)/(maxT-minT)*(W-L-R),y=v=>isRank?T+(v-low)/(high-low)*(H-T-B):H-B-(v-low)/(high-low)*(H-T-B);
  let svg=`<svg data-chart-key="${key}" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(metricLabels[key]||key)}${deskText("趋势图"," trend")}">`;
  for(let i=0;i<5;i++){const v=low+(high-low)*i/4, yy=y(v);let label=isRank||isInventory||key.endsWith("count")?num(v):key==="price"?"$"+num(v,Math.abs(high-low)<20?1:0):num(v,1);svg+=`<line class="gridline" x1="${L}" y1="${yy}" x2="${W-R}" y2="${yy}"/><text x="${L-10}" y="${yy+4}" text-anchor="end">${label}</text>`;}
  const intraday=!oneTime&&day(minT)===day(maxT);
  let lastTick="";
  const divisions=W<350?2:4;
  for(let i=0;i<(oneTime?1:divisions+1);i++){
    const t=oneTime?(minT+maxT)/2:minT+(maxT-minT)*i/divisions;
    const label=intraday?captureTime(t):day(t);
    if(label!==lastTick)svg+=`<text x="${x(t)}" y="${H-8}" text-anchor="middle">${label}</text>`;
    lastTick=label;
  }
  for(const s of visible){const color=colors[series.indexOf(s)%colors.length];let path="",pen=false;
    for(const p of s.points){if(p[key]==null){if(p.state!=="unknown")pen=false;continue;}const xx=x(new Date(p.time).getTime()),yy=y(Number(p[key]));path+=`${pen?" L":" M"}${xx.toFixed(2)},${yy.toFixed(2)}`;pen=true;}
    svg+=`<g class="plot-series"><path d="${path}" fill="none" stroke="${color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>`;
    for(const p of s.points.filter(p=>p[key]!=null)){
      const value=key==="price"?money(p[key]):num(p[key],key==="rating"?1:0);
      const inventorySource={product:deskText("商品页","Product page"),search:deskText("搜索页","Search page")}[p.source];
      const postal=p.zip_code?`${deskText("邮编 ","ZIP ")}${p.zip_code}`:deskText("邮编未知","Unknown ZIP");
      const title=isInventory?[s.name||s.item_id,snapshotLabel(p.time),`${value}${deskText(" 件"," units")}`,postal,inventorySource].filter(Boolean).join(" · "):
        `${s.item_id} · ${snapshotLabel(p.time)} · ${value}${isRank?deskText(" 名",""):""} · ${postal}${p.search_complete?"":deskText(" · 部分快照"," · Partial snapshot")}`;
      svg+=`<circle class="dot" cx="${x(new Date(p.time).getTime())}" cy="${y(Number(p[key]))}" r="${oneTime?5:3.5}" fill="${color}" tabindex="0" aria-label="${esc(title)}"><title>${esc(title)}</title></circle>`;
    }
    svg+="</g>";
  }
  if(view==="product")svg+=globalThis.productTimeline?.markers(key,minT,maxT,x,H)||"";
  return svg+"</svg>";
}
function inventoryChange(points){
  if(points.length<2)return "";
  const [previous,latest]=points.slice(-2);
  const delta=latest.order_limit-previous.order_limit;
  const crossPostal=previous.zip_code&&latest.zip_code&&previous.zip_code!==latest.zip_code;
  const reading=p=>`${num(p.order_limit)}${deskText(" 件"," units")} · ${p.zip_code?`${deskText("邮编 ","ZIP ")}${p.zip_code}`:deskText("邮编未知","Unknown ZIP")} · ${snapshotLabel(p.time)}`;
  return `<small class="inventory-delta" title="${esc(`${reading(previous)} → ${reading(latest)}`)}">${deskText("较上次 ","Change ")}${delta>0?"+":""}${num(delta)}${deskText(" 件"," units")}${crossPostal?deskText(" · 跨邮编"," · ZIP changed"):""}</small>`;
}
function legend(series){return series.map((s,i)=>`<button data-legend="${esc(s.item_id)}" aria-pressed="${!hiddenSeries.has(s.item_id)}" class="${hiddenSeries.has(s.item_id)?"disabled":""}" title="${esc(s.name)}"><i style="background:${colors[i%colors.length]}"></i><span>${esc(s.name.split(" ").slice(0,2).join(" "))} · ${esc(s.item_id)}</span>${metric==="order_limit"?inventoryChange(s.inventory_points||[]):""}</button>`).join("");}
function feature(p,inventoryPoints){const latest=inventoryPoints.at(-1);return `<aside class="panel feature-product"><div class="feature-label">${deskText("重点产品 ","Featured product ")}<span class="badge">${p?"#"+p.rank:deskText("等待采集","Pending")}</span></div>${p?`${image(p,"feature-image")}<h3>${esc(p.name)}</h3><a class="item-link" href="${esc(p.url)}" target="_blank" rel="noopener">ITEM ${esc(p.item_id)} ↗</a><div class="feature-metrics"><div><span>${deskText("当前售价","Price")}</span><strong>${money(p.price)}</strong></div><div><span>${deskText("库存参考","Inventory")}</span><strong class="inventory-value">${num(latest?.order_limit??p.order_limit)}</strong>${latest?`<small class="table-date-zone">${latest.zip_code?`${deskText("邮编 ","ZIP ")}${esc(latest.zip_code)}`:deskText("邮编未知","Unknown ZIP")}</small>`:inventoryPostal(p)}${inventoryChange(inventoryPoints)}</div><div><span>${deskText("产品评分","Rating")}</span><strong class="star">${num(p.rating,1)} <small>★</small></strong></div><div><span>${deskText("文字评论数","Reviews")}</span><strong>${num(p.review_count)}</strong><span class="feature-rating-count">${num(p.rating_count)} ${deskText("人评分","ratings")}</span></div></div><div class="feature-footer">${deskText("最早已见评论：","Earliest review · ")}${esc(p.earliest_review||deskText("未采集","Not collected"))}<br>${p.earliest_complete?deskText("已遍历评论分页","All review pages checked"):deskText("评论未采集完整，日期为暂估依据","Incomplete review history. Date is provisional.")}<a class="btn small" id="focus-product" href="${dashboardRoutes.path("product",p.item_id)}">${deskText("查看产品趋势 →","View trends →")}</a></div>`:`<p class="muted">${deskText("完成采集后显示重点产品。","A product will appear after collection.")}</p>`}</aside>`;}
function notices(data){
  const messages=[];
  if(data.unconfirmed_latest){
    const latest=data.unconfirmed_latest;
    messages.push(`<div class="notice warn">最近一次采集（${snapshotLabel(latest.collected_at)}）的配送地区未知。当前显示${esc(regionLabel(data.context.zip_code))}的可比较历史。 <button class="row-action" id="history-latest-unknown">查看这次采集 →</button></div>`);
  }
  if(data.partial_snapshot_count)messages.push(`<div class="notice warn">当前分组有 ${data.partial_snapshot_count} 次部分快照。趋势图会标注已采到的观测点，快照对比使用完整采集。</div>`);
  if(data.latest_run&&!data.latest_run.search_complete){
    messages.push(`<div class="notice warn">当前为部分快照，已采集 ${data.latest_run.page_count}/${data.latest_run.expected_pages} 页。未采集页的排名未知。</div>`);
  }
  if(data.context.zip_code==="unknown"&&data.latest_run){
    messages.push('<div class="notice">当前表格和 CSV 使用所选快照，趋势图汇总当前时间范围内的全部邮编。</div>');
  }else if(!data.snapshot_count){
    const hint=data.saved_snapshot_count?"可切换历史分组或选择「全部时间」。":"完成采集后，历史快照会在这里显示。";
    messages.push(`<div class="notice">当前分组和时间范围内没有快照。${hint}</div>`);
  }
  if(data.history_limited){
    messages.push(`<div class="notice">趋势图显示全部邮编下最近 ${data.history_limit} 次快照。历史数据可按分组导出 CSV。</div>`);
  }
  return messages.join("");
}
function metricEvidence(row, field) {
  const meta=row.snapshot_meta||{};
  const captured=meta.metric_details?.[field];
  if(captured)return [captured.source==="reviews"?"评论页":"商品页",date(captured.observed_at),captured.zip_code?"邮编 "+captured.zip_code:"配送邮编未确认"].join(" · ");
  if(meta["search_"+field]!=null)return ["搜索页",date(row.collected_at),meta.search_zip?"邮编 "+meta.search_zip:"配送邮编未确认"].join(" · ");
  return "";
}
const inventoryStatusText=deskEn?{not_read:"Pending",not_exposed:"Unavailable",read_interrupted:"Interrupted",zip_mismatch:"ZIP mismatch",zip_unknown:"Unknown ZIP",legacy:"Not recorded"}:{not_read:"待补采",not_exposed:"商品页未提供",read_interrupted:"详情读取中断",zip_mismatch:"配送邮编不符",zip_unknown:"配送邮编未确认",legacy:"旧快照未记录"};
function inventoryPostal(row){
  const postal=row.snapshot_meta?.order_limit_zip;
  return row.order_limit!=null&&postal?`<small class="table-date-zone">${deskText("邮编 ","ZIP ")}${esc(postal)}</small>`:"";
}
function inventoryCell(row){
  const meta=row.snapshot_meta||{};
  if(row.order_limit==null)return `<td title="${esc(meta.detail_error)}">${esc(inventoryStatusText[row.order_limit_status]||"—")}</td>`;
  const time=row.order_limit_observed_at;
  const current={time,order_limit:row.order_limit,zip_code:meta.order_limit_zip};
  const source={product:deskText("商品页","Product page"),search:deskText("搜索页","Search page")}[meta.order_limit_source];
  return `<td class="inventory-cell" title="${esc(source)}"><strong>${num(row.order_limit)}</strong>${inventoryPostal(row)}<time class="table-date-zone" datetime="${esc(time)}" title="${deskText("库存采集时间（北京时间）","Inventory checked (Beijing time)")}">${captureDate(time)} ${captureTime(time)}</time>${row.previous_inventory?inventoryChange([row.previous_inventory,current]):""}</td>`;
}
let comparisonFilter="", comparisonRank="rank", comparisonPage=1, comparisonSnapshot, comparisonCollapsed=false;
const comparisonFilters=[
  ["",deskText("全部变化","All changes")],["up",deskText("排名上升","Rank up")],["down",deskText("排名下降","Rank down")],
  ["new",deskText("新进榜","New")],["out",deskText("跌出范围","Dropped out")],["price",deskText("价格变化","Price changes")]
];
const pageSizeChanges=5;

function openProductVoc(itemId, host){
  vocView.prefill(itemId,host);
  setView("voc");
}
function vocLink(id){
  return `<button type="button" class="row-action" data-item-voc="${esc(id)}">${deskText("评论分析 →","Reviews →")}</button>`;
}
function bindVocLinks(container){
  const host=dashboard.context.site_host;
  $$("[data-item-voc]",container).forEach(b=>b.onclick=()=>openProductVoc(b.dataset.itemVoc,host));
}

function rankSparkline(ranks){
  const measured=ranks.filter(v=>v!=null);
  if(!measured.length)return "—";
  const best=Math.min(...measured),worst=Math.max(...measured);
  let path="",dots="";
  // A gap means no observed rank for this item. Never draw through it.
  ranks.forEach((rank,i)=>{
    if(rank==null)return;
    const x=4+80*i/Math.max(1,ranks.length-1);
    const y=best===worst?15:4+22*(rank-best)/(worst-best);
    path+=(ranks[i-1]==null?"M":"L")+x.toFixed(1)+","+y.toFixed(1);
    dots+=`<circle cx="${x}" cy="${y}" r="${i===ranks.length-1?2.8:1.8}"/>`;
  });
  const label=deskEn?`Last ${ranks.length} full snapshots · ${ranks.map(v=>v==null?"Unranked":"#"+num(v)).join(" → ")}`:`最近 ${ranks.length} 次完整快照 · ${ranks.map(v=>v==null?"无排名":"第 "+num(v)+" 名").join(" → ")}`;
  return `<svg class="rank-sparkline" role="img" aria-label="${esc(label)}" viewBox="0 0 88 30">
    <title>${esc(label)}</title><path d="${path}" stroke="currentColor" stroke-width="1.8" fill="none"/>${dots}</svg>`;
}
function priceSummary(row){
  const previous=row.previous_price;
  return `${money(row.price)}${previous==null?"":`<small class="table-date-zone">${deskText("上次 ","Prev. ")}${money(previous)}</small>`}`;
}
function changeRow({row,before,after,movement},products){
  const names={new:deskText("新进榜","New"),out:deskText("跌出范围","Dropped out"),up:deskText("上升","Up"),down:deskText("下降","Down")};
  const delta=movement==="up"||movement==="down"?` ${num(Math.abs(after-before))}${deskText(" 位","")}`:"";
  const ranks=row[comparisonRank+"_history"]||[before,after];
  const product=products?.get(row.item_id);
  return `<tr>
    <td class="comparison-image">${image(row)||'<span class="muted">${deskText("暂无图片","No image")}</span>'}</td>
    <td><div class="product-cell"><div><strong title="${esc(row.name)}">${esc(row.name)}</strong>${row.name===row.item_id?"":`<small>${esc(row.item_id)}</small>`}</div></div></td>
    <td>${num(before)} → <b>${num(after)}</b><small class="table-date-zone change-${movement}">${names[movement]||(!after?deskText("无排名","Unranked"):deskText("持平","Unchanged"))}${delta}</small></td>
    <td>${rankSparkline(ranks)}</td>
    <td>${priceSummary(row)}</td>${products?(product?inventoryCell(product):"<td>—</td>"):""}
    <td>${vocLink(row.item_id)}</td></tr>`;
}
function renderRankComparison(comparison,focusSelector){
  const current=comparison?.current_id;
  if(comparisonSnapshot!==current){
    comparisonSnapshot=current;
    comparisonPage=1;
    comparisonFilter="";
  }
  const container=$("#rank-comparison");
  if(!comparison){
    const hint=dashboard.context.zip_code==="unknown"?deskText("该快照的邮编未知。选择已确认邮编的历史分组可比较排名。","Choose a group with a confirmed ZIP to compare ranks."):deskText("当前分组在所选时间内需要两次页数相同的完整采集。","This group needs two complete snapshots covering the same number of pages.");
    container.innerHTML=`<div class="comparison-empty"><strong>${deskText("暂无可比快照","No comparable snapshots")}</strong><span>${hint}</span></div>`;
    return;
  }
  const changes=comparison.rows.map(row=>{
    const before=row["previous_"+comparisonRank], after=row[comparisonRank];
    const movement=before==null?(after==null?"":"new"):after==null?"out":after<before?"up":after>before?"down":"";
    const priceChange=row.price!=null&&row.previous_price!=null&&row.price!==row.previous_price;
    return {row,before,after,movement,priceChange};
  }).filter(x=>x.movement||x.priceChange);
  const groups=comparisonFilters.map(([value,label])=>({
    value,label,rows:value?changes.filter(x=>value==="price"?x.priceChange:x.movement===value):changes
  }));
  const visible=groups.find(g=>g.value===comparisonFilter).rows;
  const pages=Math.max(1,Math.ceil(visible.length/pageSizeChanges));
  comparisonPage=Math.min(comparisonPage,pages);
  // Never attach prices or inventory from a newer partial run to a complete snapshot.
  const products=current&&current===dashboard.latest_run?.id?new Map(dashboard.products.map(p=>[p.item_id,p])):null;
  const count=comparison.rows[0]?.rank_history?.length||2;
  container.innerHTML=`<div class="panel-head">
    <div><h2>${deskText("最近两次完整快照对比","Last two complete snapshots")}</h2>
      <p>${snapshotLabel(comparison.previous_at)} → ${snapshotLabel(comparison.current_at)} · ${deskText("北京时间","Beijing time")}</p></div>
    <div class="table-tools">
      <select class="input" id="comparison-rank" aria-label="${deskText("排名口径","Rank type")}"><option value="rank">${deskText("展示排名","Display rank")}</option><option value="organic_rank">${deskText("自然排名","Organic rank")}</option></select>
      <button class="row-action" id="comparison-chart">${deskText("竞争趋势 ↓","Trends ↓")}</button>
      <button class="row-action" id="comparison-products">${deskText("全部商品 ↓","All products ↓")}</button>
      <button class="btn small" id="comparison-toggle" aria-controls="comparison-list" aria-expanded="${!comparisonCollapsed}">${comparisonCollapsed?deskText("展开明细","Show details"):deskText("收起明细","Hide details")}</button>
    </div></div>
    <div class="change-filters" role="group" aria-label="${deskText("快照变化摘要","Changes by category")}">
      ${groups.map(g=>`<button type="button" data-change="${g.value}" aria-pressed="${!comparisonCollapsed&&comparisonFilter===g.value}" aria-controls="comparison-list">
        <span>${g.label}</span><b>${num(g.rows.length)}</b></button>`).join("")}
    </div>
    <div id="comparison-list" ${comparisonCollapsed?"hidden":""}>
      <div class="table-scroll"><table class="data-table ${products?"with-inventory":""}"><thead><tr>
        <th scope="col">${deskText("商品主图","Image")}</th><th scope="col">${deskText("商品 / Item ID","Product / Item ID")}</th><th scope="col">${deskText("上次 → 本次","Previous → Current")}</th><th scope="col">${deskText("近 ","Last ")}${count}${deskText(" 次排名"," ranks")}</th>
        <th scope="col">${deskText("价格 / USD","Price / USD")}</th>${products?deskText("<th scope='col'>库存参考</th>","<th scope='col'>Inventory</th>"):""}<th scope="col">${deskText("商品评论","Reviews")}</th>
      </tr></thead>
      <tbody>${visible.slice((comparisonPage-1)*pageSizeChanges,comparisonPage*pageSizeChanges).map(x=>changeRow(x,products)).join("")||`<tr><td colspan="${products?7:6}" class="muted">${deskText("当前筛选下暂无变化。","No changes for this filter.")}</td></tr>`}</tbody></table></div>
      <div class="table-foot"><span>
        <select class="input" id="comparison-filter" aria-label="${deskText("变化筛选","Filter changes")}">${groups.map(g=>`<option value="${g.value}">${g.label}</option>`).join("")}</select>
        <span role="status">${deskEn?countLabel(visible.length,"product"):num(visible.length)+" 件商品"}</span> · ${deskText("排名与价格变化可重叠","Rank and price changes may overlap")}
      </span><span><button class="row-action" id="comparison-prev" ${comparisonPage===1?"disabled":""}>← ${deskText("上一页","Previous")}</button> ${comparisonPage} / ${pages}
      <button class="row-action" id="comparison-next" ${comparisonPage===pages?"disabled":""}>${deskText("下一页","Next")} →</button></span></div>
    </div>`;
  $$(".comparison-image img",container).forEach(img=>{
    const showPlaceholder=()=>{
      const placeholder=document.createElement("span");
      placeholder.className="muted";
      placeholder.textContent=deskText("暂无图片","No image");
      img.replaceWith(placeholder);
    };
    img.addEventListener("error",showPlaceholder,{once:true});
    if(img.complete&&!img.naturalWidth)showPlaceholder();
  });
  $("#comparison-rank").value=comparisonRank;
  $("#comparison-filter").value=comparisonFilter;
  $("#comparison-rank").onchange=event=>{comparisonRank=event.target.value;comparisonPage=1;renderRankComparison(comparison,"#comparison-rank");};
  const applyFilter=value=>{
    comparisonFilter=value;
    comparisonPage=1;
    comparisonCollapsed=false;
    renderRankComparison(comparison,`[data-change="${value}"]`);
    const top=container.getBoundingClientRect().top;
    if(top<0||top>window.innerHeight*.25)container.scrollIntoView({block:"start"});
  };
  $("#comparison-filter").onchange=event=>applyFilter(event.target.value);
  $$("[data-change]",container).forEach(b=>b.onclick=()=>applyFilter(b.dataset.change));
  $("#comparison-prev").onclick=()=>{comparisonPage--;renderRankComparison(comparison,"#comparison-prev");};
  $("#comparison-next").onclick=()=>{comparisonPage++;renderRankComparison(comparison,"#comparison-next");};
  $("#comparison-toggle").onclick=()=>{comparisonCollapsed=!comparisonCollapsed;renderRankComparison(comparison,"#comparison-toggle");};
  $("#comparison-chart").onclick=()=>$(".overview-trend").scrollIntoView();
  $("#comparison-products").onclick=()=>$("#product-table").closest("section").scrollIntoView();
  bindVocLinks(container);
  if(focusSelector)$(focusSelector,container)?.focus({preventScroll:true});
}

function renderToday(today){
  if(!today)return;
  const subtitle=$("#page-subtitle");
  subtitle.textContent=deskEn?`Today · ${countLabel(today.snapshots,"snapshot")} · ${countLabel(today.keywords,"keyword")}${today.partial?" · "+num(today.partial)+" partial":""}`:`今日已保存 ${num(today.snapshots)} 次快照 · 覆盖 ${num(today.keywords)} 个关键词${today.partial?" · 含 "+num(today.partial)+" 次部分快照":""}`;
  subtitle.title=deskEn?`${today.date} · Beijing time · All keywords in this account, before filters`:`北京时间 ${today.date} · 当前账号所有关键词的搜索快照，独立于下方筛选范围`;
}

function renderOverview(){
  renderToday(dashboard.today);
  const d=dashboard,rows=d.products, priced=rows.filter(r=>r.price!=null),avg=priced.length?priced.reduce((a,r)=>a+r.price,0)/priced.length:null;
  const missingInventory=rows.filter(row=>row.order_limit==null).length;
  const inventoryJob=state.runs.find(run=>run.inventory_target===d.latest_run?.id&&activeStates.includes(run.status));
  const last=d.latest_run;
  const focus=rows.find(row=>row.item_id===iid)||rows.find(row=>row.item_id===d.series[0]?.item_id)||rows[0];
  const focusInventory=d.series.find(series=>series.item_id===focus?.item_id)?.inventory_points||[];
  $("#view-content").innerHTML=controls()+notices(d)+`<div class="kpis overview-kpis">
    <div class="kpi"><div class="kpi-label">${deskText("监测产品","Products tracked")}<span aria-hidden="true"><svg viewBox="0 0 24 24"><path d="m3 7 9-5 9 5v10l-9 5-9-5V7Zm0 0 9 5 9-5m-9 5v10M7.5 4.5l9 5"/></svg></span></div><div class="kpi-value">${rows.length}<small>${deskText("个","")}</small></div><div class="kpi-note">${last?`${deskText("最近快照 · ","Latest · ")}${last.page_count}/${last.expected_pages}${deskText(" 页"," pages")}`:deskText("等待首次采集","No snapshots yet")}</div></div>
    <div class="kpi"><div class="kpi-label">${deskText("样本平均价格","Average price")}<span aria-hidden="true"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M15 9c-1-2-6-2-6 1 0 2.8 6 1.2 6 4 0 3-5 3-6 1m3-9v2m0 8v2"/></svg></span></div><div class="kpi-value">${money(avg)}</div><div class="kpi-note">${deskEn?countLabel(priced.length,"priced product"):priced.length+" 个有价格的独立产品"}</div></div>
    <div class="kpi"><div class="kpi-label">${deskText("累计保存次数","Saved snapshots")}<span aria-hidden="true"><svg viewBox="0 0 24 24"><path d="m2 7 10-5 10 5-10 5L2 7zm0 5 10 5 10-5M2 17l10 5 10-5"/></svg></span></div><div class="kpi-value" id="saved-snapshot-count">${d.saved_snapshot_count}<small>${deskText("次","")}</small></div><div class="kpi-note">${deskText("当前趋势 ","In chart ")}<span id="trend-snapshot-count">${d.trend_snapshot_count}</span>${deskText(" 次 · 全部邮编"," · All ZIPs")}</div></div>
    <div class="kpi"><div class="kpi-label">${deskText("当前结果快照","Current snapshot")}<span aria-hidden="true"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg></span></div><div class="kpi-value snapshot-time">${last?date(last.collected_at):"—"}</div><div class="kpi-note ${last?.search_complete?"good":""}">${last?statuses[last.status]:deskText("可导入你保存的网页开始调研","Import a saved page to get started")}</div></div></div>
    <div class="content-grid overview-trend"><section class="panel"><div class="panel-head"><div><h2>${deskText("产品竞争趋势","Product trends")}</h2><p>${metric==="order_limit"?`${d.series.filter(s=>!hiddenSeries.has(s.item_id)).reduce((count,s)=>count+(s.inventory_points?.length||0),0)}${deskText(" 条库存观测"," inventory readings")}`:`${deskEn?countLabel(d.trend_snapshot_count,"observation"):d.trend_snapshot_count+" 次观测"}${d.trend_latest_at?` · ${deskText("趋势末次快照 ","Last snapshot ")}${snapshotLabel(d.trend_latest_at)}`:""}`} · ${deskText("已选 ","Selected ")}${deskEn?countLabel(d.series.length,"product"):d.series.length+" 个产品"} · ${esc(d.keyword.keyword)}</p></div><span class="badge">${metric==="rank"?deskText("排名越小，位置越靠前","Lower rank is better"):metric==="order_limit"?deskText("Walmart 页面可下单量","Orderable quantity"):deskText("按观测值展示","Observed values")}</span></div>
    <div class="metric-tabs">${Object.entries(metricLabels).map(([v,t])=>`<button type="button" data-metric="${v}" aria-pressed="${metric===v}" class="${metric===v?"active":""}">${t}</button>`).join("")}</div>
    <div class="chart" id="main-chart">${chart(d.series,metric)}</div><div class="legend">${legend(d.series)}</div><p class="chart-note">${metric==="order_limit"?deskText("汇总全部邮编的库存记录，按实际读取时间绘制。","Inventory readings across all ZIPs, plotted by observation time."):metric==="rank"?deskText("按主结果区展示顺序累计排名，包含标明的 Sponsored 产品。缺失值留空。","Rank follows the order of search results, including sponsored listings. Missing values are left blank."):deskText("商品页优先；未获取商品页时保留搜索页指标，并在明细注明来源。","Product page data takes priority. Search results fill gaps, with sources shown in the table.")}</p></section>${feature(focus,focusInventory)}</div>
    <section class="panel table-panel"><div class="panel-head"><div><h2>${historySnapshot?deskText("所选快照产品排名","Selected snapshot rankings"):deskText("当前分组最新产品排名","Latest product rankings")}</h2><p>${last?`${snapshotLabel(last.collected_at)} · ${deskText("已采 ","Collected ")}${last.page_count}/${last.expected_pages}${deskText(" 页"," pages")} · ${deskText("库存参考 ","Inventory ")}${rows.length-missingInventory}/${rows.length}${deskText(" 件有值"," available")}`:deskText("等待首次采集","No snapshots yet")}</p></div>
    <div class="table-tools">${rows.length?`<button type="button" class="btn small" id="compare-picked" title="${deskText("带入趋势图中的已选商品","Compare the products selected in the chart")}">${deskText("竞品对比（","Compare (")}${d.series.length}${deskText("）",")")}</button><button class="btn small" id="find-opportunities">${deskText("智能选品","Opportunities")}</button><button type="button" class="btn small" id="inventory-refresh" ${inventoryJob||activeStates.includes(last?.status)?"disabled":""}>${inventoryJob?deskText("正在补采库存参考","Refreshing inventory"):deskText("补采库存参考（","Refresh inventory (")+num(rows.length)+deskText("）",")")}</button><button type="button" class="btn small" id="inventory-refresh-selected" ${inventoryJob||activeStates.includes(last?.status)?"disabled":""}>${deskText("补采已勾选","Refresh selected")}</button>`:""}<input class="search" id="table-search" placeholder="${deskText("搜索名称 / Item ID","Search by name or Item ID")}" value="${esc(tableFilter)}" aria-label="${deskText("搜索产品","Search products")}"><a class="btn small" href="${esc(historyExport(d))}">${deskText("↓ 导出 CSV","↓ Export CSV")}</a></div></div>
    <div id="product-table">${table(rows)}</div></section>`;
  $("#view-content").insertAdjacentHTML("afterbegin",'<section class="panel wd-hub" id="watch-hub"></section>'+keywordSearchPanel());
  watchDesk.mount();
  const comparisonPanel=document.createElement("section");
  comparisonPanel.id="rank-comparison";
  comparisonPanel.className="panel table-panel";
  $(".overview-trend").before(comparisonPanel);
  renderRankComparison(d.comparison);
  bindKeywordSearch();bindControls();bindTable();
  function startInventoryRefresh(event, checkedOnly){
    const button=event.currentTarget;
    button.disabled=true;
    action(async()=>{
      try{
        const selectedItems=new Set(d.series.map(series=>series.item_id));
        const items=checkedOnly?rows.filter(row=>selectedItems.has(row.item_id)).map(row=>row.item_id):null;
        if(checkedOnly&&!items.length)throw Error("请先勾选需要补采的商品。");
        const result=await api("/api/inventory/refresh",{snapshot_id:d.latest_run.id,refresh_existing:true,...(items?{item_ids:items}:{})});
        toast(result.missing?`已加入 ${num(result.missing)} 件商品的库存补采任务`:
          "当前快照没有可补采的商品");
        await refreshState();
        await loadDashboard();
      }finally{
        button.disabled=false;
      }
    });
  }
  $("#compare-picked")?.addEventListener("click",()=>marketDesk.openCompare(last?.id,"keyword",d.series.map(s=>s.item_id)));
  $("#find-opportunities")?.addEventListener("click",()=>marketDesk.openGroup("keyword",last?.id));
  $("#inventory-refresh")?.addEventListener("click",event=>startInventoryRefresh(event,false));
  $("#inventory-refresh-selected")?.addEventListener("click",event=>startInventoryRefresh(event,true));
  $$("[data-metric]").forEach(b=>b.onclick=()=>{metric=b.dataset.metric;renderOverview();});
  bindLegends();
  if($("#focus-product"))bindRouteLink($("#focus-product"));
  $("#table-search").oninput=e=>{tableFilter=e.target.value;tablePage=1;$("#product-table").innerHTML=table(rows);bindTable();};
}
function table(rows){
  let filtered=rows.filter(r=>(r.name+" "+r.item_id).toLowerCase().includes(tableFilter.toLowerCase()));
  filtered=globalThis.savedViews?.filter("overview",filtered)??filtered;
  const pages=Math.max(1,Math.ceil(filtered.length/20));tablePage=Math.min(tablePage,pages);
  const visible=filtered.slice((tablePage-1)*20,tablePage*20);
  const compared=dashboard.comparison;
  const lookup=compared?.current_id&&compared.current_id===dashboard.latest_run?.id?
    new Map(compared.rows.map(r=>[r.item_id,r])):new Map();
  return `<div class="table-scroll"><table class="data-table"><thead><tr><th>${deskText("对比","Compare")}</th><th>${deskText("采集日期","Collected")}<small class="table-date-zone">${deskText("北京时间","Beijing time")}</small></th><th>${deskText("排名","Rank")}</th><th>${deskText("产品","Product")}</th><th>${deskText("价格 / USD","Price / USD")}</th><th title="${deskText("Walmart 页面返回的可下单数量","Quantity available to order on Walmart")}">${deskText("库存参考","Inventory")}</th><th>${deskText("评分","Rating")}</th><th>${deskText("文字评论 / 评分人数","Reviews / Ratings")}</th><th>${deskText("位置","Position")}</th><th>${deskText("指标来源","Source")}</th><th></th></tr></thead><tbody>${visible.map(r=>`<tr>
    <td><input type="checkbox" class="checkbox" data-compare="${r.item_id}" ${dashboard.series.some(s=>s.item_id===r.item_id)?"checked":""} aria-label="${deskText("对比 ","Compare ")}${esc(r.item_id)}"></td>
    <td class="capture-date"><time datetime="${esc(r.collected_at)}" title="${deskText("采集时间（北京时间）","Collected (Beijing time)")}">${captureDate(r.collected_at)}<small>${captureTime(r.collected_at)}</small></time></td>
    <td><span class="rank-number ${r.rank<=3?"top":""}">${r.rank}</span>${lookup.get(r.item_id)?.rank_history?rankSparkline(lookup.get(r.item_id).rank_history):""}</td>
    <td><div class="product-cell">${image(r)}<div><strong title="${esc(r.name)}">${esc(r.name)}</strong><small>${esc(r.item_id)} ${r.sponsored?"· Sponsored":""} ${watchDesk.star(r.item_id,r.name,dashboard.context.site_host)}</small></div></div></td>
    <td class="price" title="${esc(metricEvidence(r,"price"))}">${priceSummary(lookup.get(r.item_id)||{price:r.price})}</td>${inventoryCell(r)}<td class="star" title="${esc(metricEvidence(r,"rating"))}">${r.rating==null?"—":"★ "+num(r.rating,1)}</td>
    <td><span title="${esc(metricEvidence(r,"review_count"))}">${num(r.review_count)}</span> <span class="muted" title="${esc(metricEvidence(r,"rating_count"))}">/ ${num(r.rating_count)}</span></td><td class="muted">P${r.page} · ${r.position}</td>
    <td><span class="badge ${r.price_source==="search"?"warn":""}">${r.price_source==="product"?deskText("商品页价格","Product page"):deskText("搜索页价格","Search results")}</span>${r.snapshot_meta?.detail_status==="zip_mismatch"?'<small class="table-date-zone">详情邮编不符</small>':""}${!r.snapshot_meta?.name?'<small class="table-date-zone">原快照标题未保存</small>':""}</td><td class="product-actions"><a class="row-action" data-detail="${esc(r.item_id)}" href="${dashboardRoutes.path("product",r.item_id)}">${deskText("趋势 ↗","Trends ↗")}</a>${vocLink(r.item_id)}</td>
    </tr>`).join("")||`<tr><td colspan="11" class="muted">${deskText("暂无匹配产品","No matching products")}</td></tr>`}</tbody></table></div><div class="table-foot"><span>${deskText("显示 ","Showing ")}${visible.length} / ${filtered.length}${deskText(" 个产品 · 库存参考为页面可下单量。补采会按当前时间刷新库存参考"," products · Inventory shows the quantity available to order at the time of the last check.")}</span><span><button class="row-action" id="table-prev" ${tablePage===1?"disabled":""}>← ${deskText("上一页","Previous")}</button> &nbsp; ${tablePage} / ${pages} &nbsp; <button class="row-action" id="table-next" ${tablePage===pages?"disabled":""}>${deskText("下一页","Next")} →</button></span></div>`;
}
function bindTable(){
  globalThis.savedViews?.mount("overview",$("#product-table"),()=>{
    tablePage=1;$("#product-table").innerHTML=table(dashboard.products);bindTable();
  },()=>({search:tableFilter}),value=>{$("#table-search").value=tableFilter=value.search;});
  bindVocLinks($("#product-table"));if($("#table-prev"))$("#table-prev").onclick=()=>{tablePage--;$("#product-table").innerHTML=table(dashboard.products);bindTable();};if($("#table-next"))$("#table-next").onclick=()=>{tablePage++;$("#product-table").innerHTML=table(dashboard.products);bindTable();}; $$("[data-compare]").forEach(b=>b.onchange=()=>{selected=dashboard.series.map(s=>s.item_id);if(b.checked&&!selected.includes(b.dataset.compare))selected.push(b.dataset.compare);if(!b.checked)selected=selected.filter(i=>i!==b.dataset.compare);if(selected.length>12){selected.pop();b.checked=false;toast("最多对比 12 个产品");return;}if(!selected.length){b.checked=true;toast("至少保留一个对比产品");return;}action(loadDashboard);});$$("[data-detail]").forEach(bindRouteLink);}
function bindLegends(){$$("[data-legend]").forEach(b=>b.onclick=()=>{const id=b.dataset.legend;hiddenSeries.has(id)?hiddenSeries.delete(id):hiddenSeries.add(id);renderOverview();});}
function renderProduct(){
  globalThis.productTimeline?.reset();
  const d=dashboard||{period},p=d.detail,latest=p?.latest;
  const custom=historyRange.parse(d.period);
  const periodLabel=custom?historyRange.label(custom):periods.find(([key])=>key===d.period)?.[1];
  let html=(dashboard?controls():"")+`<div class="panel panel-padding" style="margin-bottom:20px"><div class="product-search"><input class="input" id="item-input" value="${esc(iid)}" autocomplete="off" spellcheck="false" placeholder="输入 Item ID 或 Walmart 商品链接" aria-label="Item ID 或商品链接"><button class="btn primary" id="item-search">查询产品</button>${iid?'<button class="btn" type="button" id="copy-product-link" title="链接仅包含 Item ID，打开后查看自己账号的数据">复制产品链接</button>':""}</div></div>`;
  if(iid)html+='<section class="panel wd-hub" id="watch-matrix"><div class="wd-empty">正在读取多关键词排名…</div></section>';
  else html+='<section class="panel wd-hub" id="watch-hub"></section>';
  if(!iid){html+=`<div class="panel empty"><div><div class="empty-icon">⌁</div><h2>输入 Item ID 开始追踪</h2><p>也可从关键词总览点击产品的“趋势”。查询后地址栏会显示 Item ID。</p></div></div>`;}
  else if(!p){html+=`<div class="panel empty"><div><div class="empty-icon">⌁</div><h2>还没有这个产品的观测数据</h2><p>采集当前关键词前三页，或导入包含该产品的搜索页和商品页。可以查看已采集产品的全部历史。</p></div></div>`;}
  else{
    html+=`<div class="panel detail-hero">${image(p)}<div><div class="eyebrow">PRODUCT OBSERVATORY</div><h2>${esc(p.name)}</h2><p>ITEM ${esc(p.item_id)} &nbsp; · &nbsp; 关键词 ${esc(d.keyword.keyword)} &nbsp; <a href="${esc(p.url)}" target="_blank" rel="noopener">查看 Walmart 商品 ↗</a></p><button type="button" class="btn small" id="product-voc">评论分析 →</button></div></div>`+notices(d);
    const imported=p.imported_detail;
    if(imported)html+=`<section class="panel panel-padding" style="margin-top:20px"><h3>单独保存的商品页</h3><p>${esc(date(imported.collected_at))} · ${imported.zip_code?`邮编 ${esc(imported.zip_code)}`:"配送地区未知"} · ${esc(imported.reason)}</p><p>商品页价格 ${money(imported.price)} · 库存参考 ${num(imported.order_limit)}</p></section>`;
    const inventoryPoints=d.series.find(s=>s.item_id===iid)?.inventory_points||[];
    const latestInventory=inventoryPoints.at(-1);
    const inventoryDetail=latestInventory?`${snapshotLabel(latestInventory.time)} · ${latestInventory.zip_code?`邮编 ${latestInventory.zip_code}`:"邮编未知"}`:"当前时段暂无库存记录";
    const cards=[
      ["关键词排名",latest?"#"+latest.rank:"—",latest?`第 ${latest.page} 页 · 第 ${latest.position} 个产品`:"当前快照中未观测到"],
      ["当前价格",money(latest?.price),"USD · 页面售价"],
      ["最新库存参考",num(latestInventory?.order_limit),inventoryDetail,"inventory-kpi"],
      ["评分星级",latest?.rating!=null?num(latest.rating,1)+" ★":"—","产品评分，非店铺评分"],
      ["文字评论数",num(latest?.review_count),"评分人数："+num(latest?.rating_count)]
    ];
    html+=`<div class="kpis product-kpis">${cards.map(([title,value,note,cls=""])=>`
      <div class="kpi ${cls}"><div class="kpi-label">${title}</div><div class="kpi-value">${value}</div><div class="kpi-note">${esc(note)}</div>${cls==="inventory-kpi"?inventoryChange(inventoryPoints):""}</div>
    `).join("")}</div>
    <section class="panel pt-history" id="product-timeline" aria-label="商品时间线"></section>
    <section id="product-inventory-chart" class="panel inventory-chart" aria-labelledby="product-inventory-title">
      <div class="panel-head"><div><h2 id="product-inventory-title">库存变化</h2>
        <p>Walmart 页面可下单量 · ${inventoryPoints.length} 次记录 · 全部邮编</p></div>
        <span class="badge">${esc(periodLabel)}</span></div>
      <div class="chart">${chart(d.series,"order_limit",205)}</div>
      <p class="chart-note">按实际读取时间绘制。悬停观测点可查看取值邮编和数值。</p>
    </section>`;
    html+=`<div class="product-charts">${[["rank","关键词排名","排名越小，位置越靠前"],["price","价格走势","USD · 商品页价格优先"],["rating","评分星级","产品平均评分 / 5"],["review_count","评论数量","有文字评论数；评分人数另列"]].map(([key,title,note])=>`<section class="panel"><div class="panel-head"><div><h2>${title}</h2><p>${note}</p></div><span class="badge">${esc(periodLabel)}</span></div><div class="chart">${chart(d.series,key,215)}</div><p class="chart-note">${key==="rank"&&d.series[0]?.points.some(p=>p.state==="outside_top3")?"有完整快照未找到该产品：当次排名记为掉出前三页，曲线留空。":"缺失数据留空，悬停观测点查看数值。"}</p></section>`).join("")}</div>`;
    html+=`<div class="estimate-grid"><div class="panel"><h3>最早已见评论</h3><strong>${esc(p.earliest_review||"—")}</strong><p>${p.earliest_complete?"已遍历当次公开评论分页":"暂未采集完整评论，可能存在更早日期"} · ${p.review_pages}/${p.review_total_pages||"?"} 页</p></div><div class="panel"><h3>估算上架时间 <span class="badge warn">估算</span></h3><strong>${esc(p.estimated_listing||"—")}</strong><p>最早${p.earliest_complete?"":"已见"}评论日期 − ${d.settings.review_lag_days} 天。真实上架日期无法由评论验证。</p></div><div class="panel"><h3>按留评率推算销量 <span class="badge warn">模型值</span></h3><strong>${num(p.estimated_sales)} <small class="mini-label">件</small></strong><p>文字评论数 ÷ ${(d.settings.review_rate*100).toFixed(2)}%。合并变体、激励评论和留评滞后会影响估算。</p></div></div>`;
  }
  $("#view-content").innerHTML=html;
  if(dashboard)bindControls();
  if(iid){
    $(".product-search").insertAdjacentHTML("beforeend",watchDesk.star(iid,p?.name,watchDesk.hostNow(),true));
    watchDesk.matrix($("#watch-matrix"),iid,period);
    if(!$("#product-timeline"))$("#watch-matrix").insertAdjacentHTML("afterend",'<section class="panel pt-history" id="product-timeline" aria-label="商品时间线"></section>');
    globalThis.productTimeline?.mount($("#product-timeline"),iid,watchDesk.hostNow(),d);
  }else watchDesk.mount();
  const copy=$("#copy-product-link");
  if(copy)copy.onclick=async()=>{
    const url=new URL(dashboardRoutes.path("product",iid),location.origin).href;
    try{
      await navigator.clipboard.writeText(url);
      toast("已复制产品链接。打开后仅能查看自己账号的数据。");
    }catch{
      modal("复制产品链接","链接只包含 Item ID。打开后仅能查看自己账号的数据。",
        `<input id="share-product-url" class="input" aria-label="产品链接" readonly value="${esc(url)}">`);
      $("#share-product-url").select();
    }
  };
  const vocButton=$("#product-voc");
  if(vocButton)vocButton.onclick=()=>openProductVoc(p.item_id,d.context.site_host);
  const input=$("#item-input");
  $("#item-search").onclick=()=>action(async()=>{
    const value=input.value.trim();
    const item=value.match(/\/ip\/(?:[^/?]+\/)?(\d+)(?:[/?]|$)/)?.[1]||value;
    if(!/^\d{1,20}$/.test(item)){
      input.focus();
      throw new Error("请输入数字 Item ID 或有效的 Walmart 商品链接");
    }
    setView("product",item);
  });
  input.onkeydown=e=>{if(e.key==="Enter"&&!e.isComposing)$("#item-search").click();};
}
function renderKeywords(){
  $("#view-content").innerHTML=`<section id="local-collection-panel" class="panel panel-padding local-collection-settings"><div class="collector-controls"><strong>本机定时采集</strong><button class="btn" id="local-collection-toggle" type="button" disabled>在此浏览器开启</button><button class="btn" id="local-collection-open" type="button" hidden>打开定时运行页</button></div><p id="local-collection-state" role="status">正在检查采集助手…</p><p>计划使用北京时间。开启时会在当前浏览器保持登录 30 天。请保持 Chrome 或 Edge 运行，错过的计划会在恢复后补采一次。</p></section><div class="settings-layout"><section class="panel panel-padding settings-card"><h2>添加监测关键词</h2><label class="field"><span>每行一个关键词</span><textarea id="keyword-text" placeholder="bed&#10;sofa&#10;Phone case&#10;earphone"></textarea></label><div class="form-actions"><a class="btn" href="/api/template">↓ 下载表格模板</a><button class="btn" id="keyword-upload">↥ 导入表格</button><button class="btn primary" id="keyword-add">添加关键词</button></div></section><aside class="panel panel-padding help-copy"><h3 style="margin-top:0">监测规则</h3><p>按设置中的搜索排序，读取前 3 页的主结果区。排名从 1 开始，跨页连续累计。</p><p>可按天、按周、按月或按指定日期采集，每天最多设 4 个时刻。也可以按小时间隔采集。</p></aside></div><div class="spacer"></div><section id="keyword-list" class="panel"></section>`;
  browserCollector.mountSchedule($("#local-collection-panel"));
  $("#keyword-add").onclick=()=>action(async()=>{
    const input=$("#keyword-text"),draft=input.value;
    const result=await api("/api/keywords",{keywords:draft});
    toast(`已新增 ${result.added} 个关键词，跳过 ${result.duplicates} 个重复项`);
    if(input.value===draft)input.value="";
    await refreshState();
    renderKeywordList();
  });
  $("#keyword-upload").onclick=()=>openImport("keywords");
  renderKeywordList();
}

// A new keyword may reuse an old ID. Match the creation timestamp as well.
const selectedKeywords=new Map();

function bindKeywordSelection(list,keys){
  const all=$("#keyword-select-all"),clear=$("#clear-keyword-selection"),batch=$("#batch-schedule");
  const boxes=$$("[data-keyword-select]",list);
  const current=new Map(keys.map(k=>[k.id,k.created_at]));
  for(const [id,created] of selectedKeywords){
    if(!current.has(id)||current.get(id)!==created)selectedKeywords.delete(id);
  }
  let anchor=null;
  function mark(i,checked){
    const k=keys[i];
    boxes[i].checked=checked;
    if(checked)selectedKeywords.set(k.id,k.created_at);
    else selectedKeywords.delete(k.id);
  }
  function update(){
    const count=selectedKeywords.size;
    all.disabled=!keys.length;
    all.checked=count>0&&count===keys.length;
    all.indeterminate=count>0&&!all.checked;
    clear.hidden=!count;
    batch.disabled=!count;
    $("#keyword-selection-count").textContent=`已选 ${count} / ${keys.length}`;
    list.classList.toggle("has-keyword-selection",count>0);
  }
  function selectAll(checked){
    boxes.forEach((_,i)=>mark(i,checked));
    anchor=null;
    update();
  }
  boxes.forEach((box,i)=>{
    box.checked=selectedKeywords.has(keys[i].id);
    box.onclick=event=>{
      const start=event.shiftKey&&anchor!==null?anchor:i;
      for(let n=Math.min(start,i);n<=Math.max(start,i);n++)mark(n,box.checked);
      anchor=i;
      update();
    };
  });
  all.onchange=()=>selectAll(all.checked);
  clear.onclick=()=>{selectAll(false);all.focus({preventScroll:true});};
  batch.onclick=()=>{
    const selected=keys.filter(k=>selectedKeywords.has(k.id));
    if(!selected.length)return;
    keywordSchedule.openBatch(selected,()=>selectAll(false));
  };
  update();
}

function renderKeywordList(){
  const list=$("#keyword-list");
  if(!list)return;
  const scroll=list.querySelector(".table-scroll")?.scrollLeft||0;
  list.innerHTML=`<div class="panel-head"><div><h2>关键词列表</h2><p>${state.keywords.length} 个关键词 · 配送${esc(currentRegion())}</p></div><button class="btn small" id="collect-enabled" ${state.keywords.some(k=>k.enabled)?"":"disabled"}>采集全部启用关键词</button></div>
    <div class="keyword-batch-bar">
      <label class="keyword-pick"><input type="checkbox" class="checkbox" id="keyword-select-all" aria-label="全选关键词">全选</label>
      <span id="keyword-selection-count" role="status"></span>
      <button type="button" class="row-action" id="clear-keyword-selection" hidden>清空选择</button>
      <span class="keyword-range-tip">按住 Shift 点击可连续选择</span>
      <button type="button" class="btn small primary" id="batch-schedule" disabled>批量设置计划</button>
    </div>
    <div class="table-scroll"><table class="data-table"><thead><tr><th>关键词</th><th>状态</th><th>采集计划 · 北京时间</th><th>下次采集</th><th>最近数据</th><th>操作</th></tr></thead><tbody>
    ${state.keywords.map(k=>`<tr><td><label class="keyword-pick"><input type="checkbox" class="checkbox" data-keyword-select="${k.id}"><span>${esc(k.keyword)}</span></label></td><td><span class="badge ${k.enabled?"":"warn"}">${k.enabled?"监测中":"已暂停"}</span></td><td class="plan-summary">${esc(keywordSchedule.summary(k))}</td><td>${!k.enabled?"—":k.schedule_kind==="dates"&&!k.next_run_at?"已结束":date(k.next_run_at)}</td><td>${date(k.last_collected)}</td>
      <td><div class="keyword-actions"><button type="button" class="row-action" data-schedule="${k.id}">设置计划</button> <button class="row-action" data-toggle="${k.id}">${k.enabled?"暂停":"恢复"}</button> <button class="row-action" data-collect="${k.id}">采集</button>
        <button type="button" class="row-action" data-delete-keyword="${k.id}" aria-label="删除关键词 ${esc(k.keyword)}">删除</button>
      </div></td></tr>`).join("")||`<tr><td colspan="6" class="muted">添加关键词即可开始</td></tr>`}</tbody></table></div>`;
  list.querySelector(".table-scroll").scrollLeft=scroll;
  bindKeywordSelection(list,state.keywords);
  $("#collect-enabled").onclick=()=>collect();
  $$("[data-schedule]").forEach(b=>b.onclick=()=>schedule(Number(b.dataset.schedule)));
  $$("[data-toggle]").forEach(b=>b.onclick=()=>action(async()=>{
    const k=state.keywords.find(k=>k.id===Number(b.dataset.toggle));
    await api("/api/keywords/"+k.id,{enabled:!k.enabled});
    browserCollector.scheduleChanged();
    await refreshState();
    renderKeywordList();
  }));
  $$("[data-collect]").forEach(b=>b.onclick=()=>collect([Number(b.dataset.collect)]));
  $$("[data-delete-keyword]").forEach(b=>b.onclick=()=>confirmDeleteKeyword(Number(b.dataset.deleteKeyword)));
}

function confirmDeleteKeyword(id){
  const index=state.keywords.findIndex(k=>k.id===id);
  if(index<0){renderKeywordList();return;}
  const {keyword,created_at}=state.keywords[index];
  modal("删除关键词","",`
    <p class="keyword-delete-question">确定从监测列表删除「<strong>${esc(keyword)}</strong>」吗？</p>
    <p class="keyword-delete-note">定时计划将一并移除。已有快照仍可在「关键词总览」查看。</p>
    <div class="form-actions">
      <button type="button" class="btn" id="keyword-delete-cancel">取消</button>
      <button type="button" class="btn danger" id="keyword-delete-confirm">确认删除</button>
    </div>`);
  const dialog=$("#modal"),cancel=$("#keyword-delete-cancel"),confirm=$("#keyword-delete-confirm");
  cancel.onclick=()=>dialog.close();
  cancel.focus();
  confirm.onclick=()=>action(async()=>{
    if(confirm.disabled)return;
    confirm.disabled=true;
    confirm.textContent="正在删除…";
    try{
      await api("/api/keywords/"+id,{action:"delete",created_at});
      browserCollector.scheduleChanged();
      if(confirm.isConnected&&dialog.open)dialog.close();
      toast(`已删除关键词「${keyword}」`);
      await refreshState();
      renderKeywordList();
      if(view==="keywords"&&!dialog.open){
        const buttons=$$("[data-schedule]");
        (buttons[index]||buttons.at(-1)||$("#keyword-add"))?.focus({preventScroll:true});
      }
    }finally{
      confirm.disabled=false;
      confirm.textContent="确认删除";
    }
  });
}
function schedule(id){
  const keyword=state.keywords.find(k=>k.id===id);
  if(keyword)keywordSchedule.open(keyword);
  else renderKeywordList();
}

function runStatus(run){return run.status==="running"&&run.browser?.paused?"waiting":run.status;}
function runVolume(run){
  if(run.source!=="inventory")return `${run.page_count}/${run.expected_pages} 页`;
  return `${num(run.browser?.item_index??0)}/${num(run.inventory_count??run.inventory_items?.length??0)} 件`;
}
function renderJobs(){
  const list=keywordBatches.list();
  $("#view-content").innerHTML=`<div class="notice">采集使用当前浏览器的普通标签页。翻页间隔 ${num(state.settings.delay_seconds)} 秒；遇到验证或页面读取超时，采集记录会显示等待原因。可在上方显示采集标签页并检查后继续。</div><section class="panel"><div class="panel-head"><div><h2>最近采集任务</h2><p>最近 200 次 · 已保存的快照保留在当前账号</p></div><div class="kb-line">${list.filterBox}<button class="btn small" id="refresh-jobs">↻ 刷新</button></div></div><div class="table-scroll"><table class="data-table"><thead><tr><th>关键词</th><th>站点</th><th>来源</th><th>快照时间</th><th>状态</th><th>采集量</th><th>进度</th><th>操作</th></tr></thead><tbody>${list.rows.map(r=>`<tr class="task-row"><td>${esc(r.keyword)}</td><td title="${esc(r.site_host)}">${siteName(r.site_host)}</td><td class="muted">${{manual:"手动",scheduled:"定时",import:"网页导入",browser:"当前页面",inventory:"库存补采",legacy:"原工具历史"}[r.source]||esc(r.source)}</td><td>${date(r.collected_at)}</td><td>${badge(runStatus(r))}</td><td>${runVolume(r)}</td><td class="muted" style="max-width:260px;white-space:normal">${esc(r.progress||r.error||"等待执行")}</td><td><button class="row-action" data-log="${r.id}">详情</button>${r.status==="waiting"?`<button class="btn small" data-human="${r.id}">真人验证步骤</button>`:""}${activeStates.includes(r.status)?`<button class="btn small danger" data-cancel="${esc(r.id)}">取消</button>`:`<button class="btn small danger" data-delete-run="${esc(r.id)}">删除</button>`}</td></tr>`).join("")||`<tr><td colspan="8" class="muted">${state.runs.length?"当前筛选下没有任务":"还没有采集任务"}</td></tr>`}</tbody></table></div>${list.foot}</section>`;
  keywordBatches.bind();
  $("#refresh-jobs").onclick=()=>action(async()=>{await refreshState();renderJobs();});$$("[data-log]").forEach(b=>b.onclick=()=>action(()=>showLog(b.dataset.log)));$$("[data-human]").forEach(b=>b.onclick=()=>action(()=>showHuman(b.dataset.human)));$$("[data-cancel]").forEach(b=>b.onclick=()=>control(b.dataset.cancel,"cancel"));$$("[data-delete-run]").forEach(button=>button.onclick=()=>confirmRunDeletion(button.dataset.deleteRun));
}
function confirmRunDeletion(id){
  const run=state.runs.find(entry=>entry.id===id);
  if(!run||activeStates.includes(run.status))return;
  modalRun=null;
  modal("删除采集记录", run.keyword+" · "+snapshotLabel(run.collected_at),
    `<p class="help-copy">这条任务将从采集记录中移除，已保存的快照、排名和库存数据会保留。</p>
    <div class="form-actions"><button class="btn" type="button" id="keep-run-record">取消</button>
    <button class="btn danger" type="button" id="delete-run-confirm">确认删除</button></div>`);
  $("#keep-run-record").onclick=()=>$("#modal").close();
  $("#keep-run-record").focus();
  $("#delete-run-confirm").onclick=event=>action(async()=>{
    const button=event.currentTarget;
    button.disabled=true;
    try{
      await api("/api/runs/"+encodeURIComponent(id),{action:"delete_record"});
      $("#modal").close();
      state.runs=state.runs.filter(entry=>entry.id!==id);
      if(view==="jobs")renderJobs();
      toast("采集记录已删除");
      await refreshState();
      if(view==="jobs")renderJobs();
    }finally{
      button.disabled=false;
    }
  });
}
// Ignore a late response if navigation, another dialog or a close superseded it.
async function taskDetail(rid){
  const seq=++taskRequest, fromDialog=$("#modal").open;
  const result=await api("/api/runs/"+rid);
  if(seq!==taskRequest||(fromDialog&&!$("#modal").open))return null;
  return result;
}
async function showLog(rid){
  const r=await taskDetail(rid);
  if(!r)return;
  modal("采集任务详情",r.keyword+" · "+date(r.collected_at),`<div class="status-line">${badge(runStatus(r))}<span>${esc(r.site_host)} · ${runVolume(r)} · ${esc(regionLabel(r.context_zip))}</span></div><p class="help-copy">${esc(r.progress||"")}</p>${r.error?`<div class="notice warn">${esc(r.error)}</div>`:""}${r.warnings.length?`<div class="notice warn">${r.warnings.map(esc).join("<br>")}</div>`:""}${r.status==="waiting"?`<div class="form-actions"><button class="btn" id="log-human">查看真人验证步骤</button></div>`:""}<div class="log">${r.logs.map(l=>`${esc(date(l.time))}  ${esc(l.text)}`).join("\n")||"暂无日志"}</div>`);
  modalRun=rid;
  $("#log-human")?.addEventListener("click",()=>action(()=>showHuman(rid)));
}
async function control(rid,actionName){await action(async()=>{await api("/api/runs/"+rid,{action:actionName});toast(actionName==="resume"?"正在检查当前浏览器页面，包括关键词、排序和配送邮编；未通过时会显示具体原因":actionName==="focus"?"已请求显示采集标签页":"已请求取消，正在保存已采集数据");if(actionName!=="focus")$("#modal").close();await refreshState();if(view==="jobs")renderJobs();});}
function renderSettings(){const s=state.settings;$("#view-content").innerHTML=`<div class="settings-layout"><section class="panel panel-padding settings-card"><h2>服务器采集设置</h2><div class="form-grid"><label class="field"><span>采集站点</span><select class="input" id="setting-site_host"><option value="business.walmart.com">商业站 · business.walmart.com</option><option value="www.walmart.com">消费者站 · www.walmart.com</option></select><small>站点、排序和邮编不同的历史分别查看。</small></label><label class="field"><span>搜索排序</span><select class="input" id="setting-sort"><option value="best_seller">Best Seller · 保持原工具口径</option><option value="best_match">默认搜索 · Best Match</option></select><small>展示排名包含主结果商品广告，CSV 另列自然排名。</small></label><label class="field"><span>配送地区</span><select class="input" id="setting-zip_mode"><option value="auto">跟随网页地区（推荐）</option><option value="fixed">校验固定邮编</option></select><small>默认不限制邮编；无法读取时标记为地区未知并继续查询。</small></label><label class="field" id="fixed-zip-field"><span>固定配送邮编 · US</span><input class="input" id="setting-zip_code" value="${esc(s.zip_code)}" pattern="[0-9]{5}"><small>仅校验采集页面地区，不会自动修改 Walmart 配送地址；默认跟随实际页面地区。</small></label><label class="field"><span>关键词并行标签页</span><select class="input" id="setting-keyword_tabs"><option value="1">1 个</option><option value="2">2 个</option><option value="3">3 个</option></select><small>用于关键词、商品详情、评论和库存补采。并行需要采集助手 v2.3.13。</small></label><label class="field"><span>翻页间隔 · 秒</span><input class="input" id="setting-delay_seconds" type="number" min="2" max="120" value="${s.delay_seconds}"><small>默认 2 秒；插件模式需要浏览器和看板保持打开。休眠可能延后执行。每账号最多 5 个排队任务、每日 200 次采集。</small></label><label class="field"><span>评论分页上限</span><input class="input" id="setting-review_page_limit" type="number" min="1" max="1000" value="${s.review_page_limit}"></label><label class="field"><span>首次留评滞后 · 天</span><input class="input" id="setting-review_lag_days" type="number" min="0" max="180" value="${s.review_lag_days}"></label><label class="field"><span>留评率 · %</span><input class="input" id="setting-review_rate" type="number" min="0.01" max="100" step="0.01" value="${s.review_rate*100}"></label></div><label class="inline-check"><input class="checkbox" id="setting-fetch_details" type="checkbox" ${s.fetch_details?"checked":""}>读取商品页价格、评分和文字评论数</label>
    <label class="inline-check"><input class="checkbox" id="setting-fetch_inventory" type="checkbox" aria-describedby="setting-inventory-help" ${s.fetch_inventory?"checked":""}>采集关键词时读取库存参考</label>
    <p id="setting-inventory-help" class="help-copy">适用于新建的手动和定时任务。关闭时可在排名采完后单独补采库存。</p><label class="inline-check"><input class="checkbox" id="setting-fetch_reviews" type="checkbox" ${s.fetch_reviews?"checked":""}>读取评论分页，寻找最早已见评论</label><div class="form-actions"><button class="btn primary" id="save-settings">保存设置</button></div><div class="plugin-backup"><button class="btn" id="backup-export">↓ 导出关键词历史备份</button><button class="btn" id="backup-import">↥ 合并 JSON 备份</button><input id="backup-file" type="file" accept=".json" hidden></div></section><aside class="panel panel-padding help-copy"><h3 style="margin-top:0">插件采集与服务器同步</h3><p>安装并连接采集助手后，使用当前浏览器的后台标签页采集，逐页同步当前账号 SQL。请保持浏览器和看板打开；采集时会在当前浏览器新建后台标签页，不切换当前页面。</p><h3>配送地区与网站验证</h3><p>跟随采集页面实际地区，不固定为 90060。地区未知的快照可在关键词总览按日期查看；固定模式只校验邮编。遇到网站验证、403 或 429 时停止本次任务并保留部分数据。</p><h3>账号与数据库</h3><p>关键词、计划和快照保存至 SQL 数据库，各账号独立。管理员停用账号会立即撤销登录并取消该账号排队及运行中的任务；重新开通后历史仍在。</p><h3>导入与迁移</h3><p>可合并原 v1.1.3 插件的 JSON 备份到当前账号。备份不会导入登录会话或启用旧计划。导入按每次 20 MB 分批提交；服务器 SQL 备份由管理员在服务器执行。</p></aside></div>`;$("#setting-keyword_tabs").value=s.keyword_tabs;$("#setting-site_host").value=s.site_host;$("#setting-sort").value=s.sort;$("#setting-zip_mode").value=s.zip_mode;const showZip=()=>{$("#fixed-zip-field").hidden=$("#setting-zip_mode").value!=="fixed";};$("#setting-zip_mode").onchange=showZip;showZip();$("#save-settings").onclick=()=>action(async()=>{const data={};for(const key of ["site_host","sort","zip_mode","zip_code","delay_seconds","keyword_tabs","review_page_limit","review_lag_days","review_rate","fetch_details","fetch_reviews","fetch_inventory"]){const el=$("#setting-"+key);data[key]=el.type==="checkbox"?el.checked:el.value;}data.review_rate=Number(data.review_rate)/100;await api("/api/settings",data);await refreshState();toast("设置已保存，将应用于新任务");renderSettings();});$("#backup-export").onclick=()=>action(async()=>extensionDownload("walmart-observatory-backup.json",await api("/api/backup"),"application/json"));$("#backup-import").onclick=()=>$("#backup-file").click();$("#backup-file").onchange=()=>action(async()=>{const file=$("#backup-file").files[0];if(!file)return;if(file.size>40000000)throw Error("备份不能超过 40 MB");const result=await api("/api/restore",JSON.parse(await file.text()));toast(result.message);await refreshState();renderSettings();});}
function renderHelp(){$("#view-content").innerHTML=`<section class="panel panel-padding help-copy"><h3>我的视图与库存刷新</h3><p>在关键词总览或 TOP100 的商品表保存筛选条件、排序和展示列。切换快照时按当前视图重新匹配，导出仍按原范围。TOP100 补缺失和刷新过期按筛选结果执行，刷新选中按勾选商品执行。库存参考是商品页显示的可下单量，差值可能受地区和限购影响，不能当作销量。</p><h3>商品时间线和评论复盘</h3><p>在产品追踪记录改价、主图和广告调整。排名和价格图上的菱形标记可以定位记录，密集时显示条数。到商品评论 VOC 点「看新增问题」，可按新采、新发布查看差评主题和原文。样本不足 10 条时不展示主题占比。</p><h3>我的关注和今日提醒</h3><p>在关键词总览、产品追踪或 TOP100 点「☆ 关注」，给商品分组、写备注并设置阈值。自家商品可看自然排名跌出提醒，竞品可看降价提醒。今日关注使用已有快照，按北京时间汇总。邮编或采集范围不同的排名不直接比较，缺少价格依据时会标明待核实。打开「产品追踪」可查看同一商品在不同关键词下的排名和最后出现时间。</p><h3>批量采集</h3><p>采集全部启用词后，在采集记录中查看进度。每个账号最多同时排队或采集 5 个任务，超出的关键词等待空位。暂停续排会保留已入队任务。恢复续排后，请保持浏览器和采集助手可用。</p><h3>排名、地区和日期</h3><p>延续 v1.1.3 口径：主结果商品按展示顺序跨页累计，广告计入展示排名；重复商品保留最好排名，CSV 另列自然排名。采集日期显示在排名左侧，使用北京时间。</p><p>商业站、消费者站、排序和邮编分别保存历史。关键词总览可切换站点、排序和历史邮编，账号会记住分组及时间范围。地区未知的快照可按采集时间逐条查看和导出。累计保存次数覆盖此关键词的全部历史，当前趋势次数按分组和时间计算。缺失页排名不推测，历史曲线只使用真实采集记录。</p><h3>定时任务及上限</h3><p>关键词计划使用北京时间。每周可多选采集日，每月可选择日期或月末，当月没有的日期会跳过。指定日期可跨月选 1–60 天，最后一次执行后自动结束。以上计划与每天定时均可设置 1–4 个时刻。按小时间隔采集可设置 1–720 小时。开启本机定时采集后，助手会在当前浏览器打开后台运行页。浏览器恢复运行并登录账号后，错过多次的计划合并补采一次。手动暂停后恢复只执行之后的计划。每账号最多 1000 个关键词、5 个未完成任务、每日 200 次采集。单任务默认最多 20 分钟或 600 个页面，达到上限保留已采数据。</p><h3>评论与指标</h3><p>深度采集可在设置启用。评分人数与文字评论数分别保存；未读到的指标显示空值。未遍历全部评论时，最早已见日期保持暂估。上架日期为最早已见评论减去滞后天数的估算，销量模型为文字评论数除以留评率。</p><h3>导入和备份</h3><p>支持 XLSX、CSV、TSV、TXT 关键词表及 HTML、ZIP 页面；网页解析不会执行上传页面中的脚本。搜索页从第 1 页连续导入。保存时间留空时使用导入时间。设置中可导入 v1.1.3 插件 JSON 备份或导出本账号数据。</p><h3>账号管理</h3><p>管理员审批开通和停用账号、重置密码，并查看操作日志。停用后登录立即撤销，定时任务不再执行；重新开通后需重新登录，历史数据保留。</p></section>`;}
async function file64(file){return new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(String(r.result).split(",")[1]);r.onerror=()=>reject(new Error("文件读取失败"));r.readAsDataURL(file);});}
function openImport(type="pages"){
  modal("导入调研数据","从关键词表格或已保存的 Walmart 网页开始。",`<div class="modal-tabs"><button data-import="pages" class="${type==="pages"?"active":""}">网页快照 · HTML / ZIP</button><button data-import="keywords" class="${type==="keywords"?"active":""}">关键词表格</button></div><div class="upload-zone"><strong>${type==="pages"?"选择搜索、商品和评论网页":"选择包含关键词的表格"}</strong><input id="upload-files" type="file" ${type==="pages"?'multiple accept=".zip,.html,.htm"':'accept=".xlsx,.csv,.tsv,.txt"'}><p>${type==="pages"?"同一时间的第 1–3 页请一起上传；支持浏览器完整网页 ZIP。":"支持 keyword / 关键词表头；也可读取无表头的第一列。"}</p></div>${type==="pages"?`<label class="field" style="margin-top:18px"><span>网页保存时间 · 北京时间（可选）</span><input class="input" type="datetime-local" id="capture-time"><small>留空使用当前导入时间。只能导入实际观察，不能恢复采集前的历史排名。</small></label>`:`<p class="help-copy"><a href="/api/template">下载关键词 CSV 模板 ↗</a></p>`}<div class="form-actions"><button class="btn primary" id="upload-submit">开始导入</button></div>`);
  $$("[data-import]").forEach(b=>b.onclick=()=>openImport(b.dataset.import));$("#upload-files").onchange=()=>$("#modal-feedback")?.remove();
  $("#upload-submit").onclick=()=>action(async()=>{const files=[...$("#upload-files").files];if(!files.length)throw new Error("请先选择文件");const b=$("#upload-submit");b.disabled=true;b.textContent="正在读取和导入…";try{let result;if(type==="keywords"){const f=files[0];result=await api("/api/keywords/import",{filename:f.name,content:await file64(f)});toast(`新增 ${result.added} 个关键词，跳过 ${result.duplicates} 个重复项`);}else{const total=files.reduce((n,f)=>n+f.size,0);if(total>65000000)throw new Error("文件合计不能超过 65 MB");const uploads=[];for(const f of files)uploads.push({filename:f.name,content:await file64(f)});const time=$("#capture-time").value;result=await api("/api/pages/import",{files:uploads,collected_at:time?time+":00+08:00":null});toast(result.message);}$("#modal").close();await refreshState();await render();}finally{b.disabled=false;b.textContent="开始导入";}});
}
function collect(ids){action(async()=>{const result=await api("/api/collect",{keyword_ids:ids||null});toast(result.message&&result.batch?result.message:result.run_ids.length?`已创建 ${result.run_ids.length} 个采集任务`:"关键词已在队列中");await refreshState();if(["overview","product"].includes(view))await loadDashboard();else setView("jobs");});}
let stateRequest=0,updatedAt=0;
async function refreshState(){
  const seq=++stateRequest;
  const next=await api("/api/state?compact="+(view==="jobs"?"history":"recent"));
  if(seq!==stateRequest)return;
  state=next;
  updatedAt=Date.now();
  keywordBatches.strip();
  const enabled=state.keywords.filter(k=>k.enabled).length;
  const collectAll=$("#collect-all");
  collectAll.textContent=deskEn?`Collect active keywords (${num(enabled)})`:`采集全部启用词（${num(enabled)}）`;
  collectAll.disabled=!enabled;
  $("#ranking-mode").textContent=state.settings.sort==="best_seller"?"Best Seller":deskText("默认搜索","Best Match");
  const waiting=state.runs.find(r=>r.status==="waiting");
  const nextVerification=waiting?await api("/api/runs/"+waiting.id):null;
  if(seq!==stateRequest)return;
  verificationDetails=nextVerification;
  if(waiting&&verificationDetails?.status!=="waiting")Object.assign(waiting,{status:verificationDetails.status,progress:verificationDetails.progress,error:verificationDetails.error});
  const choices=historyKeywords();
  if(!choices.some(k=>k.id===kid)){
    kid=choices[0]?.id||null;
    resetHistory("");
  }
  $("#postal-footer").textContent=currentRegion();$("#site-footer").textContent=siteName(state.settings.site_host);$("#site-footer").title=state.settings.site_host;
  const active=state.runs.filter(r=>activeStates.includes(r.status)).length;
  $("#active-count").textContent=active||"";renderVerificationBanner();renderSearchStatus();
}
async function loadDashboard(){
  if(view!=="overview"&&view!=="product")return;
  if(!kid){
    dashboard=null;
    if(view==="product"){renderProduct();return;}
    $("#view-content").innerHTML=(view==="overview"?keywordSearchPanel():"")+`<section class="panel empty"><div><div class="empty-icon" aria-hidden="true"><svg viewBox="0 0 24 24"><use href="/assets/sidebar-icons.svg#keyword-overview"/></svg></div><h2>${deskText("开始你的第一次市场观察","Start tracking a keyword")}</h2><p>${deskText("在上方输入关键词开始搜索，或添加、导入关键词及保存网页。","Enter a keyword above or import a keyword list or saved pages.")}</p><button class="btn primary" id="empty-add">${deskText("添加关键词","Add keywords")}</button> <button class="btn" id="empty-import">${deskText("导入保存网页","Import pages")}</button></div></section>`;
    $("#view-content").insertAdjacentHTML("afterbegin",'<section class="panel wd-hub" id="watch-hub"></section>');
    watchDesk.mount();
    bindKeywordSearch();$("#empty-add").onclick=()=>setView("keywords");$("#empty-import").onclick=()=>openImport();return;
  }
  const seq=++requestSeq;
  const q=new URLSearchParams({keyword_id:kid,period,scope:historyScope,history_page:historyPage});
  if(historySnapshot)q.set("snapshot",historySnapshot);
  if(view==="product"){if(iid)q.set("item_id",iid);}else if(selected.length)q.set("items",selected.join(","));
  const result=await api("/api/dashboard?"+q);if(seq!==requestSeq||!["overview","product"].includes(view))return;dashboard=result;view==="product"?renderProduct():renderOverview();globalThis.lookupDesk?.trackDashboard();
}
async function render(){
  const desk={reports:globalThis.reportDesk,compare:globalThis.compareDesk,opportunities:globalThis.marketDesk,briefing:globalThis.briefingDesk,"voc-compare":globalThis.vocCompareDesk}[view];
  if(desk){
    const host=document.createElement("div");
    $("#view-content").replaceChildren(host);
    return desk.mount(host);
  }
  if(view==="agent")await agentDesk.mount($("#view-content"));else if(view==="top100")await top100View.mount($("#view-content"));else if(view==="voc")await vocView.mount($("#view-content"),state.settings.site_host);else if(view==="wfs")wfsView.mount($("#view-content"));else if(view==="ads")await adsScenarioView.mount($("#view-content"));else if(["overview","product"].includes(view))await loadDashboard();else ({keywords:renderKeywords,jobs:renderJobs,settings:renderSettings,help:renderHelp})[view]();}
function localizeDashboard(){
  if(!deskEn)return;
  const sidebar=$(".dashboard-sidebar");
  $("nav",sidebar).setAttribute("aria-label","Main navigation");
  for(const item of $$("[data-view]",sidebar)){
    const label=labels[item.dataset.view];
    $(".nav-label",item).textContent=label;
    item.title=label;
    item.setAttribute("aria-label",label);
  }
  $(".brand span:last-child",sidebar).firstChild.textContent="Walmart Research";
  $(".nav-caption",sidebar).textContent="Manage";
  $(".side-note .live-dot",sidebar).nextSibling.textContent="Snapshot history";
  $(".side-note p",sidebar).textContent="Revisit the data behind each decision.";
  $(".breadcrumb").firstChild.textContent="Workspace ";
  $("#admin-link").textContent="Admin";
  $("#logout").textContent="Sign out";
  $("#import-open").textContent="↥ Import";
  $("#collect-all").textContent="Collect active keywords";
  $(".footer > span").textContent="Public pages and saved snapshots · USD";
  $("#postal-footer").previousSibling.textContent="Time zone Asia/Shanghai · ";
}
function updateHeading(next){
  window.uiLanguage.switchLink($("#desk-language"));
  const subtitles=deskEn ? {
    overview:"Track rank, pricing, inventory and reviews across the first three pages of results.",
    briefing:"Review daily risks, opportunities and the data behind each alert. Times are in Beijing time.",
    reports:"Review, export and verify research findings alongside their sources.",
    "voc-compare":"Compare negative reviews across products and read the original feedback.",
    compare:"Compare prices, rankings, inventory and buyer feedback over time.",
    opportunities:"Find products to investigate in keyword and Top 100 history.",
    agent:"Choose a model and your research data to start a conversation.",
    product:"Enter an Item ID to see changes in ranking, price, inventory and reviews.",
    top100:"Save lists, refresh inventory and export products by snapshot.",
    voc:"Explore ratings and original reviews to understand buyer feedback.",
    wfs:"Estimate fulfillment, storage and referral fees using packaged dimensions.",
    ads:"Compare budgets and profits for Walmart Connect ads.",
    keywords:"Select multiple keywords to set their collection dates and times together.",
    jobs:"Check progress, results and tasks that need your attention.",
    settings:"Set the region, collection mode and listing date assumptions.",
    help:"Learn how to use the dashboard and interpret its metrics."
  } : {
    reports:"把调研结论和引用依据保存在一起，随时复核、导出。",
    briefing:"按北京时间汇总风险与机会，查看触发预警的采集记录。",
    "voc-compare":"并排查看竞品差评趋势，从买家原文找到值得优先改进的问题。",
    compare:"对比商品的价格、排名、库存与口碑，跟踪同一组竞品的变化。",
    opportunities:"从关键词和 TOP100 历史中发现值得进一步核查的商品。",
    agent:"选择模型和调研数据，开始对话。",
    overview:"跟踪搜索结果前 3 页的排名、价格、库存和口碑。",
    product:"输入 Item ID，查看排名、价格、库存与口碑的变化。",
    top100:"采集榜单，按快照补采库存、查看和导出商品。",
    voc:"通过评分趋势和评论原文，了解消费者满意与不满的原因。",
    wfs:"按商品包装估算配送、仓储和销售佣金。",
    ads:"分析 Walmart Connect 投放表现，比较预算与利润变化。",
    keywords:"勾选多个关键词，统一设置采集日期和时间。",
    jobs:"查看采集进度和结果，处理需要人工确认的任务。",
    settings:"配置地区、采集模式与上架时间估算参数。",
    help:"了解使用步骤、采集范围和统计口径。"
  };
  document.title=labels[next]+deskText(" - 沃尔玛调研"," - Walmart Research");
  $("#main").dataset.activeView=next;
  $("#breadcrumb").textContent=labels[next];
  $("#page-title").textContent=next==="top100"?deskText("Walmart TOP100 榜单","Walmart Top 100 lists"):labels[next];
  $("#page-subtitle").textContent=subtitles[next];
  $("#page-subtitle").removeAttribute("title");
}
function agentHint(){
  const kind=view==="overview"?"keyword":view;
  const id={keyword:dashboard?.latest_run?.id,product:iid,top100:$("#top100-history")?.value,voc:$("#voc-history")?.value}[kind];
  return id?{kind,id,site_host:kind==="product"?watchDesk.hostNow():undefined}:null;
}
function showRoute(){
  updateHeading(view);
  let ask=$("#ask-agent");
  if(!ask){
    ask=document.createElement("button");
    ask.id="ask-agent";
    ask.className="btn";
    ask.textContent=deskText("✧ 问 AI 助手","✧ Ask AI");
    $(".page-heading").insertBefore(ask,$(".heading-actions"));
    ask.onclick=()=>action(()=>agentDesk.drawer(agentHint()||{kind:view==="overview"?"keyword":view}));
    const toggle=document.createElement("button");
    toggle.id="agent-toggle";
    toggle.className="btn small";
    toggle.setAttribute("aria-label",deskText("打开 AI 侧栏","Open AI sidebar"));
    toggle.setAttribute("aria-expanded","false");
    toggle.innerHTML="✧ <span>"+labels.agent+"</span>";
    $(".top-right").prepend(toggle);
    toggle.onclick=()=>action(()=>agentDesk.drawer());
  }
  $("#agent-toggle").hidden=view==="agent";
  globalThis.briefMail?.install();
  globalThis.lookupDesk?.install();
  if(deskEn && $("#lookup-open")){
    const lookup=$("#lookup-open");
    lookup.title="Search, favorites and recent visits";
    lookup.setAttribute("aria-label",lookup.title);
    $("span",lookup).textContent="Search";
  }
  globalThis.tableTools?.install();
  ask.hidden=!["overview","product","top100","voc"].includes(view);
  keywordBatches.strip();
  $(".heading-actions").hidden=["reports","agent","compare","opportunities","briefing","voc-compare","top100","voc","wfs","ads"].includes(view);
  $(".page-heading .eyebrow").hidden=["voc","wfs","ads"].includes(view);
  for(const link of $$("[data-view]"))dashboardRoutes.highlight(link,link.dataset.view===view);
}
// Keep the originating list in this tab only. Shared URLs and history.state stay private.
let overviewOrigin=null;
function overviewPosition(){
  return {kid,period,historyScope,historySnapshot,historyPage,tableFilter,tablePage,
    selected:[...selected],hiddenSeries:new Set(hiddenSeries),scrollY:window.scrollY};
}
function setView(next,item="",fromHistory=false,origin=null){
  const path=dashboardRoutes.path(next,item);
  const changed=view!==next||iid!==item;
  if(view==="agent"&&changed&&!agentDesk.leave(fromHistory))return;
  if(next==="agent"&&view!=="agent"&&!agentDesk.closeDrawer(fromHistory))return;
  if(view==="agent"&&!changed)return;
  if(view==="overview"&&next==="product")overviewOrigin=origin||overviewPosition();
  const back=fromHistory&&view==="product"&&next==="overview"&&overviewOrigin&&
    historyKeywords().some(key=>key.id===overviewOrigin.kid)?overviewOrigin:null;
  if(next!=="product")overviewOrigin=null;
  if(!fromHistory)dashboardRoutes.visit(path);
  if(next!=="keywords")selectedKeywords.clear();
  for(const menu of $$(openDropdown))menu.open=false;
  $("#range-cancel")?.click();
  if($("#modal").open)$("#modal").close();
  if(changed){
    window.scrollTo({top:0,behavior:"instant"});
    $("#view-content").replaceChildren();
  }
  taskRequest++;
  requestSeq++;
  modalRun=null;
  if(item!==iid)hiddenSeries.clear();
  if(back){
    ({kid,period,historyScope,historySnapshot,historyPage,tableFilter,tablePage,selected,hiddenSeries}=back);
    if(state.keywords.some(key=>key.id===kid))rememberDashboard().catch(e=>toast(e.message,true));
  }
  iid=item;
  view=next;
  showRoute();
  if(dashboardReady)watchDesk.route(!!back);
  if(dashboardReady)action(async()=>{
    if(next==="jobs")await refreshState();
    if(view===next)await render();
    if(back&&view===next)window.scrollTo({top:back.scrollY,behavior:"instant"});
  });
}
function bindRouteLink(link){
  dashboardRoutes.link(link,path=>{
    const route=dashboardRoutes.read(path);
    if(route)setView(route.view,route.item);
  });
}
if(["/","/dashboard.html"].includes(location.pathname))history.replaceState(null,"","/overview");
localizeDashboard();
showRoute();
$$("[data-view]").forEach(bindRouteLink);
dashboardRoutes.link($(".dashboard-sidebar .brand"),()=>setView("overview"));
window.addEventListener("popstate",()=>{
  const route=dashboardRoutes.read();
  if(route)setView(route.view,route.item,true);
});
$("#import-open").onclick=()=>openImport();$("#collect-all").onclick=()=>collect();$("#modal-close").onclick=()=>$("#modal").close();$("#modal").addEventListener("close",()=>{
  if(!$("#modal").open){taskRequest++;modalRun=null;}
});
action(async()=>{
  keywordQuery=(await browserPrefs.get("keywordQuery")).keywordQuery||"";
  await refreshState();
  const preferences=state.dashboard_preferences||{};
  if(periods.some(([value])=>value===preferences.period)||historyRange.parse(preferences.period))period=preferences.period;
  if(historyKeywords().some(keyword=>keyword.id===preferences.keyword_id)){
    kid=preferences.keyword_id;
    historyScope=preferences.scope||"";
  }
  lastSignature=runSignature();
  dashboardReady=true;
  watchDesk.route();
  await render();
});
let refreshing=false;
async function checkUpdates(force=false){
  if(!dashboardReady||refreshing||document.hidden||globalThis.serverSignedOut)return;
  const active=state.runs.some(r=>activeStates.includes(r.status))||state.batch?.status==="running"||modalRun;
  if(!force&&Date.now()-updatedAt<(active?3500:29500))return;
  refreshing=true;
  try{
    await action(async()=>{
      const previous=state;
      await refreshState();
      const signature=runSignature();
      if(view==="jobs"&&JSON.stringify(previous.runs)!==JSON.stringify(state.runs))renderJobs();
      if(view==="keywords"&&(signature!==lastSignature||JSON.stringify(previous.keywords)!==JSON.stringify(state.keywords))&&!$("#modal").open)renderKeywordList();
      if(modalRun&&$("#modal").open)await showLog(modalRun);
      const changed=signature!==lastSignature;
      if(changed&&["overview","product"].includes(view)){
        if($("#history-calendar")||$("#modal").open||document.activeElement?.matches("#item-input,#keyword-query,#table-search,#wd-search,#wd-category,#wd-group"))return;
        await loadDashboard();
      }
      if(changed||watchDesk.newDay())watchDesk.invalidate();
      lastSignature=signature;
    });
  }finally{refreshing=false;}
}
function runSignature(){return JSON.stringify(state.runs.slice(0,30).map(r=>[r.id,r.status,r.page_count,r.inventory_saved]));}
setInterval(()=>checkUpdates(),1000);
document.addEventListener("visibilitychange",()=>{if(!document.hidden)checkUpdates(true);});

let resizeTimer;
window.addEventListener("resize",()=>{
  clearTimeout(resizeTimer);
  resizeTimer=setTimeout(()=>{
    for(const menu of $$(openDropdown))placeDropdown(menu);
    if(!dashboard||!["overview","product"].includes(view))return;
    // Reflow only the SVGs. Replacing the entire view discards text drafts and focus.
    for(const plot of $$(".chart > svg[data-chart-key]")){
      const {width,height}=plot.viewBox.baseVal;
      if(width!==chartWidth())plot.parentElement.innerHTML=chart(dashboard.series,plot.dataset.chartKey,height);
    }
  },150);
});

function renderVerificationBanner(){
  const run=state.runs.find(r=>r.status==="waiting"),el=$("#verification-banner");
  if(!run){el.hidden=true;return;}
  const info=waitingInfo(run);
  el.hidden=false;el.innerHTML=`<div><strong>${esc(info.title)} · ${esc(run.keyword)}</strong><p>${esc(info.reason)}</p><p>本次配送地区：<b>${esc(info.auto?"跟随网页地区":regionLabel(info.expected))}</b>。${info.auto?"无需设置为 90060。":"可在采集设置改为跟随网页地区。"}</p></div><div class="verification-actions"><button class="btn" id="banner-human">查看详情</button><button class="btn" id="banner-focus">显示采集标签页</button><button class="btn primary" id="banner-resume">重新检查，继续采集</button></div>`;
  $("#banner-human").onclick=()=>action(()=>showHuman(run.id));$("#banner-focus").onclick=()=>control(run.id,"focus");$("#banner-resume").onclick=()=>control(run.id,"resume");
}
function regionLabel(value){return value==="unknown"?deskText("地区未知","Unknown ZIP"):value==="auto"||!value?deskText("跟随网页地区","Use page location"):deskText("邮编 ","ZIP ")+value;}
function currentRegion(){
  if(state.settings.zip_mode==="fixed")return regionLabel(state.settings.zip_code);
  const context=dashboard?.keyword.id===kid&&dashboard.context.site_host===state.settings.site_host&&dashboard.context.sort===state.settings.sort?dashboard.context:null;
  return context?.zip_code?deskText("跟随网页 · ","Page · ")+regionLabel(context.zip_code)+(context.zip_code==="unknown"?deskText("（仅本次快照）"," (this snapshot)"):""):regionLabel("auto");
}
function waitingInfo(run){
  const detail=run.verification?run:verificationDetails?.id===run.id?verificationDetails:run;
  const verification=detail.verification||{},reason=verification.reason||detail.progress||"请检查采集标签页中的页面，然后点击继续。";
  const auto=detail.options?.zip_mode==="auto"||run.context_zip==="auto";
  const expected=auto?"跟随网页地区":verification.zip_code||run.context_zip;
  const mismatch=reason.match(/页面配送邮编 (\d{5}) 与设置 (\d{5}) 不同/);
  if(!auto&&mismatch)return {title:"配送地区不一致",reason:`当前网页邮编 ${mismatch[1]} 与本次固定邮编 ${mismatch[2]} 不一致。可在采集设置选择“跟随网页地区”，或将网页邮编改为 ${mismatch[2]}。`,expected,auto};
  if(!auto&&reason.includes("无法确认当前配送邮编"))return {title:"等待确认配送地区",reason:"当前任务使用固定邮编，暂时无法读取网页地区。可在采集设置改为“跟随网页地区”，无需确认邮编也能查询。",expected,auto};
  return {title:/要求验证|人工验证|真人确认|验证码|Press.*Hold/i.test(reason)?"等待真人验证":"页面检查未通过",reason,expected,auto};
}
async function showHuman(rid){
  modalRun=null;
  const r=await taskDetail(rid);
  if(!r)return;
  if(r.status!=="waiting"){toast("任务当前未暂停，请查看采集记录");return;}
  const v=r.verification||{},info=waitingInfo(r),canFollow=!r.page_count&&/邮编|配送地区/.test(v.reason||r.progress||"");
  modal(info.title+" · 检查后继续采集",r.keyword+" · 保留原采集标签页",`<div class="notice warn">${esc(info.reason)}</div><ol class="human-steps"><li><strong>显示采集标签页</strong><p>使用下方按钮查看当前 Walmart 页面。</p></li><li><strong>检查当前页面</strong><p>${info.auto?"配送地区跟随网页，无需设为特定邮编。":`本次任务选择了固定邮编 ${esc(info.expected)}。`}若网站要求人工验证，请按网站提示操作。页面须显示本次关键词和${r.sort==="best_seller"?" Best Seller":"默认"}排序。</p></li><li><strong>回到看板继续</strong><p>页面正常后自动检查，也可点击“重新检查，继续采集”。地区未知时会单独保存快照。</p></li></ol><p class="help-copy">本次任务地址：<br><span class="verification-url">${esc(v.url||"")}</span></p><div class="form-actions"><button class="btn danger" id="human-cancel">取消任务</button>${canFollow?'<button class="btn primary" id="human-auto">改为跟随网页地区并继续</button>':""}<button class="btn" id="human-focus">显示采集标签页</button><button class="btn primary" id="human-resume">重新检查，继续采集</button></div>`);
  $("#human-focus").onclick=()=>control(rid,"focus");$("#human-resume").onclick=()=>control(rid,"resume");$("#human-cancel").onclick=()=>control(rid,"cancel");
  $("#human-auto")?.addEventListener("click",()=>action(async()=>{await api("/api/settings",{zip_mode:"auto"});$("#modal").close();await refreshState();await render();toast("已改为跟随网页地区");}));
}
