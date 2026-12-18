"use strict";

// Store account-scoped rules, never a snapshot or a product list. Only the
// selected view id is remembered in this tab. Display settings are independent of exports.
globalThis.savedViews=(()=>{
  const columns={
    overview:[[2,"采集日期"],[5,"价格"],[6,"库存参考"],[7,"评分"],[8,"评论和评分人数"],[9,"位置"],[10,"指标来源"]],
    top100:[[3,"当前价 / 原价"],[4,"库存参考"],[5,"评分"],[6,"销量标"],[7,"加购标"],[8,"抢购进度"],[9,"详情"]]
  };
  const kinds=[["","全部商品"],["any","全部已关注"],["mine","自家"],["rival","竞品"],["candidate","候选"]];
  const stocks=[["","全部库存"],["known","已有库存参考"],["missing","缺少库存参考"],["positive","库存参考大于 0"],["zero","库存参考为 0"]];
  const sorts=t=>[["","排名从前到后"],...(t==="overview"?[["organic","自然排名从前到后"]]:[]),
    ["price","价格从低到高"],["-price","价格从高到低"],["-rating","评分从高到低"],
    ["-reviews","评分人数从多到少"],["-stock","库存参考从多到少"],["stock","库存参考从少到多"]];
  const label=(options,value)=>options.find(([k])=>k===value)?.[1];
  const oneOf=(value,options)=>label(options,value)?value:"";
  const text=(s,n)=>typeof s==="string"?s.slice(0,n):"";
  const number=(v,min=0)=>v!==""&&typeof v==="string"&&Number.isFinite(Number(v))&&Number(v)>=min?String(Number(v)):"";
  function normalize(table,v={}){
    const native=table==="top100";
    return {table,search:text(v.search,500),scope:native&&v.scope==="all"?"all":"first",
      filter:native&&["sales","cart","pending","failed","missing-inventory"].includes(v.filter)?v.filter:"",
      kind:oneOf(v.kind,kinds),group:text(v.group,40),min:number(v.min),max:number(v.max),
      rank:number(v.rank,1),stock:oneOf(v.stock,stocks),sort:oneOf(v.sort,sorts(table)),
      hidden:columns[table].map(([i])=>i).filter(i=>Array.isArray(v.hidden)&&v.hidden.includes(i))};
  }
  const state=table=>({table,id:"",rules:normalize(table),tabKey:"savedView."+table,ready:false});
  const tables={overview:state("overview"),top100:state("top100")};
  const shown=s=>s.root?.isConnected;
  const watchSignature=()=>JSON.stringify(watchDesk.items().map(w=>[w.site_host,w.item_id,w.group,w.kind]));
  let entries=[],loading=null,loaded=false,unavailable=false,saving=false;
  const entry=(s,id=s.id)=>entries.find(e=>e.data?.table===s.table&&e.id===id);
  const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
  async function load(){
    if(loaded)return;
    if(!loading)loading=api("/api/workspace?section=views").then(result=>{
      entries=result.entries; loaded=true; unavailable=false;
    }).catch(()=>{unavailable=true;}).finally(()=>{loading=null;});
    await loading;
  }
  async function init(s){
    if(s.initializing)return;
    s.initializing=true;
    await load();
    const stored=await browserPrefs.get(s.tabKey).catch(()=>({}));
    s.initializing=false;
    s.ready=loaded;
    if(!shown(s))return;
    const restore=entry(s,stored[s.tabKey]);
    // A first response must not erase edits made while the list was loading.
    if(restore&&!s.edited)apply(s,restore.id,restore.data);
    else paint(s);
  }
  function apply(s,id,rules){
    s.id=id;s.rules=normalize(s.table,rules);
    browserPrefs.set({[s.tabKey]:id}).catch(()=>{});
    if(!shown(s))return;
    s.write(s.rules);
    s.render();
  }
  function filter(table,rows){
    const s=tables[table],v=s.rules,top=table==="top100";
    if(v.kind||v.group)s.watchSignature=watchSignature();
    const host=top?"www.walmart.com":dashboard?.context?.site_host;
    const stock=r=>top?r.orderLimit:r.order_limit;
    const matched=rows.filter(r=>{
      if(v.kind||v.group){
        const w=watchDesk.find(host,String(top?r.itemId:r.item_id));
        if(!w||v.kind&&v.kind!=="any"&&w.kind!==v.kind||v.group&&v.group!==w.group)return false;
      }
      if(v.min&&(r.price==null||r.price<+v.min)||v.max&&(r.price==null||r.price>+v.max))return false;
      const rank=top?r.rank:r.organic_rank;
      if(v.rank&&(rank==null||rank>+v.rank))return false;
      if(v.stock==="positive")return stock(r)>0;
      if(v.stock==="zero")return stock(r)===0;
      if(v.stock==="known")return stock(r)!=null;
      if(v.stock==="missing")return stock(r)==null;
      return true;
    });
    if(v.sort){
      const key=v.sort.replace(/^-/,"");
      const val=r=>key==="organic"?r.organic_rank:key==="reviews"?(top?r.reviews:r.rating_count):key==="stock"?stock(r):r[key];
      const sign=v.sort.startsWith("-")?-1:1;
      matched.sort((a,b)=>{
        const x=val(a),y=val(b);
        return x==null||y==null?Number(x==null)-Number(y==null):(x-y)*sign;
      });
    }
    s.count=matched.length;
    s.natural=!top&&(v.sort==="organic"||v.rank)?new Map(matched.map(r=>[r.item_id,r.organic_rank])):null;
    return matched;
  }
  function description(v){
    const values=[v.kind&&label(kinds,v.kind),v.group,
      v.min&&"价格 ≥ "+money(+v.min),v.max&&"价格 ≤ "+money(+v.max),
      v.rank&&(v.table==="overview"?"自然前 ":"榜单前 ")+v.rank,
      v.stock&&label(stocks,v.stock),v.sort&&label(sorts(v.table),v.sort),
      v.hidden.length?"隐藏 "+v.hidden.length+" 列":""];
    return values.filter(Boolean).join(" · ");
  }
  const options=(pairs,value)=>pairs.map(([k,v])=>`<option value="${esc(k)}" ${k===value?"selected":""}>${esc(v)}</option>`).join("");
  function paint(s){
    const el=s.bar,active=entry(s);
    const list=entries.filter(e=>e.data?.table===s.table);
    const changed=active&&!same(s.rules,normalize(s.table,active.data));
    const note=description(s.rules);
    const select=$("[data-sv-picker]",el);
    const markup=options([["","默认视图"],...list.map(e=>[e.id,e.name])],s.id);
    if(s.options!==markup){select.innerHTML=markup;s.options=markup;}
    select.disabled=!s.ready||saving;
    select.value=s.id;
    $("[data-sv-edit]",el).textContent=active?"编辑视图":"保存视图";
    $("[data-sv-edit]",el).disabled=!s.ready||saving;
    $("[data-sv-retry]",el).hidden=!unavailable;
    $("[data-sv-reset]",el).hidden=!s.id&&same(s.rules,normalize(s.table));
    const caption=$(".sv-caption",el);
    caption.textContent=[changed?"已修改，尚未保存":"",note,note||active?"匹配 "+num(s.count)+" 件":""].filter(Boolean).join(" · ");
    caption.hidden=!caption.textContent;
  }
  function mount(table,root,render,read,write){
    if(!root)return;
    const s=tables[table];
    const fresh=s.root!==root;
    Object.assign(s,{root,render,read,write});
    if(fresh){
      const bar=s.bar=document.createElement("div");
      s.options="";
      bar.className="sv-bar";
      bar.innerHTML=`<label><span>我的视图</span><select class="input" aria-label="我的视图" data-sv-picker></select></label>
        <button type="button" class="btn small" data-sv-filters>筛选与排序</button>
        <button type="button" class="btn small" data-sv-edit>保存视图</button>
        <button type="button" class="row-action" data-sv-reset hidden>重置</button>
        <button type="button" class="row-action" data-sv-retry hidden>加载失败，重试</button>
        <span class="sv-caption" role="status" hidden></span>`;
      root.before(bar);
      $("[data-sv-picker]",bar).onchange=e=>{const id=e.target.value;apply(s,id,entry(s,id)?.data||{});};
      $("[data-sv-reset]",bar).onclick=()=>apply(s,"",{});
      $("[data-sv-retry]",bar).onclick=()=>init(s);
      $("[data-sv-filters]",bar).onclick=()=>edit(s,false);
      $("[data-sv-edit]",bar).onclick=()=>edit(s,true);
      // Native controls run their own filtering first, then call mount again.
      for(const id of table==="overview"?["table-search"]:["top100-search","top100-scope","top100-filter"]){
        const input=document.getElementById(id);
        input?.addEventListener(input.tagName==="SELECT"?"change":"input",()=>{
          s.edited=true;
          const field=id.split("-").pop();
          s.rules[field]=input.value;
        },true);
      }
      if(!s.ready)init(s);
    }
    // The existing pages clear their native controls when loading a snapshot.
    // Re-apply an active view after that reset without re-entering their render loops.
    const actual=normalize(table,{...s.rules,...read()});
    if(s.id&&!same(s.rules,actual)){
      const waiting=s.rules;
      queueMicrotask(()=>{
        if(s.root===root&&shown(s)&&s.rules===waiting){
          s.write(waiting);
          if(same(normalize(table,{...waiting,...read()}),waiting))s.render();
        }
      });
    }else s.rules=actual;
    root.dataset.svHidden=s.rules.hidden.join(" ");
    if(s.natural){
      for(const c of root.querySelectorAll("[data-compare]")){
        const rank=s.natural.get(c.dataset.compare);
        const tag=document.createElement("small");tag.className="sv-rank";
        tag.textContent=rank==null?"非自然位":"自然 "+num(rank);
        c.closest("tr").querySelector(".rank-number").after(tag);
      }
    }
    paint(s);
  }
  function watchChanged(){
    for(const s of Object.values(tables)){
      if(shown(s)&&(s.rules.kind||s.rules.group)&&s.watchSignature!==watchSignature())s.render();
    }
  }
  function edit(s,naming){
    if(saving)return;
    const v=s.rules,active=entry(s),top=s.table==="top100";
    const groups=new Set(watchDesk.items().map(w=>w.group).filter(Boolean));
    if(v.group)groups.add(v.group);
    const groupOptions=[["","全部分组"],...[...groups].sort((a,b)=>a.localeCompare(b,"zh")).map(g=>[g,g])];
    const select=(field,title,values)=>`<label class="field"><span>${title}</span>
      <select name="${field}" class="input">${options(values,v[field])}</select></label>`;
    const numeric=(field,title,integer=false)=>`<label class="field"><span>${title}</span>
      <input class="input" name="${field}" type="number" step="${integer?1:0.01}" min="${integer?1:0}" inputmode="${integer?"numeric":"decimal"}" value="${esc(v[field])}" placeholder="不限"></label>`;
    const target=top?"TOP100 榜单":"关键词总览";
    modal(naming?active?"编辑我的视图":"保存我的视图":"筛选、排序与展示列",target+" · 仅当前账号可见",
      `<form id="sv-editor">
        <div class="sv-fields">
          ${select("kind","关注范围",kinds)}${select("group","关注分组",groupOptions)}
          ${numeric("min","最低价格（USD）")}${numeric("max","最高价格（USD）")}
          ${numeric("rank",top?"榜单排名前 N":"自然排名前 N",true)}${select("stock","库存参考",stocks)}
          ${select("sort","排序方式",sorts(s.table))}
          <label class="field"><span>搜索商品</span><input class="input" type="search" name="search" value="${esc(v.search)}" maxlength="500" placeholder="名称或 Item ID"></label>
        </div>
        <fieldset><legend>展示列</legend><div class="sv-columns">${columns[s.table].map(([i,name])=>`<label><input class="checkbox" type="checkbox" name="column" value="${i}" ${v.hidden.includes(i)?"":"checked"}> ${name}</label>`).join("")}</div></fieldset>
        <p class="sv-help">${top?"切换快照时自动匹配，含榜单范围和角标筛选。补缺失及刷新过期按筛选结果执行，刷新选中按勾选执行，导出按榜单范围执行。":"切换快照时自动匹配。视图仅影响商品表，导出和补采仍按原范围执行。"}</p>
        <label class="field" id="sv-name-row" ${naming?"":"hidden"}><span>视图名称</span>
          <input name="view_name" class="input" value="${esc(active?.name||"")}" maxlength="50" placeholder="例如  重点竞品 · 150 美元以内" autocomplete="off"></label>
        <div class="form-actions">
          ${naming&&active?'<button class="row-action sv-delete" type="button" data-sv-delete>删除视图</button>':""}
          <button class="btn small" type="button" data-sv-cancel>取消</button>
          ${naming&&active?'<button class="btn small" type="button" data-sv-copy>另存为</button>':""}
          ${!naming&&s.ready?'<button class="btn small" type="button" data-sv-save>保存为视图</button>':""}
          <button type="submit" class="btn small primary">${naming?active?"保存修改":"保存并应用":"应用筛选"}</button>
        </div></form>`);
    const form=$("#sv-editor"),fields=form.elements;
    const name=fields.view_name;
    name.required=naming;
    $(".sv-fields",form).oninput=()=>fields.max.setCustomValidity("");
    $("[data-sv-cancel]",form).onclick=()=>$("#modal").close();
    let targetId=naming?s.id:"";
    for(const b of $$("[data-sv-copy],[data-sv-save]",form))b.onclick=()=>{
      targetId="";naming=true;
      $("#sv-name-row").hidden=false;name.required=true;name.value="";
      $("[data-sv-delete]",form)?.remove();
      b.remove();
      $('[type="submit"]',form).textContent="保存并应用";
      $("#modal-title").textContent="另存为我的视图";
      name.focus();
    };
    const del=$("[data-sv-delete]",form);
    if(del)del.onclick=()=>{
      modal("删除视图","仅删除筛选方案，保留商品、关注和历史快照。",
        `<div id="sv-remove"><p>确认删除「${esc(active.name)}」吗？</p>
        <div class="form-actions"><button class="btn" type="button" data-sv-cancel>取消</button>
        <button class="btn danger" type="button" data-sv-confirm>确认删除</button></div></div>`);
      $("[data-sv-cancel]").onclick=()=>$("#modal").close();
      $("[data-sv-confirm]").onclick=()=>mutate(s,$("#sv-remove"),{action:"delete",id:active.id,updated_at:active.updated_at});
    };
    form.onsubmit=e=>{
      e.preventDefault();
      if(fields.min.value&&fields.max.value&&fields.min.valueAsNumber>fields.max.valueAsNumber){
        fields.max.setCustomValidity("最高价格不能低于最低价格。");fields.max.reportValidity();return;
      }
      const data=normalize(s.table,{...v,...Object.fromEntries(new FormData(form)),
        hidden:$$('[name="column"]:not(:checked)',form).map(input=>Number(input.value))});
      s.edited=true;
      if(naming){
        mutate(s,form,{action:"save",id:targetId,name:name.value.trim(),data,updated_at:targetId?active.updated_at:""});
      }else{
        $("#modal").close();apply(s,s.id,data);
      }
    };
    if(naming)name.focus();
    else fields.kind.focus();
  }
  function mutate(s,element,payload){
    if(saving)return;
    action(async()=>{
      saving=true;
      for(const b of $$("button",element))b.disabled=true;
      try{
        const result=await api("/api/workspace",{section:"views",...payload});
        entries=result.entries;
        if(element.isConnected)$("#modal").close();
        const removed=payload.action==="delete";
        apply(s,removed?"":result.id,removed?{}:entry(s,result.id)?.data||payload.data);
        toast(removed?"已删除视图":"已保存并应用视图");
      }finally{
        saving=false;
        if(element.isConnected)for(const b of $$("button",element))b.disabled=false;
        for(const t of Object.values(tables))if(shown(t))paint(t);
      }
    });
  }
  return {mount,filter,watchChanged};
})();
