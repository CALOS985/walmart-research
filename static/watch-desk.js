"use strict";
// Account-owned favorites. Only the explicit product path contains an Item ID.
globalThis.watchDesk=(()=>{
  const labels=window.uiLanguage.english?{mine:"Mine",rival:"Competitor",candidate:"Candidate"}:{mine:"自家",rival:"竞品",candidate:"候选"};
  const consumer="www.walmart.com", business="business.walmart.com";
  let data=null, items=[], index=new Map(), tab="new", kind="", group="", filter="", page=1, selectedEvent="";
  let seq=0,pending=false,stale=true,failed=false,collapsed=false,working=false;
  const key=(host,id)=>host+"|"+id;
  const find=(host,id)=>index.get(key(host,id));
  const hostNow=()=>dashboard?.context?.site_host||state.settings.site_host||consumer;
  const scopeLabel=d=>[siteName(d.site_host),d.sort==="best_seller"?"Best Seller":"Best Match",d.zip_code&&d.zip_code!=="unknown"?"邮编 "+d.zip_code:"邮编未知"].join(" · ");
  const groupNames=()=>[...new Set(items.map(x=>x.group).filter(Boolean))].sort((a,b)=>a.localeCompare(b,"zh"));
  const newDay=()=>!!data&&data.date!==captureDate(new Date());
  function star(id,name,host,large=false){
    const found=find(host,id);
    return `<button type="button" class="${large?"btn":"row-action"} wd-star" data-watch-item="${esc(id)}" data-watch-host="${esc(host)}" data-watch-name="${esc(name||"")}" aria-pressed="${!!found}" aria-label="${found?deskText("编辑关注","Edit watch"):deskText("关注商品","Watch product")} ${esc(id)}">${found?deskText("★ 已关注","★ Watching"):deskText("☆ 关注","☆ Watch")}</button>`;
  }
  function syncStars(){
    for(const el of $$("[data-watch-item]")){
      const yes=!!find(el.dataset.watchHost,el.dataset.watchItem);
      el.textContent=yes?deskText("★ 已关注","★ Watching"):deskText("☆ 关注","☆ Watch");
      el.setAttribute("aria-pressed",String(yes));
      el.setAttribute("aria-label",(yes?deskText("编辑关注 ","Edit watch "):deskText("关注商品 ","Watch product "))+el.dataset.watchItem);
    }
  }
  function accept(result){
    items=result.items;
    index=new Map(items.map(item=>[key(item.site_host,item.item_id),item]));
    if(result.events){data=result;stale=false;}
    if(group&&!groupNames().includes(group))group="";
    failed=false;
    syncStars();paint();
    globalThis.savedViews?.watchChanged();
  }
  async function load(full=true){
    const turn=++seq;pending=true;
    try{
      const result=await api(full?"/api/watch":"/api/watch/items");
      if(turn===seq)accept(result);
    }catch(e){
      if(turn===seq){failed=true;stale=true;paint();}
    }finally{if(turn===seq)pending=false;}
  }
  function invalidate(){
    stale=true;
    if($("#watch-hub")&&!working)load();
  }
  function route(restoring=false){
    if(view==="overview"||view==="product"){
      if(view==="product"&&!iid){tab="items";page=1;collapsed=false;}
      else if(view==="overview"&&!restoring){tab="new";page=1;selectedEvent="";}
      if(!working)load(!iid);
    }else if(view==="top100"&&!working)load(false);
  }
  async function save(payload,editor=null){
    if(working)return;
    working=true;seq++;pending=false;
    if(editor)for(const b of $$("button",editor))b.disabled=true;
    try{
      const result=await api("/api/watch",payload);
      if(editor?.isConnected)$("#modal").close();
      if(["save","remove"].includes(payload.action)){page=1;group="";kind="";filter="";}
      accept(result);
      toast(({save:"已保存到我的关注",remove:"已取消关注，历史快照保留",read:"已标记为已看",snooze:"这条提醒已静音至北京时间零点",unread:"已恢复至待查看"})[payload.action]);
    }finally{
      working=false;
      if(editor?.isConnected)for(const b of $$("button",editor))b.disabled=false;
    }
  }
  function edit(id="",name="",host=hostNow()){
    const old=find(host,id),fixed=!!id;
    modal(old?"编辑关注":"关注商品","只对当前账号可见。提醒使用已保存的快照，不会自动发起采集。",
      `<form id="watch-editor" class="wd-editor">
      <div class="wd-pair"><label class="field"><span>Item ID</span><input class="input" name="item_id" inputmode="numeric" maxlength="20" pattern="[0-9]{1,20}" placeholder="输入商品编号" required ${fixed?"readonly":""} value="${esc(id)}"></label>
      <label class="field"><span>站点</span><select class="input" name="site_host" ${fixed?"disabled":""}><option value="${consumer}">消费者站</option><option value="${business}" ${host===business?"selected":""}>商业站</option></select></label></div>
      <label class="field"><span>商品名称</span><input class="input" name="name" maxlength="300" value="${esc(Array.from(old?.name||name||"").slice(0,300).join(""))}" placeholder="留空时使用已保存的名称或编号"></label>
      <div class="wd-pair"><label class="field"><span>商品类型</span><select class="input" name="kind">${Object.entries(labels).map(([v,t])=>`<option value="${v}" ${(old?.kind||"rival")===v?"selected":""}>${t}</option>`).join("")}</select></label>
      <label class="field"><span>分组</span><input name="group" list="wd-groups" class="input" maxlength="40" placeholder="输入或选择分组" value="${esc(old?.group||"")}"><datalist id="wd-groups">${groupNames().map(v=>`<option value="${esc(v)}"></option>`).join("")}</datalist></label></div>
      <label class="field" data-kind="mine"><span>自然排名跌出前几名时提醒</span><input class="input" name="rank_limit" required type="number" min="1" max="100" value="${old?.rank_limit??10}"></label>
      <label class="field" data-kind="rival"><span>价格降幅达到多少时提醒（%）</span><input class="input" name="price_drop" required type="number" min="0.1" step="any" max="100" value="${old?.price_drop??5}"></label>
      <div class="wd-caption" data-kind="candidate">候选商品保留在关注清单，可查看 TOP100 进出榜变化。</div>
      <label class="field"><span>备注</span><textarea class="input" rows="2" name="note" maxlength="300" placeholder="关注原因、下次检查事项">${esc(old?.note||"")}</textarea></label>
      <div class="form-actions">${old?'<button type="button" class="btn danger" id="watch-remove">取消关注</button>':""}<button type="button" class="btn" id="watch-close">取消</button><button class="btn primary" type="submit">保存关注</button></div></form>`);
    const form=$("#watch-editor"),fields=form.elements;
    const update=()=>$$("[data-kind]",form).forEach(row=>{
      row.hidden=row.dataset.kind!==fields.kind.value;
      if($("input",row))$("input",row).disabled=row.hidden;
    });
    fields.kind.onchange=update;update();
    $("#watch-close").onclick=()=>$("#modal").close();
    if(old)$("#watch-remove").onclick=e=>{
      const button=e.currentTarget;
      button.textContent="确认取消关注";
      button.onclick=()=>action(()=>save({action:"remove",site_host:host,item_id:id},form));
    };
    form.onsubmit=e=>{
      e.preventDefault();
      const payload=Object.fromEntries(new FormData(form));
      payload.site_host=fields.site_host.value;payload.action="save";
      if(payload.rank_limit)payload.rank_limit=Number(payload.rank_limit);
      if(payload.price_drop)payload.price_drop=Number(payload.price_drop);
      if(!fixed&&find(payload.site_host,payload.item_id)){
        edit(payload.item_id,"",payload.site_host);toast("此商品已关注，可直接修改");return;
      }
      action(()=>save(payload,form));
    };
    (fixed?fields.kind:fields.item_id).focus();
  }
  function delta(e,d){
    if(e.type==="data")return "需核实";
    const val=v=>v==null?"—":["price","check"].includes(e.type)?money(v):"#"+num(v);
    return val(d.before)+" → "+val(d.after);
  }
  function eventRow(e){
    const d=e.details[0],expanded=selectedEvent===e.id;
    const type=labels[e.kind]||"数据";
    return `<article class="wd-event"><button class="wd-line" data-expand="${e.id}" aria-expanded="${expanded}" aria-controls="wd-e-${e.id}">
      <span class="wd-chip ${esc(e.kind||"data")}">${type}</span>
      <span class="wd-name"><strong>${esc(e.title)}</strong><small>${esc(e.name)}${e.item_id?" · "+esc(e.item_id):""}</small></span>
      <span class="wd-key">${esc(d.keyword)}${e.details.length>1?" 等 "+e.details.length+" 条":""}</span>
      <strong class="wd-value ${e.type==="rank"?"wd-loss":""}">${delta(e,d)}</strong><span class="wd-when">${captureTime(e.at)}</span><span class="wd-caret">${expanded?"▴":"▾"}</span></button>
      <div class="wd-evidence" id="wd-e-${e.id}" ${expanded?"":"hidden"}>${expanded?e.details.map((v,n)=>`<div class="wd-evidence-row"><div><b>${esc(v.keyword)} · ${delta(e,v)}</b>
        <small>${v.previous_at?date(v.previous_at)+" → ":""}${date(v.at)} · ${esc(scopeLabel(v))}</small>
        <small>${esc(v.reason)}</small></div>
        <div class="wd-actions">${e.type==="data"?`<button class="btn small" data-log="${n}">查看任务</button>`:
          `<button class="btn small" data-evidence="${n}">${v.keyword_id?"查看趋势":"查看榜单"}</button>`}</div></div>`).join(""):""}
        <div class="wd-actions">${e.status==="new"?'<button class="btn primary small" data-mark="read">标记已看</button><button class="btn small" data-mark="snooze">今天不再提醒</button>':'<button class="btn small" data-mark="unread">恢复待查看</button>'}</div>
      </div></article>`;
  }
  function favorites(){
    const list=items.filter(x=>(!kind||kind===x.kind)&&(!group||group===x.group)&&[x.name,x.item_id,x.note,x.group].join(" ").toLowerCase().includes(filter.trim().toLowerCase()));
    const options=(values,current)=>values.map(([id,label])=>`<option value="${esc(id)}" ${id===current?"selected":""}>${esc(label)}</option>`).join("");
    return `<div class="wd-actions wd-filter">
      <input class="input" type="search" id="wd-search" value="${esc(filter)}" placeholder="${deskText("搜索名称、编号或备注","Search name, ID or note")}" aria-label="${deskText("搜索关注商品","Search watchlist")}">
      <select class="input" id="wd-category" aria-label="${deskText("按商品类型筛选","Filter by type")}"><option value="">${deskText("全部类型","All types")}</option>${options(Object.entries(labels),kind)}</select>
      <select class="input" id="wd-group" aria-label="${deskText("按分组筛选","Filter by group")}"><option value="">${deskText("全部分组","All groups")}</option>${options(groupNames().map(g=>[g,g]),group)}</select>
      <button type="button" class="btn small" data-add-watch>${deskText("＋ 关注商品","+ Watch product")}</button></div>`+
      paginate(list,x=>`<div class="wd-favorite">
        <span class="wd-chip ${esc(x.kind)}">${labels[x.kind]}</span><span class="wd-name"><strong>${esc(x.name)}</strong><small>${siteName(x.site_host)} · ${esc(x.item_id)} · ${esc(x.group||deskText("未分组","Ungrouped"))}</small></span>
        <span class="wd-note">${esc(x.note||"")}</span>
        <div class="wd-actions"><a class="row-action" data-wd-product="${x.site_host}" href="/product/${x.item_id}">${deskText("产品追踪 ↗","Track product ↗")}</a>${star(x.item_id,x.name,x.site_host)}</div></div>`,
        items.length?deskText("没有符合筛选条件的商品。","No products match the filters."):deskText("在商品列表点击「☆ 关注」，或在这里添加 Item ID。","Click ☆ Watch in a product list or add an Item ID here."));
  }
  function paginate(rows,render,empty){
    if(!rows.length)return `<div class="wd-empty">${empty}</div>`;
    const size=8,max=Math.ceil(rows.length/size);
    page=Math.min(page,max);
    return rows.slice((page-1)*size,page*size).map(render).join("")+(max>1?`<div class="wd-actions wd-pager"><button class="row-action" data-step="-1" ${page===1?"disabled":""}>${deskText("上一页","Previous")}</button> ${page} / ${max} <button class="row-action" data-step="1" ${page===max?"disabled":""}>${deskText("下一页","Next")}</button></div>`:"");
  }
  function paint(){
    const box=$("#watch-hub");
    if(!box)return;
    if(!data){
      box.innerHTML=failed?`<div class="wd-empty">${deskText("关注列表暂时无法加载。","Watchlist unavailable. ")}<button class="row-action" data-refresh>${deskText("重新加载","Retry")}</button></div>`:`<div class="wd-empty">${deskText("正在读取今日关注…","Loading watchlist…")}</div>`;
      box.onclick=e=>{if(e.target.closest("[data-refresh]")&&!pending)load();};
      return;
    }
    const events=data.events;
    const tabs=[["new",deskText("待查看","Unread")],["read",deskText("已查看","Read")],["snoozed",deskText("已静音","Muted")],["items",deskText("我的关注","Watching")]];
    const count=t=>t==="items"?items.length:events.filter(e=>e.status===t).length;
    const empty=tab==="new"?items.length?deskText("今日暂无待查看提醒。变化以已保存的可比快照为准。","No unread alerts today. Changes use comparable snapshots."):deskText("从关键词表或 TOP100 关注商品，查看排名、降价和进出榜提醒。","Watch products from keyword or Top 100 lists to see changes in rank, price and visibility."):tab==="read"?deskText("今天还没有已查看的提醒。","No alerts read today."):deskText("今天没有已静音的提醒。","No alerts muted today.");
    box.innerHTML=`<div class="wd-head">
      <div class="wd-actions"><h2>${deskText("今日关注","Watchlist")}</h2><span class="wd-caption">${esc(data.date)} · ${deskText("北京时间","Beijing time")} · ${data.latest_at?deskText("关键词最近完整采集 ","Last complete snapshot ")+date(data.latest_at):deskText("暂无完整关键词快照","No complete snapshots")}</span></div>
      <div class="wd-actions"><button type="button" class="row-action" data-briefing>${deskText("经营简报 →","Daily briefing →")}</button><button type="button" class="row-action" data-refresh>${deskText("↻ 刷新","↻ Refresh")}</button><button type="button" class="row-action" aria-expanded="${!collapsed}" data-collapse>${collapsed?deskText("展开","Expand"):deskText("收起","Collapse")}</button></div>
      </div><div class="wd-tabs">${tabs.map(([v,label])=>`<button type="button" data-wd-tab="${v}" aria-pressed="${v===tab&&!collapsed}">${label} <b>${count(v)}</b></button>`).join("")}</div>
      ${failed?'<div class="wd-empty">未能刷新，暂时显示上次结果。</div>':""}
      ${collapsed?"":tab==="items"?favorites():paginate(events.filter(e=>e.status===tab),eventRow,empty)}`;
    $("[data-briefing]",box).onclick=()=>setView("briefing");
    const search=$("#wd-search");
    if(search){
      search.oninput=e=>{
        if(e.isComposing)return;
        const pos=search.selectionStart;
        filter=search.value;page=1;paint();
        $("#wd-search").focus({preventScroll:true});$("#wd-search").setSelectionRange(pos,pos);
      };
      $("#wd-category").onchange=e=>{kind=e.target.value;page=1;paint();};
      $("#wd-group").onchange=e=>{group=e.target.value;page=1;paint();};
    }
    for(const a of $$("[data-wd-product]",box))dashboardRoutes.link(a,path=>{
      const item=dashboardRoutes.read(path).item;
      setView("product",item);
    });
    box.onclick=e=>{
      const b=e.target.closest("button");
      if(!b||working)return;
      const d=b.dataset;
      const event=events.find(rec=>rec.id===selectedEvent);
      if(d.wdTab){tab=d.wdTab;page=1;collapsed=false;selectedEvent="";}
      else if(d.step)page+=Number(d.step);
      else if(d.expand)selectedEvent=selectedEvent===d.expand?"":d.expand;
      else if(d.collapse!==undefined)collapsed=!collapsed;
      else if(d.refresh!==undefined)return load();
      else if(d.addWatch!==undefined)return edit();
      else if(d.mark&&event)return action(()=>save({action:d.mark,id:event.id}));
      else if(d.log!==undefined&&event)return action(()=>showLog(event.details[Number(d.log)].run_id));
      else if(d.evidence!==undefined&&event){
        const row=event.details[Number(d.evidence)];
        if(row.keyword_id)return openTrend(row,event.item_id,true);
        top100View.choose(row.run_id);setView("top100");return;
      }else return;
      paint();
      if(d.expand)$(`[data-expand="${d.expand}"]`,box)?.focus({preventScroll:true});
      if(d.wdTab)$(`[data-wd-tab="${tab}"]`,box)?.focus({preventScroll:true});
    };
  }
  function mount(){
    if(!$("#watch-hub"))return;
    paint();
    if(!pending&&(stale||newDay()||!data))load();
  }
  function openTrend(row,item,all=false){
    const origin=view==="overview"?overviewPosition():null;
    kid=row.keyword_id;
    resetHistory(row.scope||[row.site_host,row.sort,row.zip_code].join("|"));
    if(all||row.status==="outside")period="all";
    if(row.zip_code==="unknown")historySnapshot=row.run_id&&row.status!=="outside"?row.run_id:row.last_seen_id;
    if(view!=="product"||iid!==item)setView("product",item,false,origin);
    else action(async()=>{await loadDashboard();$("#watch-matrix")?.scrollIntoView({block:"start"});});
    if(state.keywords.some(k=>k.id===kid))rememberDashboard().catch(e=>toast(e.message,true));
  }
  function rank(current,previous){
    if(current==null)return "—";
    const delta=previous==null?null:previous-current;
    return `<b>#${num(current)}</b>${delta==null?"":`<small class="${delta<0?"wd-loss":"wd-plus"}">${delta===0?"持平":(delta>0?"↑ ":"↓ ")+num(Math.abs(delta))}</small>`}`;
  }
  async function matrix(box,item,range){
    if(!box)return;
    const query=new URLSearchParams({item_id:item,period:range});
    let rows;
    try{rows=(await api("/api/watch/product?"+query)).rows;}
    catch(e){
      if(box.isConnected){
        box.innerHTML='<div class="wd-empty">无法读取关键词排名 <button class="row-action">重试</button></div>';
        $("button",box).onclick=()=>matrix(box,item,range);
      }
      return;
    }
    if(!box.isConnected)return;
    let offset=0;
    const words=new Set(rows.map(r=>r.keyword_id));
    const other=new Set(rows.filter(r=>r.keyword_id!==kid).map(r=>r.keyword_id)).size;
    const hint=!dashboard?.detail?.latest&&other?`当前快照未观测到 · 另有 ${other} 个关键词有记录`:`${words.size} 个关键词`;
    const summary=words.size?`${hint} · ${rows.length} 个分组${rows.some(r=>r.status==="outside")?" · 含其他时段记录":""}`:"该账号还没有此商品的关键词快照";
    const chunk=8;
    function render(){
      const pages=Math.max(1,Math.ceil(rows.length/chunk));
      box.innerHTML=`<div class="wd-head"><div class="wd-actions"><h2>多关键词排名</h2><span class="wd-caption">${summary}</span></div>
        ${pages>1?`<div class="wd-actions"><button class="row-action" data-page="-1" ${!offset?"disabled":""}>上一页</button> ${offset+1} / ${pages} <button class="row-action" data-page="1" ${offset+1===pages?"disabled":""}>下一页</button></div>`:""}</div>
      ${rows.length?`<div class="table-scroll"><table class="data-table wd-matrix"><thead><tr><th>关键词 / 历史分组</th><th>自然排名</th><th>展示排名</th><th>本次快照 · 北京时间</th><th>最后出现</th><th>操作</th></tr></thead>
        <tbody>${rows.slice(offset*chunk,(offset+1)*chunk).map((r,n)=>{
          const current=r.keyword_id===kid&&hostNow()===r.site_host&&r.sort===dashboard?.context.sort&&r.zip_code===dashboard?.context.zip_code;
          return `<tr ${current?'class="wd-current"':""}><td><strong>${esc(r.keyword)}</strong> ${current?'<span class="wd-chip mine">当前</span>':""}<small>${esc(scopeLabel(r))}</small></td>
            <td>${rank(r.organic_rank,r.previous_organic_rank)}</td><td>${rank(r.rank,r.previous_rank)}</td>
            <td>${r.at?snapshotLabel(r.at):"范围内暂无快照"}<small>${esc(r.reason||(r.previous_at?"对比 "+snapshotLabel(r.previous_at):""))}</small></td>
            <td><button class="row-action" data-seen="${n}">${snapshotLabel(r.last_seen_at)} ↗</button></td>
            <td><button type="button" class="row-action" data-switch-key="${r.keyword_id}" data-n="${n}">${r.status==="outside"?"全部时间":"查看趋势"} →</button></td></tr>`;
        }).join("")}</tbody></table></div>`:""}`;
      for(const b of $$("[data-page]",box))b.onclick=()=>{offset+=Number(b.dataset.page);render();};
      for(const b of $$("[data-switch-key]",box))b.onclick=()=>openTrend(rows[Number(b.dataset.n)+offset*chunk],item);
      for(const b of $$("[data-seen]",box))b.onclick=()=>action(async()=>{
        const row=rows[Number(b.dataset.seen)+offset*chunk];
        const info=await api("/api/watch/observation?"+new URLSearchParams({item_id:item,run_id:row.last_seen_id}));
        if(!box.isConnected)return;
        modal("最后出现的快照",row.keyword+" · "+snapshotLabel(row.last_seen_at)+"（北京时间）",
          `<div class="wd-proof"><b>${esc(info.name||item)}</b><p>${esc(scopeLabel(row))} · Item ${item}</p>
          <p>自然排名 ${num(info.organic_rank)} · 展示排名 ${num(info.rank)} · 价格 ${money(info.price)}</p>
          <p>第 ${num(info.page)} 页 · 第 ${num(info.position)} 个位置${info.sponsored?" · 广告位":""}</p></div>`);
      });
    }
    render();
  }
  document.addEventListener("click",event=>{
    const el=event.target.closest("[data-watch-item]");
    if(!el||working)return;
    action(async()=>{
      if(!data||failed)await load(!!$("#watch-hub"));
      if(failed)throw Error("请刷新关注列表后重试。");
      if(el.isConnected)edit(el.dataset.watchItem,el.dataset.watchName,el.dataset.watchHost);
    });
  });
  window.addEventListener("top100-change",()=>{stale=true;});
  return {star,mount,route,matrix,hostNow,newDay,invalidate,find,items:()=>items};
})();
