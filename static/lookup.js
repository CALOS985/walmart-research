"use strict";
// A single focus-managed dialog. Terms and results live only for the open dialog.
globalThis.lookupDesk=(()=>{
  const kinds={module:"功能",keyword:"关键词",product:"商品",top100:"榜单",voc:"评论",report:"报告"};
  const aliases={
    overview:"搜索排名 overview",keywords:"关键词 计划 schedule",agent:"ai chat 对话 模型",jobs:"历史 采集 任务",
    reports:"AI 调研 报告 导出 word excel pdf",briefing:"日报 周报 预警 邮件 通知",compare:"对比 产品",
    product:"商品 趋势 item id",opportunities:"机会 分析 选品",top100:"TOP 100 排行榜",
    "voc-compare":"竞品 评论 差评 趋势 痛点",voc:"VOC 评论 评价 语义分析",wfs:"物流 费用",ads:"广告 利润",
    help:"帮助 说明",settings:"配置 设置"
  };
  const magnify='<svg width="17" height="17" stroke="currentColor" fill="none" viewBox="0 0 24 24" stroke-width="2" aria-hidden="true"><circle cx="10" cy="10" r="7"/><path d="m15 15 6 6" stroke-linecap="round"/></svg>';
  const star='<svg width="17" height="17" stroke="currentColor" fill="none" viewBox="0 0 24 24" stroke-width="1.7" stroke-linejoin="round" aria-hidden="true"><path d="M12 2.7l2.9 6 6.7 1-4.8 4.6 1.1 6.6-5.9-3.1-5.9 3.1 1.1-6.6-4.8-4.6 6.7-1Z"/></svg>';
  const key=r=>[r.kind,r.id,r.site_host].join("/");
  const ref=r=>({kind:r.kind,id:r.id,site_host:r.site_host});
  const request=payload=>api("/api/lookup",payload);
  const title=r=>r.kind==="module"?(r.id==="sorftime"?"Sorftime 工作台":labels[r.id]):r.title;
  const pageOf=r=>r.kind==="keyword"?"overview":r.kind==="report"?"reports":r.kind==="module"?r.id:r.kind;
  const modules=()=>$$('.dashboard-sidebar a[data-view],.dashboard-sidebar a[href="/sorftime/"]')
    .map(link=>({kind:"module",id:link.dataset.view||"sorftime"}));
  const info=r=>[r.site_host?siteName(r.site_host):"",r.note,r.at?snapshotLabel(r.at):""].filter(Boolean).join(" · ");
  function highlight(text,term){
    const i=term?text.toLowerCase().indexOf(term):-1;
    if(i<0)return esc(text);
    return esc(text.slice(0,i))+"<mark>"+esc(text.slice(i,i+term.length))+"</mark>"+esc(text.slice(i+term.length));
  }
  let active=null, visits=Promise.resolve(), timer;
  function track(kind,id,site_host){
    const row={kind,id:String(id),site_host};
    if(!id||pageOf(row)!==view||(active&&key(active)===key(row)))return;
    active=row;
    clearTimeout(timer);
    timer=null;
    // Keep calculators local. The landing page records a keyword only once loaded.
    if(kind==="module"&&["ads","wfs","overview"].includes(id))return;
    timer=setTimeout(()=>saveVisit(row),400);
  }
  function saveVisit(row){
    clearTimeout(timer);timer=null;
    visits=visits.then(()=>request({action:"visit",...ref(row)})).catch(()=>{});
  }
  function trackDashboard(){
    if(view==="product"&&iid&&dashboard?.detail)track("product",iid,dashboard.context.site_host);
    else if(view==="overview"&&kid)track("keyword",kid);
    else track("module",view);
  }
  function install(){
    if(!$("#lookup-open")){
      const button=document.createElement("button");
      button.id="lookup-open";
      button.type="button";
      button.className="btn small";
      button.setAttribute("aria-label","全局搜索、收藏夹和最近访问");
      button.setAttribute("aria-keyshortcuts","Control+k Meta+k");
      const shortcut=/Mac|iPad|iPhone/.test(navigator.platform)?"⌘ K":"Ctrl K";
      button.title="全局搜索 · 收藏夹 · 最近访问  "+shortcut;
      button.innerHTML=magnify+'<span>搜索</span><kbd>'+shortcut+'</kbd>';
      button.onclick=open;
      $(".top-right").prepend(button);
      document.addEventListener("keydown",e=>{
        if((e.ctrlKey||e.metaKey)&&!e.altKey&&!e.shiftKey&&e.key.toLowerCase()==="k"&&!e.isComposing){
          if($("dialog[open]:not(#lookup-panel)"))return;
          e.preventDefault();
          if(e.repeat)return;
          const panel=$("#lookup-panel[open]");
          if(panel)panel.close();else open();
        }
      });
    }
    track("module",view);
  }
  function open(){
    if($("dialog[open]"))return;
    // The native close event is deferred until the next frame.
    $("#lookup-panel")?.remove();
    const dialog=document.createElement("dialog");
    dialog.id="lookup-panel";
    dialog.setAttribute("aria-label","全局搜索");
    dialog.innerHTML=`<div class="lk-frame">
      <div class="lk-head">${magnify}<input type="search" id="lk-query" placeholder="搜索关键词、商品、Item ID、榜单、报告或功能" aria-label="全局搜索" autocomplete="off" maxlength="200" autofocus aria-controls="lk-results">
      <button type="button" id="lk-close" aria-label="关闭全局搜索" title="关闭 (Esc)">关闭</button></div>
      <div class="lk-tabs">
        <button data-lk-tab="all">全部</button><button data-lk-tab="favorite">收藏夹</button><button data-lk-tab="recent">最近访问</button>
        <select id="lk-category" class="input" aria-label="搜索类型"><option value="">全部类型</option>
        ${Object.entries(kinds).map(([k,t])=>`<option value="${k}">${t}</option>`).join("")}</select></div>
      <div class="lk-meta"><span id="lk-state" role="status"></span><button type="button" id="lk-here" hidden></button>
        <button type="button" id="lk-clear" hidden></button></div>
      <div id="lk-results"></div>
      <div class="lk-foot"><span>↑ ↓ 选择　Enter 打开　Esc 关闭</span><span>仅当前账号可见 · 不保存搜索词</span></div>
    </div>`;
    document.body.append(dialog);
    const field=$("#lk-query"),panel=$("#lk-results"),category=$("#lk-category");
    const status=$("#lk-state"),here=$("#lk-here"),clear=$("#lk-clear");
    let tab="all",data=null,rows=[],current=0,seq=0,debounce,busy=false,openAfter=false;
    const live=()=>dialog.isConnected&&dialog.open;
    const starred=r=>data.favorite.some(x=>key(x)===key(r));
    const pagesAvailable=modules();
    const allowed=r=>r.kind!=="module"||pagesAvailable.some(x=>x.id===r.id);
    function display(msg){
      status.textContent=msg;
      clear.hidden=true;here.hidden=true;
      panel.innerHTML="";
    }
    function select(index,scroll=true){
      if(!rows.length)return;
      current=(index+rows.length)%rows.length;
      for(const b of $$("[data-lk-open]",panel))b.classList.toggle("lk-active",+b.dataset.lkOpen===current);
      const chosen=$("[data-lk-open].lk-active",panel);
      if(!chosen)return;
      field.setAttribute("aria-activedescendant",chosen.id);
      if(scroll)chosen.closest(".lk-item").scrollIntoView({block:"nearest"});
    }
    function paint(groups,term){
      rows=[];
      const ids=new Set();
      let html="";
      for(const [heading,items] of groups){
        const list=items.filter(r=>{
          if(!allowed(r)||ids.has(key(r)))return false;
          ids.add(key(r));return true;
        });
        if(!list.length)continue;
        html+=`<h3>${heading}</h3>`;
        for(const r of list){
          const i=rows.length,label=esc(title(r)),saved=starred(r),caption=esc(info(r));
          rows.push(r);
          html+=`<div class="lk-item">
            <button type="button" data-lk-open="${i}" id="lk-item-${i}" title="${label}"><span class="lk-tag">${kinds[r.kind]}</span><span>
              <strong>${highlight(title(r),term)}</strong>${caption?`<small>${highlight(info(r),term)}</small>`:""}</span></button>
            <button type="button" data-lk-star="${i}" aria-label="${saved?"取消收藏":"收藏"} ${label}" aria-pressed="${saved}" title="${saved?"取消收藏":"收藏"}">${star}</button>
            ${tab==="recent"?`<button type="button" data-lk-forget="${i}" aria-label="移除访问记录 ${label}" title="移除访问记录">×</button>`:""}</div>`;
        }
      }
      panel.innerHTML=html||`<div class="lk-empty">${term?"没有匹配结果。试试 Item ID 或更短的关键词。":tab==="favorite"?"点击结果旁的星标，将常用记录加入收藏夹。":tab==="recent"?"暂无最近访问记录。":"请输入关键词，或切换搜索类型。"}</div>`;
      current=Math.min(current,Math.max(rows.length-1,0));
      select(current,false);
      status.textContent=term?(rows.length+" 项匹配"+(tab==="all"&&!category.value?" · 可按类型查看更多":"")):
        (tab==="favorite"?`已收藏 ${data.favorite.length} / 100 项`:tab==="recent"?"保留最近 20 项":"快速访问");
      clear.hidden=tab==="all"||!!term||!!category.value||!rows.length;
      clear.textContent=tab==="favorite"?"清空收藏夹":"清空访问记录";
      here.hidden=tab!=="all"||!!term||!active;
      if(!here.hidden){
        const on=starred(active);
        here.innerHTML=star+(on?"取消收藏当前":"收藏当前")+kinds[active.kind];
        here.setAttribute("aria-pressed",String(on));
      }
    }
    function update(wait=false,keep=false){
      const term=field.value.trim().toLowerCase(),kind=category.value;
      const n=++seq;
      clearTimeout(debounce);
      field.removeAttribute("aria-activedescendant");
      if(!keep){current=0;panel.scrollTop=0;}
      if(data)openAfter=false;
      for(const el of $$("[data-lk-tab]",dialog))el.setAttribute("aria-pressed",el.dataset.lkTab===tab);
      if(!data)return;
      const match=r=>(!kind||r.kind===kind)&&[title(r),r.kind==="module"?r.id+" "+(aliases[r.id]||""):"",info(r)].join(" ").toLowerCase().includes(term);
      if(tab!=="all"){
        paint([[tab==="favorite"?"我的收藏":"最近打开",data[tab].filter(match)]],term);return;
      }
      const pages=pagesAvailable.filter(match);
      if(!term||kind==="module"){
        paint([["最近访问",term?[]:data.recent.filter(match).slice(0,5)],["收藏夹",term?[]:data.favorite.filter(match).slice(0,5)],["功能模块",pages]],term);return;
      }
      rows=[];
      display("搜索中…");
      debounce=setTimeout(async()=>{
        try{
          const res=await request({action:"search",q:field.value.trim(),category:kind});
          if(!live()||n!==seq)return;
          const groups=[["功能模块",pages],...Object.keys(kinds).slice(1).map(k=>[kinds[k],res.items.filter(r=>r.kind===k)])];
          paint(groups,term);
          if(openAfter&&rows.length)doing(()=>choose(rows[0]));
        }catch(e){if(live()&&n===seq)display(e.message);}
      },wait?190:0);
    }
    async function doing(task){
      if(busy)return;
      busy=true;
      dialog.setAttribute("aria-busy","true");
      try{await task();}
      catch(e){if(live())status.textContent=e.message;else toast(e.message,true);}
      finally{busy=false;dialog.removeAttribute("aria-busy");}
    }
    async function modify(args){
      await request(args);
      if(!live())return;
      data=await request();
      if(!live())return;
      field.focus();
      update(false,true);
    }
    function toggle(r){return modify({...ref(r),action:starred(r)?"unfavorite":"favorite"});}
    async function choose(row){
      if(!row)return;
      const r=row.kind==="module"?row:await request({action:"resolve",...ref(row)});
      if(!live())return;
      if(r.keyword_id&&!historyKeywords().some(k=>k.id===r.keyword_id))await refreshState();
      if(!live())return;
      if(r.keyword_id&&!historyKeywords().some(k=>k.id===r.keyword_id))throw Error("关键词已更新，请刷新后重试。");
      dialog.close();
      if(r.kind==="module"){
        if(r.id==="sorftime"){$('a[href="/sorftime/"]')?.click();return;}
        if(r.id!==view||iid)setView(r.id);
        return;
      }
      if(r.kind==="keyword"||r.kind==="product"){
        const origin=view==="overview"?overviewPosition():null;
        kid=r.keyword_id;
        resetHistory(r.scope);
        period="all";
        historySnapshot=r.snapshot;
        setView(pageOf(r),r.kind==="product"?r.id:"",false,origin);
        if(view===pageOf(r))rememberDashboard().catch(e=>toast(e.message,true));
        return;
      }
      if(r.kind==="voc")vocView.choose(r.id);
      if(r.kind==="top100")top100View.choose(r.id);
      if(r.kind==="report")reportDesk.seed({id:r.id});
      setView(pageOf(r));
    }
    field.oninput=()=>update(true);
    category.onchange=()=>{field.focus();update();};
    field.onkeydown=e=>{
      if(e.isComposing)return;
      if(e.key==="ArrowDown"||e.key==="ArrowUp"){
        e.preventDefault();select(current+(e.key==="ArrowDown"?1:-1));
      }
      if(e.key==="Enter"){
        e.preventDefault();
        if(!rows.length&&field.value.trim())openAfter=true;
        else if(!e.repeat)doing(()=>choose(rows[current]));
      }
    };
    dialog.addEventListener("keydown",e=>{
      if(e.key==="Escape"&&!e.isComposing&&!e.defaultPrevented){e.preventDefault();dialog.close();}
    });
    dialog.onclick=e=>{
      if(e.target===dialog){dialog.close();return;}
      const btn=e.target.closest("button");
      if(!btn)return;
      const d=btn.dataset;
      if(btn.id==="lk-close"){dialog.close();return;}
      if(d.lkTab){tab=d.lkTab;field.focus();update();return;}
      if(!data)return;
      if(btn===clear){
        const bucket=tab;
        if(window.confirm("确认"+clear.textContent+"？已保存的调研数据将保留。"))doing(()=>modify({action:"clear",bucket}));
      }else if(btn===here)doing(()=>toggle(active));
      else if(d.lkOpen!=null)doing(()=>choose(rows[d.lkOpen]));
      else if(d.lkStar!=null)doing(()=>toggle(rows[d.lkStar]));
      else if(d.lkForget!=null)doing(()=>modify({action:"forget",...ref(rows[d.lkForget])}));
    };
    dialog.onclose=()=>{clearTimeout(debounce);dialog.remove();};
    dialog.showModal();
    field.focus();
    display("正在读取快捷入口…");
    if(timer&&active)saveVisit(active);
    visits.then(async()=>{
      if(!live())return;
      data=await request();
      if(live()){
        const commit=openAfter&&field.value.trim();
        update();
        if(commit&&rows.length)doing(()=>choose(rows[0]));
        else if(commit)openAfter=true;
      }
    }).catch(e=>{if(live())display(e.message);});
  }
  return {install,track,trackDashboard,open};
})();
