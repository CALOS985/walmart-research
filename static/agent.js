"use strict";
globalThis.agentDesk=(()=>{
  const kinds={keyword:"关键词快照",product:"商品追踪",top100:"TOP100 榜单",voc:"商品评论",watch:"今日关注"};
  const prompts=[
    ["keyword","发现搜索机会","对比价格和口碑，找出值得追踪的商品","请分析这份关键词快照中的价格带、评分和排名，列出 3 个值得跟踪的商品，并说明依据。"],
    ["product","复盘商品变化","检查排名、价格和库存的变化","总结这件商品的变化，区分确定的事实和可能原因，并建议下一步核查什么。"],
    ["top100","拆解畅销榜单","比较头部商品与榜单样本","根据这份榜单样本，分析头部商品的共同点和可能的差异化机会。"],
    ["voc","提炼评论痛点","按反馈整理改进建议","请按影响程度总结主要差评主题，给出评论依据和可执行的产品改进建议。"]
  ];
  const paths={
    keyword:"M4 19V5m0 14h16M8 15l4-5 3 2 5-6m-4 0h4v4",
    product:"M4 7l8-4 8 4v10l-8 4-8-4V7Zm0 0 8 4 8-4m-8 4v10M8 5l8 4",
    top100:"M8 4h8v6a4 4 0 0 1-8 0V4Zm0 2H4q0 7 5 7m7-7h4q0 7-5 7m-3 1v6m-4 0h8",
    voc:"M5 4h14q2 0 2 2v9q0 2-2 2h-8l-5 4v-4H5q-2 0-2-2V6q0-2 2-2Zm3 5h8m-8 4h5",
    spark:"M10 3q1 8 8 9-7 1-8 9-1-8-8-9 7-1 8-9Zm9-1v6m-3-3h6m-2 11v5m-2.5-2.5h5",
    settings:"M4 7h4m4 0h8M4 17h9m4 0h3M8 7a2 2 0 1 0 4 0 2 2 0 1 0-4 0m5 10a2 2 0 1 0 4 0 2 2 0 1 0-4 0",
    clip:"M9 12l6-6a3 3 0 1 1 4 4l-9 9a5 5 0 0 1-7-7l9-9M7 15l9-9",
    send:"M5 12l7-7 7 7M12 5v15", refresh:"M20 10a8 8 0 1 0-1 6M20 4v6h-6"
  };
  const icon=k=>`<svg aria-hidden="true" viewBox="0 0 24 24"><path d="${paths[k]}"/></svg>`;
  let root,content,settings,page,thread,sources=[],flight,seq=0,version=0,draft="",error="",mode="",currentId="";
  let auto=true,streaming=true,matching=false,partial="",opener=null;
  const refs=t=>t.sources||(t.source?[t.source]:[]);
  const selected=s=>({id:s.id,kind:s.kind,site_host:s.site_host,days:s.days,selection:s.selection,digest:s.digest});
  const el=id=>root.querySelector("#agent-"+id);
  const channel=()=>settings.channels.find(x=>x.id===(thread?.channel_id||currentId));
  const ready=()=>channel()?.configured&&(!thread||thread.revision===channel().revision);
  const valid=()=>root?.isConnected&&content?.isConnected&&root.contains(content);
  const ask=(path,p)=>api("/api/agent/"+path,p);
  const guard=()=>mode!=="settings"||agentChannels.canLeave(content);
  function leave(back){
    if(!back&&valid()&&!guard())return false;
    ++seq;
    matching=false;
    ++version;
    return true;
  }
  function closeDrawer(force=false){
    const aside=$("#ai-drawer");
    if(!aside)return true;
    if(!leave(force))return false;
    aside.remove();
    $("#agent-toggle").setAttribute("aria-expanded","false");
    if(opener?.isConnected)opener.focus({preventScroll:true});
    return true;
  }
  async function drawer(chosen=null){
    if($("#ai-drawer")){
      if(!chosen)return closeDrawer();
      if(!valid()||flight||matching||!guard())return;
      if(mode!=="chat")chat();
      return choose(chosen.kind,chosen);
    }
    opener=document.activeElement;
    const aside=document.createElement("aside");
    aside.id="ai-drawer";
    aside.setAttribute("aria-label","AI 调研侧栏");
    aside.innerHTML=`<div class="ai-drawer-head"><b>${icon("spark")} 调研助手</b>
      <button class="btn small" id="ai-expand">全屏对话 ↗</button>
      <button class="btn small" id="ai-close" aria-label="收起 AI 侧栏">×</button></div><div id="ai-host"></div>`;
    document.body.append(aside);
    $("#agent-toggle").setAttribute("aria-expanded","true");
    $("#ai-close").onclick=()=>closeDrawer();
    $("#ai-expand").onclick=()=>setView("agent");
    try{
      await mount($("#ai-host"));
      if(!aside.isConnected||!valid())return;
      if(chosen&&!flight)choose(chosen.kind,chosen);
      else if(!flight)el("input")?.focus({preventScroll:true});
    }catch(e){if(aside.isConnected)closeDrawer(true);throw e;}
  }
  // The page can receive input before app.js initializes its selector helpers.
  function drawerActive(){
    return document.getElementById("ai-drawer")&&!document.querySelector("dialog[open]");
  }
  document.addEventListener("keydown",e=>{
    if(e.key==="Escape"&&!e.defaultPrevented&&drawerActive()){
      if(root?.classList.contains("ai-open"))root.classList.remove("ai-open");
      else closeDrawer();
    }
  });
  document.addEventListener("click",e=>{
    if(drawerActive()&&!e.target.closest("#ai-drawer,#agent-toggle,#ask-agent,dialog")&&
       e.target.isConnected&&!flight&&mode!=="settings")closeDrawer();
  });
  function history(){
    const q=el("search").value.trim().toLowerCase();
    const matches=page.items.filter(row=>row.title.toLowerCase().includes(q));
    el("history").innerHTML=matches.map(row=>`<button data-chat="${esc(row.id)}" aria-current="${row.id===thread?.id}" title="${esc(row.title)}" ${flight?"disabled":""}>${icon("voc")}<span>${esc(row.title)}<small>${esc(date(row.updated_at))}</small></span></button>`).join("")||
     `<p>${q?"没找到匹配的对话":"还没有对话记录"}</p>`;
    el("total").textContent=page.items.length+" / "+page.limit;
    el("new").disabled=el("settings").disabled=el("refresh").disabled=!!flight;
  }
  function header(title,ops){
    el("title").textContent=title;
    el("tools").innerHTML=ops;
    for(const tab of ["settings","chat"])el(tab).setAttribute("aria-pressed",String(tab===mode));
    root.classList.remove("ai-open");
    content.scrollTop=0;
    ++version;
  }
  function configure(){
    if(flight||mode==="settings")return;
    mode="settings";
    header("模型渠道",'<button class="btn small" id="agent-return">← 返回对话</button>');
    el("return").onclick=()=>{if(guard())chat();};
    agentChannels.mount(content,settings,result=>{
      settings=result;
      currentId=settings.active_id;
      error="";
    });
  }
  function updateRow(row){
    page.items=[row,...page.items.filter(x=>x.id!==row.id)].map(({id,title,updated_at})=>({id,title,updated_at}));
  }
  function discard(){
    return (!draft.trim()&&!sources.length)||confirm("有尚未发送的问题或引用，确定放弃吗？");
  }
  function reset(row=null){
    thread=row;
    sources=[];
    draft=error="";
    matching=false;
    chat();
  }
  function edit(remove){
    const row=thread;
    modal(remove?"删除对话":"重命名对话",remove?"全部问答和已引用的摘要将从对话记录中删除。原始采集记录和已另存的报告保留。":"最多 80 个字符",
      `<form id="ai-edit">${remove?`<p>${esc(row.title)}</p>`:`<input class="input" aria-label="对话名称" required maxlength="80" value="${esc(row.title)}">`}
        <div class="ai-ops"><button class="btn" type="button">取消</button><button class="btn ${remove?"danger":"primary"}" type="submit">${remove?"确认删除":"保存"}</button></div></form>`);
    const form=$("#ai-edit");
    form.querySelector("input")?.select();
    form.querySelector("button").onclick=()=>$("#modal").close();
    form.onsubmit=e=>{
      e.preventDefault();
      action(async()=>{
        const result=await ask("threads",{id:row.id,action:remove?"delete":"rename",title:form.querySelector("input")?.value});
        if(!form.isConnected||!valid())return;
        $("#modal").close();
        if(remove){
          page.items=page.items.filter(x=>x.id!==row.id);
          reset();
        }else{
          thread=result;
          updateRow(result);
          chat();
        }
      });
    };
  }
  function reference(data){
    return `<details class="ai-proof"><summary>${esc(data.label)}</summary><pre>${esc(data.text)}</pre></details>`;
  }
  function citation(source,index,turn,full=false){
    return `<button class="ai-cite" data-proof="${turn}" data-pos="${index}" title="查看来源 · ${esc(source.label)}">[${index+1}]${full?" "+esc(source.label):""}</button>`;
  }
  function evidence(s,index){
    modal("来源 ["+(index+1)+"] · "+s.label,"以下内容来自提问时保存的摘要。原记录后续可能更新。",`<section class="ai-evidence">
      <pre>${esc(s.text)}</pre><div class="ai-ops"><button class="btn" id="ai-origin">${s.kind==="keyword"?"查看原始快照":s.kind==="product"?"进入产品追踪":s.kind==="watch"?"进入今日关注":"打开原报告"}</button></div>
      <div id="ai-records"></div></section>`);
    $("#ai-origin").onclick=()=>action(async()=>{
      if(s.kind==="keyword"){
        const box=$("#ai-records");
        const data=await ask("records?id="+encodeURIComponent(s.id));
        if(!box.isConnected)return;
        box.innerHTML=`<h3>${esc(date(data.at))} · ${data.items.length} 件商品</h3><div><table><thead><tr><th>排名</th><th>商品与 Item ID</th><th>价格</th><th>评分</th></tr></thead>
          <tbody>${data.items.map(r=>`<tr><td>${esc(r.rank)}${r.sponsored?" 广告":""}</td><td>${esc(r.name)}<small>${esc(r.item_id)}</small></td><td>${r.price==null?"—":"$"+esc(r.price)}</td><td>${esc(r.rating??"—")}</td></tr>`).join("")}</tbody></table></div>`;
        box.scrollIntoView({block:"nearest"});
        return;
      }
      if(!["top100","voc","product","watch","compare","opportunities","briefing","voc-compare"].includes(s.kind))return;
      if(s.kind==="briefing")briefingDesk.seed(s.selection);
      if(s.kind==="voc-compare")vocCompareDesk.seed(s.selection);
      if(s.kind==="compare")compareDesk.seed(s.selection);
      if(s.kind==="opportunities")marketDesk.seed(s.selection);
      if(s.kind==="top100")top100View.choose(s.id);
      if(s.kind==="voc")vocView.choose(s.id);
      $("#modal").close();
      closeDrawer(true);
      setView(s.kind==="watch"?"overview":s.kind,s.kind==="product"?s.id:"");
    });
  }
  async function chooseMarket(preferred){
    modal("核对调研摘要","确认后添加到对话。可以修改问题，点击发送后才会调用模型。",'<div id="ai-market-check" class="ai-evidence">正在读取本账号的调研记录…</div>');
    const box=$("#ai-market-check"),v=version;
    const live=()=>valid()&&box.isConnected&&$("#modal").open&&v===version;
    let info;
    try{info=await ask("preview",{kind:preferred.kind,id:"current",selection:preferred.selection});}
    catch(e){if(live())box.textContent=e.message;return;}
    if(!live())return;
    box.innerHTML=`<strong>${esc(info.label)}</strong><pre>${esc(info.text)}</pre>
      <div class="ai-ops"><button class="btn" id="ai-market-cancel">取消</button>
      <button class="btn primary" id="ai-market-use">引用并填写问题</button></div>`;
    $("#ai-market-cancel").onclick=()=>$("#modal").close();
    $("#ai-market-use").onclick=()=>{
      if(!live()||flight)return;
      if(!sources.some(s=>s.digest===info.digest)){
        if(sources.length>=5){box.querySelector("strong").textContent="已选 5 份资料，请先移除一份。";return;}
        sources.push(info);
      }
      if(!draft.trim())draft=preferred.prompt||"";
      error="";
      $("#modal").close();
      chat();
      el("input").focus();
    };
  }
  function choose(kind="keyword",preferred){
    if(["compare","opportunities","briefing","voc-compare"].includes(kind))return chooseMarket(preferred);
    modal("引用看板数据","已选 "+sources.length+" / 5 份。可连续添加不同类型的数据，在提问前核对摘要。",`<div id="ai-picker">
      <div class="ai-ops"><select class="input" aria-label="数据类型">${Object.entries(kinds).map(([k,v])=>`<option value="${k}" ${kind===k?"selected":""}>${v}</option>`).join("")}</select>
      <input class="input" type="search" aria-label="搜索数据" placeholder="搜索名称或 Item ID" maxlength="80"></div>
      <div class="ai-options"></div><div class="ai-preview"></div>
      <div class="ai-ops"><button class="btn" id="ai-cancel">取消</button><button class="btn primary" disabled id="ai-attach">引用这份摘要</button></div></div>`);
    const box=$("#ai-picker"),select=$("select",box),find=$("input",box),rows=$(".ai-options",box),sample=$(".ai-preview",box),attach=$("#ai-attach");
    let serial=0, timer, preview;
    const live=n=>box.isConnected&&$("#modal").open&&n===serial;
    function clear(){
      attach.disabled=true;
      sample.textContent="";
      preview=null;
      return ++serial;
    }
    async function inspect(item){
      const n=clear();
      sample.textContent="正在读取摘要…";
      try{
        const data=await ask("preview",{kind:select.value,id:item.id,site_host:item.site_host,days:item.days});
        if(!live(n))return;
        preview=data;
        sample.innerHTML=`<strong>将发送的摘要 · ${esc(data.label)}</strong><pre>${esc(data.text)}</pre>`;
        attach.disabled=false;
      }catch(e){if(live(n))sample.textContent=e.message;}
    }
    async function query(initial){
      const n=clear();
      rows.textContent="正在查找…";
      find.hidden=select.value==="watch";
      try{
        const result=await ask("sources?"+new URLSearchParams({kind:select.value,q:find.value.trim()}));
        if(!live(n))return;
        rows.innerHTML=result.items.map((r,i)=>`<button data-index="${i}"><b>${esc(r.label)}</b><small>${esc(r.detail)}</small></button>`).join("")||"<p>暂无匹配数据，可切换类型或先去采集。</p>";
        rows.onclick=e=>{
          const btn=e.target.closest("button");
          if(!btn)return;
          for(const b of $$("button",rows))b.setAttribute("aria-pressed",String(b===btn));
          inspect(result.items[Number(btn.dataset.index)]);
        };
        if(initial?.id){
          const i=result.items.findIndex(r=>r.id===initial.id&&(!initial.site_host||r.site_host===initial.site_host));
          if(i>=0)$("button[data-index='"+i+"']",rows).click();
          else inspect(initial);
        }else if(result.items.length===1)$("button",rows).click();
      }catch(e){if(live(n))rows.textContent=e.message;}
    }
    select.onchange=()=>{clearTimeout(timer);find.value="";query();};
    find.oninput=()=>{clearTimeout(timer);clear();rows.textContent="正在查找…";timer=setTimeout(query,260);};
    $("#ai-cancel").onclick=()=>$("#modal").close();
    attach.onclick=()=>{
      if(!preview)return;
      const replace=sources.findIndex(s=>s.kind===preview.kind&&s.id===preview.id&&s.site_host===preview.site_host&&s.days===preview.days);
      if(replace>=0)sources[replace]=preview;
      else if(sources.length<5)sources.push(preview);
      else return toast("最多引用 5 份，请先移除一份。",true);
      error="";
      $("#modal").close();
      chat();
      el("input").focus();
    };
    query(preferred);
  }
  function answer(t,i){
    // Model text never creates arbitrary markup, images, URLs or executable actions.
    const response=esc(t.text).replace(/\*\*([^*\n]{1,160})\*\*/g,"<strong>$1</strong>");
    const data=refs(t);
    const cited=response.replace(/\[([1-5])\]/g,(token,n)=>data[n-1]?citation(data[n-1],n-1,i):token);
    return `<article><div class="ai-user">${esc(t.question)}</div>
      <div class="ai-author">${icon("spark")} ${esc(thread.model)}<small>${esc(date(t.at))}</small></div>
      <div class="ai-response">${cited}</div>
      ${data.length?`<div class="ai-links"><span>核对来源</span>${data.map((s,j)=>citation(s,j,i,true)).join("")}</div>${agentTools.charts(data)}`:""}
      <div class="ai-meta"><button data-report-turn="${i}">存为报告</button><button data-copy="${i}">复制回答</button><button data-reuse="${i}" ${flight?"disabled":""}>再次编辑</button>
      ${t.usage?.total_tokens?`<small>${esc(t.usage.total_tokens)} tokens</small>`:""}</div></article>`;
  }
  function welcome(){
    return `<section class="ai-welcome">
      <span class="ai-logo">${icon("spark")}</span><h2>今天想研究什么？</h2>
      <p>直接提问，或从一份已采集的调研数据开始。</p>
      <div class="ai-ideas">${prompts.map(([k,title,sub])=>`<button data-idea="${k}"><span>${icon(k)}</span><b>${title}</b><small>${sub}</small></button>`).join("")}</div>
    </section>`;
  }
  function chat(){
    mode="chat";
    header(thread?.title||"AI 助手",thread?`<button class="btn small" id="agent-rename" ${flight?"disabled":""}>重命名</button><button class="btn small danger" id="agent-delete" ${flight?"disabled":""}>删除</button>`:
      `<button class="btn small" id="agent-config" ${flight?"disabled":""}>${icon("settings")} 模型设置</button>`);
    history();
    const items=settings.channels.filter(x=>x.configured);
    const enabled=ready();
    content.innerHTML=`<div class="ai-chat">
      <div class="ai-scroll" id="agent-log" role="log"><div class="ai-lines">${thread?thread.turns.map(answer).join(""):flight?"":welcome()}
      ${flight?`<article><div class="ai-user">${esc(draft)}</div><div class="ai-author ai-stream">${icon("spark")} ${streaming?"正在生成…":"正在分析…"}</div><div id="agent-partial" class="ai-response">${esc(partial)}</div></article>`:""}</div></div>
      <div class="ai-footer">
        ${error?`<div class="ai-error" role="alert">${esc(error)}</div>`:""}
        ${enabled?"":thread?'<div class="ai-hint">原渠道已变更，历史对话仅供查看。<button id="agent-restart">新建对话</button></div>':
          '<div class="ai-hint">'+(items.length?"请选择发送渠道。":"首次使用，请先连接个人模型。")+'<button id="agent-setup">管理模型渠道 →</button></div>'}
        <div class="ai-compose">
          ${sources.length&&!flight?`<div class="ai-chips">${sources.map((s,i)=>`<div class="ai-chip">
            <button type="button" data-review="${i}" title="核对引用 · ${esc(s.label)}">[${i+1}] ${esc(s.label)}</button>
            <button type="button" data-remove="${i}" aria-label="移除引用 ${i+1}">×</button></div>`).join("")}</div>`:""}
          ${!flight?`<div class="ai-options-bar">
            <label title="按问题自动匹配数据，发送前可预览和修改"><input type="checkbox" id="agent-auto" ${auto?"checked":""}>自动查数</label>
            <label title="逐段显示回答。渠道不支持时可关闭"><input type="checkbox" id="agent-stream" ${streaming?"checked":""}>流式回答</label>
            <button type="button" id="agent-templates" ${thread&&!enabled?"disabled":""}>${icon("voc")} 提示词模板</button></div>`:""}
          <textarea aria-label="向 AI 助手提问" id="agent-input" placeholder="${auto&&!sources.length?"输入关键词或 Item ID，例如「分析沙发近 30 天的价格走势」":"输入问题，Shift + Enter 换行"}" maxlength="4000" rows="2" ${flight||thread&&!enabled?"disabled":""}></textarea>
          <div class="ai-bar">
            <button class="btn small" id="agent-attach" ${flight||thread&&!enabled?"disabled":""}>${icon("clip")} 引用看板数据${sources.length?" "+sources.length+"/5":""}</button>
            ${thread?`<span class="ai-name">${esc(thread.channel_name)} · ${esc(thread.model)}</span>`:
            `<select id="agent-model" aria-label="本次对话渠道" ${flight?"disabled":""}><option value="">选择模型渠道</option>${items.map(x=>`<option value="${esc(x.id)}" ${x.id===currentId?"selected":""}>${esc(x.name)} · ${esc(x.model)}</option>`).join("")}</select>`}
            <button class="btn primary" id="agent-send">${flight?"停止":icon("send")+"发送"}</button>
          </div>
        </div>
        <p>${flight?"停止后不保存本次回答，已发出的请求仍可能计费。":"问题、引用摘要及最近最多 6 轮对话会发送给所选渠道。AI 结论请核对原始数据。"}</p>
      </div></div>`;
    const input=el("input"),send=el("send"),log=el("log");
    if(!flight)input.value=draft;
    function sync(){send.disabled=!flight&&(!ready()||!draft.trim());}
    sync();
    input.oninput=()=>{draft=input.value;sync();};
    input.onkeydown=e=>{
      if(!e.isComposing&&e.key==="Enter"&&!e.shiftKey&&e.keyCode!==229){
        e.preventDefault();
        if(!flight)send.click();
      }
    };
    send.onclick=()=>action(flight?stop:auto&&!sources.length?matchSources:submit);
    el("attach").onclick=()=>choose(agentHint()?.kind||"keyword");
    if(!flight){
      el("auto").onchange=e=>{auto=e.target.checked;chat();};
      el("stream").onchange=e=>{streaming=e.target.checked;};
      el("templates").onclick=()=>action(()=>agentTools.templates({draft,onUse:text=>{
        if(!valid()||flight||mode!=="chat")return;
        draft=text;error="";chat();el("input").focus();
      }}));
      for(const b of $$("[data-remove]",content))b.onclick=()=>{sources.splice(Number(b.dataset.remove),1);error="";chat();};
      for(const b of $$("[data-review]",content))b.onclick=()=>evidence(sources[b.dataset.review],Number(b.dataset.review));
    }
    if(thread){
      el("rename").onclick=()=>edit(false);
      el("delete").onclick=()=>edit(true);
      if(!enabled)el("restart").onclick=()=>reset();
    }else{
      el("model").onchange=e=>{currentId=e.target.value;error="";chat();};
      el("config").onclick=configure;
      if(!enabled)el("setup").onclick=configure;
    }
    log.onclick=e=>action(async()=>{
      const b=e.target.closest("button");
      if(!b)return;
      if(b.dataset.proof!==undefined){
        evidence(refs(thread.turns[b.dataset.proof])[b.dataset.pos],Number(b.dataset.pos));
      }else if(b.dataset.reportTurn!==undefined){
        reportDesk.archive(thread,Number(b.dataset.reportTurn));
      }else if(b.dataset.copy!==undefined){
        const text=thread.turns[b.dataset.copy].text;
        try{
          await navigator.clipboard.writeText(text);
          toast("已复制回答");
        }catch{
          modal("复制回答","请手动复制选中的内容。",'<textarea id="ai-copy" class="input" rows="8" readonly></textarea>');
          $("#ai-copy").value=text;
          $("#ai-copy").select();
        }
      }else if(b.dataset.reuse!==undefined&&discard()){
        const t=thread.turns[b.dataset.reuse];
        draft=t.question;sources=refs(t).slice();chat();el("input").focus();
      }else if(b.dataset.idea&&discard()){
        draft=prompts.find(p=>p[0]===b.dataset.idea)[3];
        sources=[];
        chat();
        choose(b.dataset.idea);
      }
    });
    if(thread||flight){
      const last=$$("article",log).at(-1);
      if(last)log.scrollTop+=last.getBoundingClientRect().top-log.getBoundingClientRect().top;
    }
  }
  async function matchSources(){
    if(flight||!draft.trim()||!ready())return;
    const hint=agentHint();
    modal("核对自动匹配的数据","仅在当前账号查找。确认前不会发送给模型。",'<section id="ai-match">正在匹配关键词、商品、榜单和评论…</section>');
    const box=$("#ai-match"),v=version;
    const live=()=>box.isConnected&&$("#modal").open&&v===version&&valid();
    matching=true;
    let list;
    try{
      list=await ask("suggest",{question:draft,hint});
    }catch(e){
      if(live())box.textContent=e.message;
      return;
    }finally{matching=false;}
    if(!live())return;
    const items=list.items;
    box.innerHTML=`<p>${esc(list.note)}</p>
      <div class="ai-matches">${items.map((s,i)=>`<div class="ai-match">
        <label><input type="checkbox" ${s.recommended?"checked":""} value="${i}"><b>${esc(s.label)}</b></label>
        <small>${esc(s.reason)}</small>${reference({...s,label:"预览将发送的摘要"})}</div>`).join("")}</div>
      <div class="ai-ops"><button class="btn small" id="ai-manual">手动选择</button>
        <button class="btn small" id="ai-only">仅发问题</button>
        ${items.length?'<button id="ai-match-confirm" class="btn primary"></button>':""}</div>`;
    const picks=()=>$$("input:checked",box).map(b=>items[Number(b.value)]);
    function update(){
      const b=$("#ai-match-confirm");
      if(!b)return;
      const n=picks().length;
      b.textContent="引用并发送（"+n+"）";
      b.disabled=!n;
    }
    function accept(data){
      if(!live())return;
      sources=data;
      $("#modal").close();
      action(submit);
    }
    box.onchange=update;
    update();
    $("#ai-only").onclick=()=>accept([]);
    if(items.length)$("#ai-match-confirm").onclick=()=>accept(picks());
    $("#ai-manual").onclick=()=>{choose(hint?.kind||"keyword");};
  }
  async function receive(payload,token){
    const body=await ask("stream",payload);
    const reader=body.getReader(),decoder=new TextDecoder();
    let buf="",row;
    try{
      while(flight===token){
        const packet=await reader.read();
        buf+=decoder.decode(packet.value,{stream:!packet.done});
        const lines=buf.split("\n");
        buf=lines.pop();
        for(const line of lines){
          if(!line.trim())continue;
          const event=JSON.parse(line);
          if(event.error)throw Error(event.error);
          if(event.done)row=event.done;
          if(event.delta&&flight===token&&!globalThis.serverSignedOut){
            partial+=event.delta;
            const live=valid()&&el("partial");
            if(live){
              const log=el("log"),bottom=log.scrollHeight-log.scrollTop-log.clientHeight<65;
              live.textContent=partial;
              if(bottom)log.scrollTop=log.scrollHeight;
            }
          }
        }
        if(packet.done)break;
      }
    }finally{await reader.cancel().catch(()=>{});}
    if(!row||globalThis.serverSignedOut)throw Error("流式回答中断，请刷新对话确认是否保存。");
    return {...row,turns:[...(thread?.turns||[]),...row.turns]};
  }
  async function stop(){
    const token=flight;
    el("send").disabled=true;
    try{
      let result=await ask("stop",{token});
      if(!result.stopped&&flight===token){
        await new Promise(resolve=>setTimeout(resolve,400));
        if(flight===token)result=await ask("stop",{token});
      }
      if(token===flight&&result.stopped){
        flight=null;
        partial="";
        if(valid())chat();
      }
    }finally{if(valid()&&flight===token)el("send").disabled=false;}
  }
  async function submit(){
    if(flight||!draft.trim()||!ready())return;
    const {id,revision}=channel();
    const token=Array.from(crypto.getRandomValues(new Uint8Array(16)),v=>v.toString(16).padStart(2,"0")).join("");
    flight=token;
    error=partial="";
    chat();
    try{
      const payload={token,question:draft,thread_id:thread?.id,turn_count:thread?.turns.length||0,
        channel_id:id,revision,sources:sources.map(selected)};
      const row=streaming?await receive(payload,token):await ask("send",payload);
      if(flight!==token)return;
      thread=row;
      updateRow(row);
      draft="";sources=[];
    }catch(e){if(flight===token)error=e.message;}
    finally{
      if(flight===token){
        flight=null;
        partial="";
        if(valid()){
          chat();
          if(!$("#modal").open&&!$("#ai-drawer"))el("input").focus({preventScroll:true});
        }
      }
    }
  }
  async function mount(host){
    const n=++seq;
    host.innerHTML='<div class="ai-desk"><p>正在加载 AI 助手…</p></div>';
    root=$(".ai-desk",host);
    const [config,list]=await Promise.all([ask("channels"),ask("threads")]);
    if(n!==seq||!root.isConnected)return;
    settings=config;page=list;
    if(!flight){
      currentId=config.active_id;
      if(thread&&!list.items.some(row=>row.id===thread.id)){
        thread=null;draft=error="";sources=[];
      }
    }
    root.innerHTML=`<div class="ai-rail">
      <button id="agent-new" class="btn primary">＋ 新对话</button>
      <input type="search" aria-label="搜索对话" class="input" id="agent-search" placeholder="搜索对话标题">
      <div class="ai-heading">最近对话 <span id="agent-total"></span><button id="agent-refresh" aria-label="刷新对话">${icon("refresh")}</button></div>
      <div id="agent-history"></div>
      <div class="ai-tabs"><button id="agent-chat">${icon("voc")} 对话</button><button id="agent-settings">${icon("settings")} 模型渠道</button></div></div>
      <div class="ai-stage"><div class="ai-top"><button class="btn small" id="agent-menu" aria-label="对话列表">☰</button>
      <h2 id="agent-title"></h2><div id="agent-tools"></div></div><div id="agent-content"></div></div>`;
    content=el("content");
    el("menu").onclick=()=>root.classList.toggle("ai-open");
    el("new").onclick=()=>{if(guard()&&discard()){el("search").value="";reset();el("input").focus();}};
    el("chat").onclick=()=>{if(guard())chat();};
    el("settings").onclick=()=>{root.classList.remove("ai-open");configure();};
    el("search").oninput=history;
    el("history").onclick=e=>action(async()=>{
      const id=e.target.closest("[data-chat]")?.dataset.chat;
      if(!id||flight||!guard()||!discard())return;
      const v=++version;
      const row=await ask("threads?id="+encodeURIComponent(id));
      if(v===version&&valid())reset(row);
    });
    el("refresh").onclick=()=>action(async()=>{
      if(!guard())return;
      const v=++version;
      const [cfg,updated]=await Promise.all([ask("channels"),ask("threads")]);
      if(v!==version||!valid())return;
      const current=thread&&updated.items.some(row=>row.id===thread.id)?
        await ask("threads?id="+encodeURIComponent(thread.id)):null;
      if(v!==version||!valid())return;
      settings=cfg;currentId=cfg.active_id;page=updated;
      if(thread&&!current){draft=error="";sources=[];}
      thread=current;
      chat();
    });
    chat();
  }
  return {mount,leave,drawer,closeDrawer,evidence};
})();
