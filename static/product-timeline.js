"use strict";
// Private notes follow a product across keywords. Observations follow the selected keyword.
globalThis.productTimeline=(()=>{
  const labels={price:"改价",image:"更换主图",ads:"广告调整",promo:"促销",other:"其他备注"};
  const types={manual:"手动记录",observed:"观测价格",region:"邮编切换"};
  let active=null;
  function reset(){active=null;}
  const localNow=()=>captureDate(new Date())+"T"+captureTime(new Date());
  const inside=(e,c)=> (!c.start||e.at>=c.start)&&(!c.end||e.at<c.end);
  const zip=p=>p.price_source==="product"?p.detail_zip:p.zip_code;
  function changes(points){
    const out=[];
    let last=null;
    for(const p of points){
      if(p.state!=="observed")continue;
      if(last){
        if(last.zip_code&&p.zip_code&&last.zip_code!==p.zip_code){
          out.push({type:"region",at:p.time,title:"配送邮编切换",text:last.zip_code+" → "+p.zip_code+" · 跨地区不计算调价"});
        }else if(last.search_complete&&p.search_complete&&zip(p)&&zip(p)===zip(last)&&p.zip_code&&last.zip_code===p.zip_code&&
            ["search","product"].includes(p.price_source)&&last.price_source===p.price_source&&p.price!=null&&last.price!=null){
          const diff=Math.round(p.price*100)-Math.round(last.price*100);
          if(diff!==0){
            const source=p.price_source==="product"?"商品页":"搜索页";
            out.push({type:"observed",at:p.time,title:`观测价格${diff>0?"上升":"下降"} ${money(Math.abs(diff)/100)}`,
              text:`${money(last.price)} → ${money(p.price)} · ${source} · 邮编 ${zip(p)} · 上次 ${snapshotLabel(last.time)}`});
          }
        }
      }
      last=p;
    }
    return out;
  }
  function markers(key,min,max,x,height){
    if(!active||!["rank","price"].includes(key))return "";
    const buckets=[];
    for(const [i,row] of active.rows.entries()){
      const t=Date.parse(row.at);
      if(t<min||t>max)continue;
      const pos=x(t), group=buckets.at(-1);
      if(!group||Math.abs(group.pos-pos)>=16)buckets.push({pos,i,row,count:1});
      else group.count++;
    }
    let output="";
    for(const {pos,i,row,count} of buckets){
      const title=`${snapshotLabel(row.at)} · ${row.title}${count>1?" · 附近共 "+count+" 条":""}`;
      output+=`<g class="pt-pin pt-${row.type}" role="button" tabindex="0" data-pt-pin="${i}" data-pt-count="${count}" aria-label="${esc(title)}"><title>${esc(title)}</title>
        <line x1="${pos}" x2="${pos}" y1="10" y2="${height-32}" stroke-dasharray="3 4" stroke="currentColor" opacity=".48"/>
        <rect x="${pos-7}" y="0" width="14" height="14" fill="transparent"/>
        ${count>1?`<circle cx="${pos}" cy="7" r="7" fill="currentColor"/><text x="${pos}" y="10" text-anchor="middle" class="pt-number">${count>9?"9+":count}</text>`:
        `<path d="M${pos},1 l5,5 -5,5 -5,-5 Z" fill="currentColor" stroke="white"/>`}</g>`;
    }
    return output;
  }
  function redraw(c){
    if(active!==c)return;
    for(const svg of $$('.product-charts svg[data-chart-key="price"],.product-charts svg[data-chart-key="rank"]')){
      const height=svg.viewBox.baseVal.height;
      svg.parentElement.innerHTML=chart(c.d.series,svg.dataset.chartKey,height);
    }
  }
  function accept(c,result){
    if(active!==c||!c.box.isConnected)return;
    c.start=result.start;c.end=result.end;
    c.notes=result.entries.map(e=>({type:"manual",at:e.data.at,title:e.name,text:e.data.note,entry:e}));
    c.rows=[...c.notes.filter(n=>inside(n,c)),...c.auto].sort((a,b)=>b.at.localeCompare(a.at));
    c.page=0;paint(c);redraw(c);
  }
  async function mount(box,item,host,d){
    const opts={section:"timeline",site_host:host,item_id:item,period:d.period||"all"};
    const c={box,item,host,d,opts,auto:changes(d.series?.find(s=>s.item_id===item)?.points||[]),rows:[],tab:"all",page:0};
    active=c;
    box.innerHTML='<span class="pt-muted">正在读取商品时间线…</span>';
    try{accept(c,await api("/api/workspace?"+new URLSearchParams(opts)));}
    catch(e){
      if(active!==c||!box.isConnected)return;
      box.innerHTML='<span class="pt-muted">商品时间线暂时无法读取。</span> <button class="row-action">重新加载</button>';
      $("button",box).onclick=()=>mount(box,item,host,d);
    }
  }
  function paint(c){
    const all=c.rows;
    const list=c.tab==="notes"?c.notes:c.tab==="signals"?all.filter(e=>e.type!=="manual"):all;
    const size=4,pages=Math.max(1,Math.ceil(list.length/size));
    c.page=Math.max(0,Math.min(c.page,pages-1));
    const tabs=[["all","当前时段",all.length],["signals","价格与地区",all.filter(e=>e.type!=="manual").length],["notes","全部备注",c.notes.length]];
    const body=list.slice(size*c.page,size*c.page+size);
    c.box.innerHTML=`<div class="pt-header"><div><h2>商品时间线</h2><span class="pt-muted">${siteName(c.host)} · 北京时间 · 备注仅自己可见</span></div>
      <button class="btn small" id="pt-add">＋ 添加记录</button></div>
      <div class="pt-tabs">${tabs.map(([v,l,n])=>`<button data-pt-tab="${v}" aria-pressed="${v===c.tab}">${l} ${n}</button>`).join("")}</div>
      ${body.map((row,i)=>`<div class="pt-row pt-${row.type}" tabindex="-1" data-pt-index="${i}">
        <time>${snapshotLabel(row.at).slice(0,16)}</time><span class="pt-tag">${types[row.type]}</span>
        <div class="pt-text"><strong>${esc(row.title)}</strong>${row.text?`<span>${esc(row.text)}</span>`:""}</div>
        ${row.entry?`<button class="row-action" data-pt-edit="${i}">编辑</button>`:""}</div>`).join("")||
        '<p class="pt-muted">暂无记录。可添加改价、主图或投放调整，日后对照趋势复盘。</p>'}
      ${pages>1?`<div class="pt-pages"><button class="row-action" data-pt-move="-1" ${c.page===0?"disabled":""}>上一页</button> ${c.page+1} / ${pages} <button class="row-action" data-pt-move="1" ${c.page+1===pages?"disabled":""}>下一页</button></div>`:""}
      ${all.length?'<div class="pt-foot">◆ 趋势图标记可点击。价格按同邮编、同来源的完整快照比较，卖家或促销可能变化。时间接近不代表因果关系。</div>':""}`;
    c.box.onclick=e=>{
      const b=e.target.closest("button");
      if(!b)return;
      const {ptTab,ptMove,ptEdit}=b.dataset;
      if(b.id==="pt-add")return edit(c);
      if(ptEdit!=null)return edit(c,body[+ptEdit].entry);
      if(ptTab){c.tab=ptTab;c.page=0;}
      if(ptMove)c.page+=Number(ptMove);
      paint(c);
    };
  }
  function edit(c,old){
    const value=old?.data||{},stamp=localNow();
    modal(old?"编辑记录":"添加记录",siteName(c.host)+" · Item "+c.item+" · 仅自己可见",`<form class="pt-form" id="pt-form">
      <label class="field">记录类型<select name="kind" class="input">${Object.entries(labels).map(([k,t])=>`<option value="${k}" ${value.kind===k?"selected":""}>${t}</option>`).join("")}</select></label>
      <label class="field">发生时间 · 北京时间<input class="input" required type="datetime-local" name="when" min="1970-01-01T00:00" max="${stamp}" value="${esc(value.when||stamp)}"></label>
      <label class="field">备注<textarea class="input" name="note" rows="3" maxlength="300" placeholder="例如，从 159 美元调至 149 美元">${esc(value.note||"")}</textarea></label>
      <div class="form-actions">${old?'<button id="pt-delete" class="btn danger" type="button">删除记录</button>':""}<button class="btn" type="button" id="pt-cancel">取消</button><button class="btn primary" type="submit">保存记录</button></div></form>`);
    const form=$("#pt-form");
    $("#pt-cancel").onclick=()=>$("#modal").close();
    const submit=op=>action(async()=>{
      if(form.dataset.busy)return;
      form.dataset.busy="1";
      for(const b of $$("button",form))b.disabled=true;
      try{
        const result=await api("/api/workspace",{...c.opts,action:op,id:old?.id||"",updated_at:old?.updated_at,
          data:Object.fromEntries(new FormData(form))});
        if(form.isConnected)$("#modal").close();
        if(c!==active||!c.box.isConnected)return;
        const row=result.entries.find(v=>v.id===result.id);
        c.tab=row&&!inside(row.data,c)?"notes":"all";
        accept(c,result);
        if(row){
          const pos=(c.tab==="notes"?c.notes:c.rows).findIndex(n=>n.entry?.id===row.id);
          if(pos>=4){c.page=Math.floor(pos/4);paint(c);}
        }
        toast(op==="delete"?"已删除记录":c.tab==="notes"?"已保存，记录在当前时段之外":"已保存到商品时间线");
      }finally{delete form.dataset.busy;for(const b of $$("button",form))b.disabled=false;}
    });
    form.onsubmit=e=>{e.preventDefault();submit("save");};
    if(old)$("#pt-delete").onclick=e=>{
      e.currentTarget.textContent="确认删除这条记录";
      e.currentTarget.onclick=()=>submit("delete");
    };
  }
  function reveal(e){
    const pin=e.target.closest?.("[data-pt-pin]"),c=active;
    if(!pin||!c?.box.isConnected)return;
    e.preventDefault();
    const pos=+pin.dataset.ptPin,count=+pin.dataset.ptCount;
    if(count===1)return locate(c,pos);
    modal("附近的时间线记录","北京时间 · 选择记录可在时间线中定位",
      `<div id="pt-cluster">${c.rows.slice(pos,pos+count).map((row,i)=>`<button class="pt-jump pt-${row.type}" type="button" data-jump-index="${pos+i}"><span class="pt-tag">${types[row.type]}</span>${snapshotLabel(row.at)} · ${esc(row.title)}</button>`).join("")}</div>`);
    $("#pt-cluster").onclick=event=>{
      const button=event.target.closest("[data-jump-index]");
      if(!button)return;
      $("#modal").close();locate(c,+button.dataset.jumpIndex);
    };
  }
  function locate(c,pos){
    if(c!==active||!c.box.isConnected)return;
    c.tab="all";c.page=Math.floor(pos/4);paint(c);
    const row=$('[data-pt-index="'+pos%4+'"]',c.box);
    row?.focus({preventScroll:true});row?.scrollIntoView({block:"center"});
  }
  document.addEventListener("click",reveal);
  document.addEventListener("keydown",e=>{if(["Enter"," "].includes(e.key))reveal(e);});
  return {mount,reset,markers,times:()=>active?.rows.map(row=>Date.parse(row.at))||[]};
})();
