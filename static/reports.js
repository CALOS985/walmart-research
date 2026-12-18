"use strict";
globalThis.reportDesk=(()=>{
  const kinds={market:"市场选品",competition:"竞品复盘",voice:"评论洞察",weekly:"经营周报",custom:"自定义",chat:"对话存档"};
  const presets={
    market:["keyword","梳理价格带与机会","分析关键词和榜单样本的头部品牌、价格带与评论门槛，提炼值得跟踪的商品和进入风险。列出 Item ID、采集日期与验证建议。"],
    competition:["product","对照排名、价格与库存","对比所选商品的排名、价格、库存参考和口碑，给出可比指标表、关键差异和下一轮跟踪计划。说明站点、时间、卖家和邮编差异。"],
    voice:["voc","从反馈梳理改良顺序","按证据覆盖范围整理差评痛点、使用场景与未满足需求，区分共性和个别反馈，提出产品改良、Listing 和 FAQ 建议。"],
    weekly:["briefing","汇总风险与下周行动","结合近 7 天的简报和关注记录，按影响范围整理风险、机会和下周行动，区分已发生的变化与待验证的推断。"],
    custom:["keyword","自行填写调研问题",""]
  };
  const sources={keyword:"关键词快照",product:"商品追踪",top100:"TOP100 榜单",voc:"商品评论",briefing:"经营简报",watch:"今日关注"};
  const paths={
    market:"M3 19h18M5 15l5-6 4 3 6-8m-5 0h5v5",
    competition:"M5 20V9h5v11M14 20V4h5v16M3 20h18",
    voice:"M4 4h16a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1h-9l-5 4v-4H4a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1Zm3 4h10M7 12h6",
    weekly:"M3 6h18v14H3zM7 3v6m10-6v6M3 11h18m-14 4h4",
    doc:"M13 3H5v18h14V9l-6-6Zm0 0v6h6M9 13h6m-6 4h5",
    download:"M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4",
    search:"M18 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0Zm-2 5 5 6"
  };
  const icon=k=>`<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${paths[k]||paths.doc}"/></svg>`;
  const options=map=>Object.entries(map).map(([v,t])=>`<option value="${v}">${t}</option>`).join("");
  const stamp=t=>new Date(t).toLocaleString("zh-CN",{timeZone:"Asia/Shanghai",hour12:false,year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit"});
  const rpc=body=>api("/api/reports",body);
  const detail=id=>api("/api/reports?id="+encodeURIComponent(id));
  const alive=node=>node?.isConnected&&!globalThis.serverSignedOut;
  const open=node=>alive(node)&&$("#modal").open;
  let focusId="",nextId=null,category="",search="",job=null,version=0;
  function seed({id=""}={}){nextId=id;}
  function show(id){
    seed({id});
    setView("reports");
  }
  function archive(thread,index){
    const turn=thread.turns[index];
    const name=turn.question.replace(/\s+/g," ").trim().slice(0,50);
    modal("存为调研报告","保存本轮问题、回答和引用摘要。此操作不会调用模型。",`
      <form id="rp-archive"><label class="field">报告标题<input name="title" required maxlength="50" class="input" value="${esc(name)}"></label>
      <p>仅当前账号可见。删除对话后，这份报告仍会保留。</p>
      <div class="rp-actions"><button class="btn" type="button">取消</button><button class="btn primary">保存报告</button></div></form>`);
    const form=$("#rp-archive");
    $("button",form).onclick=()=>$("#modal").close();
    form.onsubmit=e=>{
      e.preventDefault();
      action(async()=>{
        const save=$(".primary",form);
        save.disabled=true;
        try{
          const report=await rpc({action:"archive",thread_id:thread.id,turn:index,title:form.elements.title.value.trim()});
          if(!open(form))return;
          modal(report.existing?"这条回答已保存":"已存入报告中心",report.title,`<div class="rp-actions" id="rp-saved">
            <button class="btn">继续对话</button><button class="btn primary">查看报告</button></div>`);
          $("#rp-saved button").onclick=()=>$("#modal").close();
          $("#rp-saved .primary").onclick=()=>{
            $("#modal").close();
            if(agentDesk.closeDrawer())show(report.id);
          };
        }finally{save.disabled=false;}
      });
    };
    form.elements.title.select();
  }
  function manage(r,remove){
    modal(remove?"删除报告":"重命名报告",remove?"删除后无法恢复。原始对话、采集记录与已导出的文件会保留。":"输入 1–50 个字符。",`
      <form id="rp-edit">${remove?`<p>${esc(r.title)}</p>`:`<input class="input" name="title" required maxlength="50" aria-label="报告标题" value="${esc(r.title)}">`}
      <div class="rp-actions"><button type="button" class="btn">取消</button><button type="submit" class="btn ${remove?"danger":"primary"}">${remove?"确认删除":"保存"}</button></div></form>`);
    const form=$("#rp-edit");
    $("button",form).onclick=()=>$("#modal").close();
    if(!remove)form.elements.title.select();
    form.onsubmit=e=>{
      e.preventDefault();
      action(async()=>{
        const btn=$("[type=submit]",form);
        btn.disabled=true;
        try{
          await rpc({action:remove?"delete":"rename",id:r.id,revision:r.revision,title:form.elements.title?.value});
          if(!open(form))return;
          $("#modal").close();
          toast(remove?"已删除报告":"已更新报告标题");
          show(remove?"":r.id);
        }finally{btn.disabled=false;}
      });
    };
  }
  function prose(r){
    // Only render a small Markdown subset. No model HTML, external links or remote images.
    const inline=value=>esc(value).replace(/\*\*([^*\n]{1,250})\*\*/g,"<strong>$1</strong>")
      .replace(/\[([1-5])\]/g,(token,n)=>r.sources[n-1]?`<button class="rp-cite" data-ref="${n-1}" aria-label="查看来源 ${n}">[${n}]</button>`:token);
    const lines=r.answer.replace(/\r\n?/g,"\n").split("\n");
    const split=line=>line.trim().replace(/^\||\|$/g,"").split("|").map(s=>s.trim());
    const out=[];
    for(let i=0;i<lines.length;i++){
      const line=lines[i].trim();
      if(!line)continue;
      if(line.includes("|")&&lines[i+1]?.includes("|")&&split(lines[i+1]).every(s=>/^:?-{2,}:?$/.test(s))){
        const row=(v,tag)=>"<tr>"+split(v).map(s=>`<${tag}>${inline(s)}</${tag}>`).join("")+"</tr>";
        const header=row(line,"th"),rows=[];
        i++;
        while(lines[i+1]?.includes("|"))rows.push(row(lines[++i],"td"));
        out.push(`<div class="rp-scroll" tabindex="0"><table><thead>${header}</thead><tbody>${rows.join("")}</tbody></table></div>`);
      }else if(/^#{1,6}\s/.test(line)){
        out.push(`<h3>${inline(line.replace(/^#+\s+/,""))}</h3>`);
      }else if(/^[-*+]\s/.test(line)){
        out.push(`<p class="rp-point">${inline(line.slice(2))}</p>`);
      }else out.push(`<p>${inline(line)}</p>`);
    }
    return out.join("");
  }
  function read(box,r){
    focusId=r.id;
    globalThis.lookupDesk?.track("report",r.id);
    box.innerHTML=`<div class="panel rp-command">
      <button class="btn" id="rp-back">← 全部报告</button>
      <div class="rp-actions">${[["docx","Word"],["xlsx","Excel"],["pdf","打印 / 存为 PDF"]].map(([key,name])=>`<button class="btn" data-export="${key}">${icon("download")}${name}</button>`).join("")}</div></div>
      <div class="rp-layout"><article class="panel rp-sheet">
        <span class="rp-label">${esc(kinds[r.category])}</span>
        <h2>${esc(r.title)}</h2>
        <div class="rp-meta">${esc(stamp(r.created_at))} 北京时间 · ${esc(r.model)} · ${r.sources.length} 份引用</div>
        <details class="rp-question"><summary>查看调研问题</summary><p>${esc(r.question)}</p></details>
        <div class="rp-prose">${prose(r)}</div>
        ${agentTools.charts(r.sources)}
        <footer>AI 生成于 ${esc(stamp(r.answered_at))}。请结合样本、采集时间及原始记录核对结论。</footer>
      </article>
      <aside class="rp-rail"><section class="panel"><h3>引用依据 <span>${r.sources.length}</span></h3>
        <p>${r.sources.length?"点击查看生成时的摘要和原始记录。":"这轮回答未附看板数据，请单独核实结论。"}</p>
        ${r.sources.map((s,i)=>`<button data-ref="${i}"><b>[${i+1}]</b> ${esc(s.label)} <span>↗</span></button>`).join("")}</section>
        <section class="panel"><h3>报告管理</h3><button id="rp-rename">重命名</button>
        <button id="rp-delete">删除报告</button></section>
      </aside></div>`;
    $("#rp-back",box).onclick=()=>show("");
    $("#rp-rename",box).onclick=()=>manage(r,false);
    $("#rp-delete",box).onclick=()=>manage(r,true);
    for(const el of $$("[data-ref]",box))el.onclick=()=>agentDesk.evidence(r.sources[el.dataset.ref],Number(el.dataset.ref));
    for(const el of $$("[data-export]",box))el.onclick=()=>action(async()=>{
      el.disabled=true;
      try{await reportExport.download(r,el.dataset.export);}
      finally{el.disabled=false;}
    });
  }

  async function create(type){
    if(job)return toast("已有一份报告正在生成，请稍后查看。");
    modal("新建 AI 调研报告","选择调研主题，核对资料后再发送给自己的模型。",'<div id="rp-builder">正在读取模型和资料…</div>');
    const box=$("#rp-builder");
    const settings=await api("/api/agent/channels");
    if(!open(box))return;
    const channels=settings.channels.filter(c=>c.configured);
    if(!channels.length){
      box.innerHTML=`<p>请先在 AI 助手里配置一个模型渠道。已有报告仍可查看和导出。</p>
        <div class="rp-actions"><button class="btn primary" id="rp-setup">前往 AI 助手</button></div>`;
      $("#rp-setup").onclick=()=>setView("agent");
      return;
    }
    box.innerHTML=`<form id="rp-compose"><fieldset>
      <div class="rp-fields"><label>调研主题<select class="input" id="rp-type">${options(Object.fromEntries(Object.keys(presets).map(k=>[k,kinds[k]])))}</select></label>
      <label>报告标题<input type="text" id="rp-title" required maxlength="50" class="input" placeholder="如 沙发 · 北美市场分析"></label></div>
      <label>调研问题<textarea id="rp-prompt" class="input" required rows="3" maxlength="4000" placeholder="希望回答什么问题？"></textarea></label>
      <div class="rp-src-head"><strong>引用资料 <small id="rp-count">0 / 5</small></strong><small>先点选一条记录预览</small></div>
      <div id="rp-chips"></div>
      <div class="rp-fields"><select class="input" aria-label="资料类型" id="rp-kind">${options(sources)}</select>
        <input class="input" id="rp-find" placeholder="搜索名称或 Item ID" aria-label="搜索资料" maxlength="200" type="search"></div>
      <div class="rp-picker"><div id="rp-candidates"></div><section id="rp-preview"></section></div>
      <label>模型渠道<select class="input" id="rp-channel">${channels.map(c=>`<option value="${esc(c.id)}" ${c.id===settings.active_id?"selected":""}>${esc(c.name)} · ${esc(c.model)}</option>`).join("")}</select></label>
      </fieldset><p id="rp-note" role="status">仅发送本次问题和选中的摘要。按渠道计费，完成后保存到本账号。</p>
      <div class="rp-actions"><button type="button" class="btn" id="rp-cancel">取消</button><button class="btn primary" type="submit" id="rp-generate" disabled>生成并保存报告</button></div></form>`;
    const get=s=>$(s,box);
    const mode=get("#rp-type"),title=get("#rp-title"),prompt=get("#rp-prompt"),select=get("#rp-kind"),find=get("#rp-find");
    const send=get("#rp-generate"),cancel=get("#rp-cancel"),note=get("#rp-note"),panel=get("#rp-preview"),list=get("#rp-candidates");
    let selected=[],timer,seq=0,preview,previous=null;
    function refresh(){
      get("#rp-count").textContent=selected.length+" / 5";
      get("#rp-chips").innerHTML=selected.map((s,i)=>`<button type="button" data-drop="${i}" title="移除 ${esc(s.label)}"><span>${i+1}. ${esc(s.label)}</span> ×</button>`).join("");
      send.disabled=!selected.length||!!job;
      if(preview){
        const included=selected.some(s=>s.digest===preview.digest);
        panel.innerHTML=`<button type="button" class="btn small" id="rp-add" ${included||selected.length>=5?"disabled":""}>${included?"✓ 已引用":selected.length>=5?"已选满":"＋ 引用此摘要"}</button><pre>${esc(preview.text)}</pre>`;
        get("#rp-add").onclick=()=>{selected.push(preview);refresh();};
      }
    }
    get("#rp-chips").onclick=e=>{
      const button=e.target.closest("button[data-drop]");
      if(button){selected.splice(Number(button.dataset.drop),1);refresh();}
    };
    async function inspect(item,button){
      const n=++seq;
      preview=null;
      for(const b of $$("button",list))b.setAttribute("aria-pressed",String(b===button));
      panel.textContent="正在加载摘要…";
      try{
        const result=await api("/api/agent/preview",{kind:select.value,id:item.id,site_host:item.site_host,selection:item.selection});
        if(!open(box)||seq!==n)return;
        preview=result;
        refresh();
      }catch(e){if(open(box)&&seq===n)panel.textContent=e.message;}
    }
    async function query(){
      clearTimeout(timer);
      const n=++seq;
      preview=null;
      panel.textContent="点击一条记录，预览将提供给模型的数据。";
      list.textContent="正在查找…";
      const kind=select.value;
      find.disabled=kind==="briefing"||kind==="watch";
      try{
        const items=kind==="briefing"?[1,7].map(days=>({id:"current",label:days===1?"今日经营简报":"近 7 天经营简报",detail:"按当前预警规则",selection:{days}})):
          (await api("/api/agent/sources?"+new URLSearchParams({kind,q:find.value.trim()}))).items;
        if(!open(box)||seq!==n)return;
        list.innerHTML=items.map((item,i)=>`<button type="button" data-pick="${i}"><b>${esc(item.label)}</b><small>${esc(item.detail)}</small></button>`).join("")||
          "<p>暂无匹配记录。请切换资料类型或先采集。</p>";
        for(const b of $$("button",list))b.onclick=()=>inspect(items[Number(b.dataset.pick)],b);
        if(items.length)inspect(items[0],$("button",list));
      }catch(e){if(open(box)&&n===seq)list.textContent=e.message;}
    }
    const suggested=k=>kinds[k]+"报告 · "+captureDate(new Date());
    mode.value=type;
    mode.onchange=()=>{
      if(!previous||!prompt.value.trim()||prompt.value===presets[previous][2])prompt.value=presets[mode.value][2];
      if(!previous||!title.value.trim()||title.value===suggested(previous))title.value=suggested(mode.value);
      previous=mode.value;
      select.value=presets[previous][0];
      find.value="";
      query();
    };
    select.onchange=()=>{find.value="";query();};
    find.oninput=()=>{
      clearTimeout(timer);++seq;preview=null;
      list.textContent="正在查找…";panel.textContent="";
      timer=setTimeout(query,240);
    };
    find.onkeydown=e=>{if(e.key==="Enter"){e.preventDefault();query();}};
    mode.onchange();
    cancel.onclick=()=>action(async()=>{
      if(!job||job.box!==box)return $("#modal").close();
      const running=job;
      const result=await api("/api/agent/stop",{token:running.token});
      if(job===running&&result.stopped){
        job=null;
        get("fieldset").disabled=false;cancel.textContent="取消";
        note.textContent="已停止，未保存报告。已发出的请求仍可能计费。";
        refresh();
      }
    });
    get("form").onsubmit=e=>{
      e.preventDefault();
      if(job||!selected.length)return;
      const channel=channels.find(c=>c.id===get("#rp-channel").value);
      const request={box,token:crypto.randomUUID()};
      job=request;
      const payload={token:request.token,channel_id:channel.id,revision:channel.revision,category:mode.value,
        title:title.value.trim(),question:prompt.value.trim(),sources:selected.map(s=>({kind:s.kind,id:s.id,digest:s.digest,
          site_host:s.site_host,days:s.days,selection:s.selection}))};
      note.textContent="正在生成，关闭窗口后仍会继续。请留在网站，完成后可到报告中心查看。";
      get("fieldset").disabled=send.disabled=true;cancel.textContent="停止生成";
      action(async()=>{
        try{
          const saved=await api("/api/reports/generate",payload);
          if(job!==request)return;
          if(open(box)){
            $("#modal").close();
            show(saved.id);
          }else{
            toast("已保存报告「"+saved.title+"」");
            if(view==="reports"&&!focusId&&!$("#modal").open)show("");
          }
        }catch(err){
          if(job===request){
            if(open(box)){
              note.textContent=err.message;
              note.setAttribute("role","alert");
            }else toast(err.message,true);
          }
        }finally{
          if(job===request){
            job=null;
            if(open(box)){
              get("fieldset").disabled=false;cancel.textContent="取消";refresh();
            }
          }
        }
      });
    };
  }

  function library(box,data){
    focusId="";
    globalThis.lookupDesk?.track("module","reports");
    box.innerHTML=`<section class="rp-starters">
      <h2>从调研主题开始</h2>
      <div>${["market","competition","voice","weekly"].map(k=>`<button class="panel rp-${k}" data-create="${k}"><span>${icon(k)}</span><b>${kinds[k]}</b><small>${presets[k][1]}</small><i aria-hidden="true">↗</i></button>`).join("")}</div>
      </section>
      <section class="panel rp-collection">
        <div class="rp-command"><h2>我的报告 <small>${data.items.length} / ${data.limit}</small></h2>
        <div class="rp-actions">
          <label class="rp-search">${icon("search")}<input class="input" type="search" id="rp-search" placeholder="搜索报告标题" maxlength="50" aria-label="搜索报告标题" value="${esc(search)}"></label>
          <select class="input" id="rp-filter" aria-label="报告类型"><option value="">全部类型</option>${options(kinds)}</select>
          <button class="btn primary" data-create="custom">＋ 新建 AI 报告</button>
        </div></div>
        <div id="rp-list"></div>
      </section>
      <p class="rp-tip">也可以在 AI 助手中点击「存为报告」，保留这轮回答和来源。已保存的报告仅当前账号可见。</p>`;
    const list=$("#rp-list",box);
    function draw(){
      const items=data.items.filter(r=>(!category||r.category===category)&&r.title.toLowerCase().includes(search.trim().toLowerCase()));
      if(!items.length){
        list.innerHTML=data.items.length?'<div class="rp-empty"><h3>没有匹配的报告</h3><button class="btn" id="rp-reset">清除筛选</button></div>':
          `<div class="rp-empty">${icon("doc")}<h3>还没有报告</h3><p>选择上方主题，引用已采集的数据，生成第一份报告。</p>
          <button class="btn" id="rp-agent">查看 AI 对话</button></div>`;
        if($("#rp-reset",list))$("#rp-reset",list).onclick=()=>{
          category=search=$("#rp-filter",box).value=$("#rp-search",box).value="";draw();
        };
        if($("#rp-agent",list))$("#rp-agent",list).onclick=()=>setView("agent");
        return;
      }
      list.innerHTML=items.map(r=>`<button class="rp-entry" data-open="${esc(r.id)}">
        <span class="rp-mini">${icon(r.category)}</span><span class="rp-entry-title"><strong>${esc(r.title)}</strong>
        <small>${esc(r.model)} · ${r.source_count} 份引用</small></span><span class="rp-label">${esc(kinds[r.category])}</span>
        <time>${esc(stamp(r.created_at))}</time><span class="rp-read">查看报告 →</span></button>`).join("");
      for(const btn of $$("[data-open]",list))btn.onclick=()=>show(btn.dataset.open);
    }
    $("#rp-search",box).oninput=e=>{search=e.target.value;draw();};
    $("#rp-filter",box).value=category;
    $("#rp-filter",box).onchange=e=>{category=e.target.value;draw();};
    for(const btn of $$("[data-create]",box))btn.onclick=()=>action(()=>create(btn.dataset.create));
    draw();
  }
  async function mount(box){
    const n=++version;
    box.className="rp-desk";
    const id=nextId??focusId;
    nextId=null;
    box.innerHTML='<div class="panel rp-wait" role="status">正在读取报告…</div>';
    try{
      const result=id?await detail(id):await rpc();
      if(!alive(box)||n!==version)return;
      if(id)read(box,result);
      else library(box,result);
    }catch(err){
      if(!alive(box)||n!==version)return;
      focusId="";
      box.innerHTML=`<div class="panel rp-empty"><p>${esc(err.message)}</p><button class="btn">查看全部报告</button></div>`;
      $("button",box).onclick=()=>show("");
    }
    if(alive(box)&&n===version)window.scrollTo({top:0,behavior:"instant"});
  }
  return {mount,seed,archive};
})();
