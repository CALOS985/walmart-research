"use strict";
// Column widths are a browser preference. Never persist selection, product ids or search text here.
globalThis.tableTools=(()=>{
  const specs={
    overview:{root:"#product-table",label:"关键词排名",left:[0,3],right:10,wide:3,
      widths:[58,108,88,330,108,144,82,144,74,116,105],min:[53,95,73,196,83,113,63,91,62,92,96]},
    top100:{root:"#top100-results",label:"榜单商品",left:[0,1],wide:1,
      widths:[85,380,116,152,148,100,100,108,92],min:[81,205,88,114,92,75,75,80,75]},
    keywords:{root:"#keyword-list",label:"关键词列表",left:[0],right:5,wide:2,
      widths:[225,100,260,134,134,245],min:[128,82,132,93,93,196]},
    jobs:{root:'#main[data-active-view="jobs"] #view-content > .panel:has(#refresh-jobs)',label:"采集记录",left:[0],right:7,wide:6,
      widths:[186,105,99,136,125,107,252,180],min:[115,82,81,90,97,77,124,136]}
  };
  const max=720;
  const selector=Object.values(specs).map(s=>s.root+" > .table-scroll").join(",");
  const desktop=matchMedia("(min-width:701px)");
  const active=new Map();
  const position=new Map();
  const session=new Map();
  let observer;
  function prefs(key){
    if(session.has(key))return session.get(key);
    try{
      const value=JSON.parse(localStorage.getItem(key));
      if(Array.isArray(value?.widths))return value;
    }catch{/* Browser storage can be disabled. */}
    return {widths:[],freeze:true};
  }

  // Shrink automatic columns first, then allow horizontal scrolling. Manual widths stay exact.
  function measure(spec,manual,visible,space){
    const widths=spec.widths.map((w,i)=>!visible[i]?0:manual[i]||w);
    const sum=()=>widths.reduce((a,b)=>a+b,0);
    const auto=widths.map((_,i)=>i).filter(i=>widths[i]&&!manual[i]);
    const budget=auto.reduce((n,i)=>n+widths[i]-spec.min[i],0);
    if(space<sum()&&budget){
      const ratio=Math.min(1,(sum()-space)/budget);
      for(const i of auto)widths[i]-=Math.ceil((widths[i]-spec.min[i])*ratio);
    }
    if(space>sum()&&auto.length){
      const stretch=auto.includes(spec.wide)?spec.wide:auto.reduce((a,b)=>widths[a]>=widths[b]?a:b);
      widths[stretch]+=space-sum();
    }
    return widths;
  }

  function exportSelection(data){
    const byId=new Map(data.products.map(p=>[p.item_id,p]));
    const rows=[["Item ID","商品","展示排名","自然排名","价格 / USD","评分","文字评论","评分人数",
      "快照时间（北京）","库存参考","库存时间（北京）","库存邮编","备注"]];
    const stamp=t=>t?captureDate(t)+" "+captureTime(t):"";
    for(const selected of data.series){
      const p=byId.get(selected.item_id);
      if(!p){
        rows.push([selected.item_id,selected.name,...Array(10).fill(null),"本次快照未收录"]);
        continue;
      }
      const note=p.order_limit==null?inventoryStatusText[p.order_limit_status]||"无库存参考":"库存参考不代表销量";
      rows.push([p.item_id,p.name,p.rank,p.organic_rank,p.price,p.rating,p.review_count,p.rating_count,
        stamp(p.collected_at),p.order_limit,stamp(p.order_limit_observed_at),p.snapshot_meta?.order_limit_zip,note]);
    }
    marketDesk.exportReport("勾选商品",[{name:"所选商品",rows},{name:"快照范围",rows:[
      ["关键词",data.keyword.keyword],["站点",data.context.site_host],["排序",data.context.sort],
      ["已选商品",data.series.length],["范围","包含跨页选择及被筛选隐藏的商品。未采集的指标保留空白。"]
    ]}]);
  }
  function toolbar(kind,box){
    const bar=document.createElement("div");
    bar.className="tt-bar";
    const list=kind==="overview"||kind==="top100";
    const top=kind==="top100";
    if(list){
      const entries=top?[["compare","对比所选"],["stock","更新所选库存"],["clear","取消选择"]]:
        [["voc","对比评论"],["copy","复制 Item ID"],["export","导出所选 Excel"]];
      bar.innerHTML=`<div class="tt-selected" hidden><strong role="status"></strong>
        ${entries.map(([k,label])=>`<button type="button" class="row-action" data-tt-action="${k}">${label}</button>`).join("")}
      </div>`;
    }
    bar.insertAdjacentHTML("beforeend",`<div class="tt-controls">
      <button type="button" class="row-action" data-tt-freeze aria-pressed="true">
        <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.35" aria-hidden="true"><rect x="1.5" y="2" width="13" height="12" rx="2"/><path d="M2 6h12M6 6v8"/></svg>冻结列</button>
      <button type="button" class="row-action" data-tt-reset title="拖动表头分隔线调宽，双击分隔线恢复单列">重置列宽</button>
    </div>`);
    box.before(bar);
    if(!list)return {bar};
    const selection=bar.firstElementChild;
    const ids={stock:"top100-stock-selected",compare:"top100-compare",clear:"top100-stock-clear"};
    const buttons=[...selection.querySelectorAll("button")];
    const target=b=>document.getElementById(ids[b.dataset.ttAction]);
    const selected=()=>dashboard?.series?.map(s=>s.item_id)||[];
    selection.onclick=async e=>{
      const b=e.target.closest("button");
      if(!b||b.disabled)return;
      if(top){target(b)?.click();return;}
      if(b.dataset.ttAction==="voc"){
        vocCompareDesk.seed({items:selected(),site_host:dashboard.context.site_host});
        setView("voc-compare");
        return;
      }
      if(b.dataset.ttAction==="export"){exportSelection(dashboard);return;}
      const text=selected().join("\n");
      try{await navigator.clipboard.writeText(text);toast("已复制所选商品编号");}
      catch{
        modal("复制商品编号","每行一个 Item ID，已全选，可直接复制。",
          '<textarea class="input" rows="7" readonly aria-label="所选商品编号"></textarea>');
        const input=document.querySelector("#modal textarea");
        input.value=text;input.select();
      }
    };
    function sync(){
      const count=top?Number(document.getElementById(ids.stock)?.dataset.selectedCount||0):selected().length;
      const shown=box.querySelectorAll("[data-compare]:checked").length;
      const note=top?document.getElementById("top100-stock-hidden")?.textContent:
        (shown<count?"本页显示 "+shown+" 件":"");
      const caption="已选 "+count+" 件"+(note?" · "+note:"");
      selection.hidden=!count;
      if(selection.firstElementChild.textContent!==caption)selection.firstElementChild.textContent=caption;
      for(const b of buttons){
        if(top){
          const compare=b.dataset.ttAction==="compare";
          const linked=target(b);
          b.disabled=!linked||linked.disabled||(compare&&count>5);
          if(compare)b.title=count>5?"对比最多支持 5 件，请先减少选择":"进入竞品对比";
        }else if(b.dataset.ttAction==="voc"){
          b.disabled=count<2||count>5;
          b.title="勾选 2–5 件商品，查看已采集的评论报告";
        }
      }
    }
    sync();
    return {bar,sync};
  }

  function enhance(box){
    const kind=Object.keys(specs).find(k=>box.parentElement.matches(specs[k].root));
    const spec=specs[kind],table=box.querySelector(".data-table");
    const heads=Array.from(table?.tHead?.rows[0]?.cells||[]);
    if(!globalThis.serverUser||!spec||spec.widths.length!==heads.length)return;
    const key="wm-table.1."+serverUser.id+"."+kind;
    const stored=prefs(key);
    let manual=spec.min.map((m,i)=>Number.isInteger(stored.widths[i])&&stored.widths[i]>=m&&stored.widths[i]<=max?stored.widths[i]:0);
    let freeze=stored.freeze!==false,drag=null;
    function save(){
      const value={widths:manual.slice(),freeze};
      session.set(key,value);
      try{localStorage.setItem(key,JSON.stringify(value));}
      catch{/* Keep the current tab's settings. */}
    }
    const {bar,sync}=toolbar(kind,box);
    const reset=bar.querySelector("[data-tt-reset]"),pin=bar.querySelector("[data-tt-freeze]");
    const title=kind==="keywords"||kind==="jobs"?"关键词及操作列":kind==="top100"?"排名及商品列":"对比、产品及操作列";
    box.classList.add("tt-wrap");
    box.tabIndex=0;
    box.setAttribute("aria-label",spec.label+"，可滚动表格");
    const names=heads.map(th=>th.childNodes[0]?.textContent.trim()||"操作");
    if(!heads.at(-1).textContent.trim())heads.at(-1).textContent="操作";
    const grips=heads.map((th,i)=>{
      const grip=document.createElement("span");
      grip.className="tt-grip";
      grip.tabIndex=0;
      grip.setAttribute("role","separator");
      grip.setAttribute("aria-orientation","vertical");
      grip.setAttribute("aria-label","调整"+names[i]+"列宽");
      grip.setAttribute("aria-valuemin",spec.min[i]);
      grip.setAttribute("aria-valuemax",max);
      grip.title="拖动调整"+names[i]+"列宽，双击恢复。也可用左右键调整，Home 恢复。";
      th.append(grip);
      return grip;
    });
    const cells=heads.map((_,i)=>Array.from(table.rows,r=>r.cells[i]).filter(c=>c&&c.colSpan===1));
    let current=[];
    function layout(){
      if(!box.isConnected)return;
      box.classList.toggle("tt-desktop",desktop.matches);
      if(!desktop.matches||!box.clientWidth)return;
      const width=box.clientWidth;
      const visible=heads.map(th=>getComputedStyle(th).display!=="none");
      current=measure(spec,manual,visible,width);
      const total=current.reduce((a,b)=>a+b,0);
      table.style.setProperty("--tt-total",total+"px");
      for(const [i,th] of heads.entries()){
        th.style.setProperty("--tt-width",current[i]+"px");
        grips[i].setAttribute("aria-valuenow",current[i]);
      }
      // Avoid covering metrics when the user makes the product/keyword column very wide.
      let left=0,right=0;
      const leftSize=spec.left.reduce((w,i)=>w+current[i],0);
      const room=Math.max(0,width-220);
      const fit=leftSize<=room;
      for(const i of spec.left){
        const pinned=freeze&&fit;
        for(const c of cells[i]){
          c.classList.toggle("tt-left",pinned);
          if(pinned)c.style.setProperty("--tt-left",left+"px");
        }
        if(pinned)left+=current[i];
      }
      if(spec.right!=null){
        const i=spec.right;
        const pinned=freeze&&left+current[i]<=room;
        for(const c of cells[i])c.classList.toggle("tt-right",pinned);
        if(pinned)right=current[i];
      }
      box.style.setProperty("--tt-start",left+"px");
      box.style.setProperty("--tt-end",right+"px");
      pin.setAttribute("aria-pressed",String(freeze));
      pin.title=(freeze?"取消冻结":"冻结")+title+"。可见空间不足时自动解除部分冻结。";
      reset.disabled=!manual.some(Boolean);
    }
    const resize=i=>value=>{
      manual[i]=Math.max(spec.min[i],Math.min(max,Math.round(value)));
      layout();
    };
    function restore(i){manual[i]=0;save();layout();}
    reset.onclick=()=>{manual.fill(0);save();layout();};
    pin.onclick=()=>{freeze=!freeze;save();layout();};
    grips.forEach((grip,i)=>{
      const apply=resize(i);
      grip.onkeydown=e=>{
        if(e.key==="Home"){e.preventDefault();restore(i);return;}
        if(e.key!=="ArrowLeft"&&e.key!=="ArrowRight")return;
        e.preventDefault();
        apply(current[i]+(e.key==="ArrowLeft"?-1:1)*(e.shiftKey?40:10));
        save();
      };
      grip.ondblclick=()=>restore(i);
      grip.onpointerdown=e=>{
        if(e.button!==0||drag||!e.isPrimary)return;
        e.preventDefault();
        grip.setPointerCapture(e.pointerId);
        drag={id:e.pointerId,x:e.clientX,start:current[i],previous:manual[i]};
        box.classList.add("tt-dragging");
      };
      grip.onpointermove=e=>{
        if(drag?.id!==e.pointerId)return;
        const delta=e.clientX-drag.x;
        if(delta)apply(drag.start+delta);
        else if(manual[i]!==drag.previous){manual[i]=drag.previous;layout();}
      };
      function finish(e){
        if(drag?.id!==e.pointerId)return;
        if(e.type==="pointercancel"){manual[i]=drag.previous;layout();}
        else save();
        drag=null;
        box.classList.remove("tt-dragging");
      }
      grip.onpointerup=grip.onpointercancel=grip.onlostpointercapture=finish;
    });
    layout();
    const size=new ResizeObserver(layout);
    size.observe(box);
    desktop.addEventListener("change",layout);
    // A checkbox may replace the entire dashboard. Retain the internal scroll only
    // when the new page has the same source and first row, never on a page change.
    const identity=kind==="overview"?[dashboard?.latest_run?.id,tablePage,tableFilter].join(":"):
      kind==="top100"?[document.getElementById("top100-history")?.value,box.querySelector("[data-top-stock]")?.dataset.topStock].join(":"):
      box.querySelector("[data-keyword-select],[data-log]")?.dataset.keywordSelect||box.querySelector("[data-log]")?.dataset.log;
    const old=position.get(kind);
    if(old&&identity&&identity===old.identity&&desktop.matches){
      box.scrollLeft=old.x;
      box.scrollTop=old.y;
    }
    const remember=()=>position.set(kind,{identity,x:box.scrollLeft,y:box.scrollTop});
    remember();
    box.addEventListener("scroll",remember,{passive:true});
    active.set(kind,{box,sync,cleanup(){
      size.disconnect();
      desktop.removeEventListener("change",layout);
      if(bar.isConnected)bar.remove();
    }});
  }
  function install(){
    if(observer)return;
    const host=document.querySelector("#view-content");
    observer=new MutationObserver(records=>{
      let scan=false,stock=false;
      for(const r of records){
        if(r.type==="attributes"){stock=true;continue;}
        if([...r.addedNodes].some(n=>n.nodeType===1&&(n.matches(".table-scroll")||n.querySelector(".table-scroll"))))scan=true;
      }
      for(const [kind,controller] of active){
        if(!controller.box.isConnected){controller.cleanup();active.delete(kind);}
      }
      if(scan)for(const box of host.querySelectorAll(selector))if(!box.classList.contains("tt-wrap"))enhance(box);
      if(stock)active.get("top100")?.sync();
    });
    observer.observe(host,{childList:true,subtree:true,attributes:true,attributeFilter:["data-selected-count"]});
    for(const box of host.querySelectorAll(selector))enhance(box);
  }
  return {install};
})();
