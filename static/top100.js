"use strict";
(function(){
  const STATES={queued:"排队中",running:"正在采集",completed:"已完成",partial:"部分完成",failed:"采集失败",cancelled:"已停止"};
  const ACTIVE=new Set(["queued","running"]);
  const QUALITY={complete:"榜单完整",partial:"榜单部分完成",anomaly:"待核对",pending:"校验中"};
  const SORT={best_seller:"Best Seller",best_match:"Best Match"};
  const PAGE_SIZE=20;
  let panel, model, presets=[], runs=[], chosen="", request=0, search="", filter="", page=1, pending=false, exporting=false;
  let builtInPresets=[];
  let scope="first";
  const inventorySelection=new Set();
  let inventoryRows=[],inventoryPage=[],staleHours=24;
  let vocReturn=null;
  const element=id=>panel?.querySelector("#"+id);
  const apiTop=(suffix="",payload)=>extensionAPI("/api/top100/jobs"+suffix,payload);
  const isMounted=()=>Boolean(panel?.isConnected);
  const stateLabel=run=>run.paused?"待手动验证":STATES[run.status]||"—";

  function markup(){
    return `
      <div class="top100-toolbar">
        <section class="panel top100-setup">
          <div class="top100-section-head"><h2>单个榜单</h2></div>
          <form id="top100-form">
            <label class="field"><span>预设榜单</span><select class="input" id="top100-preset"><option value="">选择预设地址</option></select></label>
            <label class="field"><span>Walmart 列表页地址</span><input class="input" id="top100-url" type="url" required maxlength="2000" placeholder="粘贴或编辑 Walmart URL" autocomplete="off" spellcheck="false"></label>
            <div class="top100-form-options">
              <label class="inline-check"><input class="checkbox" id="top100-detail" type="checkbox">同时补抓商品详情</label>
              <label class="top100-workers">详情标签页 <select class="input" id="top100-workers" aria-label="详情标签页"><option value="1">1 个</option><option value="2" selected>2 个</option><option value="3">3 个</option></select></label>
              <button class="btn primary" id="top100-start" type="submit">采集此榜单</button>
              <button class="btn" id="top100-add" type="button">将此地址加入批量</button>
            </div>
          </form>
        </section>
        <section class="panel top100-setup">
          <div class="top100-section-head"><h2>采集快照</h2><span id="top100-status" class="badge" hidden></span></div>
          <label class="field"><span>选择历史采集</span><select class="input" id="top100-history" aria-label="选择历史采集"><option value="">暂无快照</option></select></label>
          <p id="top100-progress" class="top100-note" role="status">等待首次采集。</p>
          <p id="top100-quality" class="top100-note" hidden></p>
          <p id="top100-quality-reason" class="top100-note" hidden></p>
          <p id="top100-detail-progress" class="top100-note" hidden></p>
          <progress id="top100-bar" max="100" value="0" aria-label="采集进度" hidden></progress>
          <div class="top100-run-actions">
            <button class="btn small" id="top100-stop" hidden>停止采集</button>
            <button class="btn small" id="top100-retry" hidden>补抓未完成详情</button>
            <button class="btn small danger" id="top100-delete" hidden>删除快照</button>
          </div>
        </section>
      </div>
      <section class="panel top100-setup top100-batch">
        <div class="top100-section-head"><h2>批量查询并保存 Excel</h2><span id="top100-batch-count" class="badge"></span></div>
        <div class="top100-batch-controls">
          <details id="top100-batch-presets" class="top100-preset-dropdown" data-dropdown>
            <summary class="btn">多选预设榜单</summary>
            <div class="top100-batch-menu">
              <div class="top100-batch-selection" role="group" aria-label="批量选择预设榜单">
                <button class="btn small" id="top100-select-all" type="button" disabled>全选</button>
                <button class="btn small" id="top100-deselect-all" type="button" disabled>取消全选</button>
                <button class="btn small" id="top100-new-preset" type="button">新增个人预设</button>
              </div>
              <div id="top100-batch-choices"></div>
              <div class="top100-batch-footer">
                <span id="top100-selection-count" role="status"></span>
                <button type="button" class="btn small primary" data-dismiss-dropdown>完成</button>
              </div>
            </div>
          </details>
          <button class="btn" id="top100-folder" type="button">选择保存文件夹</button>
          <span id="top100-folder-name"></span>
          <button class="btn primary" id="top100-batch-start" type="button">启动批量查询</button>
          <button class="btn" id="top100-batch-pause" type="button" hidden>当前榜单完成后暂停</button>
          <button class="btn" id="top100-batch-retry" type="button" hidden>重试失败榜单</button>
          <button class="btn" id="top100-batch-clear" type="button" hidden>清空队列</button>
        </div>
        <div class="top100-batch-controls top100-batch-options">
          <label class="top100-workers">批量模式 <select class="input" id="top100-batch-mode"><option value="list">仅采榜单（较快）</option><option value="detail">同时补抓商品详情</option></select></label>
          <label class="top100-workers" id="top100-batch-workers-field" hidden>详情标签页 <select class="input" id="top100-batch-workers" aria-label="批量详情标签页"><option value="1">1 个</option><option value="2" selected>2 个</option><option value="3">3 个</option></select></label>
        </div>
        <p class="top100-note" id="top100-batch-note">仅采榜单仍导出含主图的 Excel。更改模式应用于尚未开始采集的榜单。</p>
        <p class="top100-note" id="top100-batch-status" role="status"></p>
        <ol id="top100-batch-queue" class="top100-queue" aria-label="批量查询顺序" hidden></ol>
      </section>
      <div class="kpis top100-kpis" id="top100-metrics"></div>
      <section class="panel top100-table">
        <div class="panel-head top100-results-head"><div><h2>榜单商品</h2><p id="top100-result-count">快照保存在当前账号下</p><p id="top100-inventory-status" role="status" hidden></p></div>
          <div class="top100-export-buttons">
            <button class="btn small" id="top100-compare" type="button" disabled>竞品对比</button>
            <button class="btn small" id="top100-opportunities" type="button" disabled>智能选品</button>
            <button class="btn small" id="top100-inventory" type="button" title="仅补采当前筛选结果中尚无库存参考的商品" disabled>补采库存参考</button>
            <button class="btn small primary" data-top-export="xlsx" disabled>Excel（含主图）</button>
            <button class="btn small" data-top-export="csv" disabled>CSV</button>
            <button class="btn small" data-top-export="json" disabled>JSON</button>
            <button class="btn small" data-top-export="images" disabled>主图 ZIP</button>
          </div>
        </div>
        <div class="top100-filters">
          <select class="input" id="top100-scope" aria-label="榜单范围"><option value="first">前 100 件</option><option value="all">页面全量</option></select>
          <input class="input" id="top100-search" placeholder="搜索标题、品牌或 Item ID" aria-label="筛选榜单商品" autocomplete="off">
          <select class="input" id="top100-filter" aria-label="筛选角标或详情状态">
            <option value="">全部商品</option><option value="sales">有销量标</option><option value="cart">有加购标</option><option value="pending">详情未补全</option><option value="failed">详情待重试</option><option value="missing-inventory">库存参考缺失</option>
          </select>
          <span class="top100-note" id="top100-export-status" role="status"></span>
        </div>
        <div class="top-stock-toolbar" id="top100-stock-tools" hidden>
          <div class="top-stock-controls">
            <label class="inline-check"><input type="checkbox" class="checkbox" id="top100-stock-page">本页全选</label>
            <button class="row-action" type="button" id="top100-stock-all">全选筛选结果</button>
            <button type="button" class="btn small" id="top100-stock-selected" disabled>刷新选中（0）</button>
            <button class="row-action" type="button" id="top100-stock-clear" hidden>清空</button>
            <span class="top-stock-warning" id="top100-stock-hidden" aria-live="polite"></span>
          </div>
          <div class="top-stock-controls">
            <label for="top100-stock-age">库存有效期</label>
            <input class="input" type="number" id="top100-stock-age" min="1" max="8760" step="1" value="24" required aria-label="库存过期小时数">
            <span>小时</span>
            <button type="button" class="btn small" id="top100-stock-stale" disabled>刷新过期（0）</button>
          </div>
          <div class="top-stock-help">补缺失和刷新过期仅处理筛选结果，勾选跨页保留。按北京时间显示可下单量，与上次有效读数对比。跨邮编差值仅供参考，不能据此推算销量。</div>
        </div>
        <div id="top100-results"></div>
        <p class="chart-note">销量标、加购标和抢购进度按 Walmart 页面原文展示。短横线表示页面未提供或尚未采集。</p>
      </section>`;
  }

  function dateLabel(value){
    return new Intl.DateTimeFormat("zh-CN",{timeZone:"Asia/Shanghai",dateStyle:"short",timeStyle:"medium",hour12:false}).format(new Date(value));
  }

  const stockTime=new Intl.DateTimeFormat("zh-CN",{timeZone:"Asia/Shanghai",year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hour12:false});
  const stockStamp=value=>Number.isFinite(Date.parse(value))?stockTime.format(new Date(value)):"时间未知";
  const hasOldStock=row=>["failed","not_exposed"].includes(row.inventoryStatus);
  const expired=row=>row.orderLimit!=null&&(hasOldStock(row)||!Number.isFinite(Date.parse(row.orderLimitAt))||
    Date.parse(row.orderLimitAt)<=Date.now()-staleHours*3600000);
  const stockTargets=mode=>mode==="selected"?[...inventorySelection]:
    inventoryRows.filter(row=>mode==="stale"?expired(row):row.orderLimit==null).map(row=>row.itemId);

  function inventoryCell(row){
    const issue={failed:"库存读取失败",not_exposed:"商品页未提供"}[row.inventoryStatus];
    const old=row.previousOrderLimit;
    const zip=row.orderLimitZip;
    const priorZip=row.previousOrderLimitZip;
    const changed=zip&&priorZip&&zip!==priorZip;
    const delta=row.orderLimitDelta;
    const note=[row.orderLimitSource==="listing"?"榜单页":row.orderLimitSource==="product"?"商品页":null,
      row.orderLimitAt&&stockStamp(row.orderLimitAt),zip&&"邮编 "+zip,
      old!=null&&`上次 ${num(old)} · ${stockStamp(row.previousOrderLimitAt)} · ${priorZip||"邮编未知"}`,
      issue&&row.inventoryAttemptAt&&"尝试更新 "+stockStamp(row.inventoryAttemptAt),row.inventoryError].filter(Boolean).join(" · ");
    const difference=delta==null?"":`<span class="top-stock-delta ${delta>0?"rise":delta<0?"fall":""}">${delta===0?"持平":(delta>0?"+":"−")+num(Math.abs(delta))}</span>`;
    const caution=issue?issue+" · 保留旧值":expired(row)?"已过期":"";
    const location=changed?`邮编 ${priorZip} → ${zip}`:zip?"邮编 "+zip:"邮编未知";
    return `<td class="top100-number top-stock-cell" data-label="库存参考" title="${esc(note)}">${row.orderLimit==null?issue||"待补采":
      `<strong>${num(row.orderLimit)}</strong>${difference}<small>${stockStamp(row.orderLimitAt)}</small>
        <small${changed?' class="top-stock-warning"':""}>${esc(location)}</small>
        ${caution?`<small class="top-stock-warning">${caution}</small>`:""}`}</td>`;
  }

  function stockControls(locked,reading){
    const tools=element("top100-stock-tools");
    tools.hidden=!model?.rows?.length;
    const check=element("top100-stock-page");
    const selected=inventorySelection.size;
    const checked=rows=>rows.reduce((n,row)=>n+Number(inventorySelection.has(row.itemId)),0);
    const count=checked(inventoryPage),shown=checked(inventoryRows);
    check.indeterminate=count>0&&count<inventoryPage.length;
    check.checked=count>0&&count===inventoryPage.length;
    check.disabled=locked||!inventoryPage.length;
    element("top100-stock-all").disabled=locked||shown===inventoryRows.length;
    element("top100-stock-clear").hidden=!selected;
    element("top100-stock-clear").disabled=locked;
    element("top100-stock-hidden").textContent=selected>shown?`含 ${selected-shown} 件已被筛选隐藏`:"";
    for(const input of panel.querySelectorAll("[data-top-stock]")){
      input.checked=inventorySelection.has(input.dataset.topStock);
      input.disabled=locked;
    }
    const valid=element("top100-stock-age").validity.valid;
    const stale=valid?stockTargets("stale").length:0;
    const missing=stockTargets("missing").length;
    const button=(id,label,count)=>{
      const control=element("top100-"+id);
      control.disabled=locked||!count;
      control.textContent=label+`（${count}）`;
    };
    button("stock-selected","刷新选中",selected);
    element("top100-stock-selected").dataset.selectedCount=String(selected);
    button("stock-stale","刷新过期",stale);
    button("inventory","补采库存参考",missing);
    if(reading)element("top100-inventory").textContent="正在补采库存参考…";
  }

  function batchPending(){
    const {options,index,entries,running}=top100Batch.state;
    return running||Boolean(options&&index<entries.length);
  }

  function renderBatchControls(){
    const {loaded,entries,directory,index,options,running,picking,pauseRequested}=top100Batch.state;
    const busy=runs.some(run=>ACTIVE.has(run.status));
    const supported=typeof window.showDirectoryPicker==="function";
    const runningSnapshot=model&&ACTIVE.has(model.status);
    const batchActive=batchPending();
    const batchOwnsRun=model&&entries[index]?.id===model.id&&batchActive;
    element("top100-start").disabled=pending||busy||batchActive;
    element("top100-detail").disabled=batchActive;
    element("top100-workers").disabled=batchActive||!element("top100-detail").checked;
    element("top100-add").disabled=Boolean(options)||running||pending;
    element("top100-folder").disabled=!supported||running||picking;
    element("top100-folder-name").textContent=directory?directory.name:"未选择文件夹";
    const start=element("top100-batch-start");
    start.disabled=!supported||!loaded||index>=entries.length||running||picking||pending||exporting||(!options&&busy);
    start.setAttribute("aria-busy",String(running||picking));
    if(picking)start.textContent="正在选择文件夹…";
    else if(running)start.textContent=entries[index]?.status?.includes("正在保存 Excel")?"正在保存 Excel…":"批量运行中…";
    else if(options&&index>=entries.length)start.textContent="本批已结束";
    else if(index<entries.length&&!directory)start.textContent=options?"选择文件夹并继续":"选择文件夹并启动";
    else start.textContent=options&&index<entries.length?"继续批量查询":"启动批量查询";
    const mode=element("top100-batch-mode");
    mode.disabled=!loaded||running||picking||Boolean(options&&index>=entries.length);
    element("top100-batch-workers-field").hidden=mode.value!=="detail";
    element("top100-batch-workers").disabled=mode.disabled;
    element("top100-batch-pause").hidden=!running||pauseRequested;
    element("top100-batch-clear").hidden=!entries.length||running;
    element("top100-batch-retry").hidden=running||index<entries.length||!entries.some(entry=>entry.outcome==="failed");
    element("top100-batch-note").hidden=!supported;
    element("top100-batch-status").textContent=supported?top100Batch.state.message:"请选择支持文件夹写入的 Chrome 或 Edge 进行批量查询。";
    element("top100-batch-count").textContent=`已加入 ${entries.length} 个`;
    element("top100-stop").hidden=!runningSnapshot;
    element("top100-delete").hidden=!model||Boolean(runningSnapshot)||Boolean(batchOwnsRun);
    element("top100-retry").hidden=busy||!model||Boolean(batchOwnsRun)||model.detail_ok>=model.item_count;
    stockControls(pending||busy||batchActive,model?.phase==="inventory"&&runningSnapshot);
  }

  function renderBatch(){
    if(!isMounted())return;
    const {entries,options,running}=top100Batch.state;
    renderBatchControls();
    const selected=new Set(entries.map(entry=>entry.url));
    const locked=Boolean(options)||running;
    let checked=0;
    for(const checkbox of element("top100-batch-choices").querySelectorAll("input")){
      checkbox.checked=selected.has(checkbox.value);
      checkbox.disabled=locked;
      if(checkbox.checked)checked++;
    }
    element("top100-select-all").disabled=locked||checked===presets.length;
    element("top100-deselect-all").disabled=locked||checked===0;
    element("top100-selection-count").textContent=`已选 ${checked} / ${presets.length} 个预设`;
    const queue=element("top100-batch-queue");
    queue.hidden=!entries.length;
    queue.innerHTML=entries.map(entry=>`<li><div class="top100-queue-item">
      <div><span class="top100-queue-title" title="${esc(entry.url)}">${esc(entry.name)}</span>
      ${entry.file?`<small>${esc(entry.file)}</small>`:""}${entry.detail?`<small>${esc(entry.detail)}</small>`:""}</div>
      <span class="badge">${esc(entry.status)}</span>
      ${options||running?"":`<button class="btn small" type="button" data-top100-remove="${esc(entry.id)}" aria-label="移除 ${esc(entry.name)}">移除</button>`}
      </div></li>`).join("");
  }

  function renderPresets(builtIn, personal){
    builtInPresets=builtIn;
    const next=[...personal,...builtIn];
    if(JSON.stringify(next)===JSON.stringify(presets))return;
    presets=next;
    const groups=[["我的预设",personal],["系统预设",builtIn]];
    const optionGroups=groups.filter(([,items])=>items.length).map(([title,items])=>
      `<optgroup label="${title}">${items.map(({name,url})=>`<option value="${esc(url)}">${esc(name)}</option>`).join("")}</optgroup>`);
    const single=element("top100-preset");
    single.innerHTML='<option value="">选择预设地址</option>'+optionGroups.join("");
    single.value=presets.some(item=>item.url===element("top100-url").value)?element("top100-url").value:"";
    const choices=element("top100-batch-choices");
    const scroll=choices.scrollTop;
    choices.innerHTML=groups.filter(([,items])=>items.length).map(([title,items])=>`
      <div class="top100-preset-group">${title}</div>
      ${items.map(({id,name,url})=>`<div class="top100-preset-row">
        <label class="inline-check" title="${esc(url)}"><input class="checkbox" type="checkbox" value="${esc(url)}">${esc(name)}</label>
        ${id?`<button class="row-action" type="button" data-top100-edit="${esc(id)}" aria-label="编辑 ${esc(name)}">编辑</button>`:""}
      </div>`).join("")}`).join("");
    choices.scrollTop=scroll;
    renderBatch();
  }

  function openPresetEditor(preset){
    const currentPanel=panel;
    const currentUrl=element("top100-url").value;
    const url=preset?.url??(presets.some(item=>item.url===currentUrl)?"":currentUrl);
    modal(preset?"编辑个人预设":"新增个人预设", "仅当前账号可见", `
      <form id="top100-preset-form">
        <label class="field"><span>榜单名称</span><input class="input" name="name" autofocus required maxlength="80" value="${esc(preset?.name)}" placeholder="例如 家居好物榜"></label>
        <label class="field"><span>榜单 URL</span><input class="input" name="url" type="url" required maxlength="2000" value="${esc(url)}" placeholder="https://www.walmart.com/…"></label>
        <p id="top100-preset-feedback" class="top100-note" role="status"></p>
        <div class="form-actions">
          ${preset?'<button class="btn danger" type="button" id="top100-delete-preset">删除预设</button>':""}
          <button class="btn primary" type="submit">保存预设</button>
        </div>
      </form>`);
    const dialog=document.getElementById("modal");
    const form=document.getElementById("top100-preset-form");
    const feedback=document.getElementById("top100-preset-feedback");
    const buttons=[...form.querySelectorAll("button")];
    async function commit(payload, message){
      buttons.forEach(button=>{button.disabled=true;});
      feedback.textContent="正在保存…";
      try{
        const path="/api/top100/presets"+(preset?"/"+encodeURIComponent(preset.id):"");
        const result=await extensionAPI(path,payload);
        if(panel===currentPanel&&isMounted()){
          request++;
          renderPresets(builtInPresets,result.personal_presets);
          if(!preset)element("top100-batch-choices").scrollTop=0;
        }
        if(form.isConnected&&dialog.open)dialog.close();
        toast(message);
      }catch(error){
        feedback.textContent=error.message;
      }finally{
        buttons.forEach(button=>{button.disabled=false;});
      }
    }
    form.onsubmit=event=>{
      event.preventDefault();
      return commit({name:form.elements.name.value,url:form.elements.url.value},"已保存个人预设");
    };
    const remove=document.getElementById("top100-delete-preset");
    if(remove)remove.onclick=()=>{
      if(window.confirm(`删除个人预设「${preset.name}」？`))return commit({action:"delete"},"已删除个人预设");
    };
  }

  function collectionOptions(){
    return {workers:Number(element("top100-workers").value),detail_enabled:element("top100-detail").checked};
  }

  function batchOptions(){
    return {workers:Number(element("top100-batch-workers").value),detail_enabled:element("top100-batch-mode").value==="detail"};
  }

  function showBatchOptions(options){
    element("top100-batch-mode").value=options?.detail_enabled?"detail":"list";
    element("top100-batch-workers").value=options?.workers||2;
    renderBatchControls();
  }

  function scopedRows(){
    const rows=model?.rows||[];
    return scope==="first"?rows.slice(0,100):rows;
  }

  function renderList(){
    if(!isMounted())return;
    const rows=scopedRows();
    const originalCount=model?.rows?.length||0;
    const inventoryCount=rows.filter(row=>row.orderLimit!=null).length;
    const needle=search.trim().toLowerCase();
    let filtered=rows.filter(row=>{
      if(needle&&![row.title,row.brand,row.itemId].some(val=>String(val||"").toLowerCase().includes(needle)))return false;
      if(filter==="sales")return Boolean(row.salesCount);
      if(filter==="cart")return Boolean(row.cartCount);
      if(filter==="pending")return row.detail!=="ok";
      if(filter==="failed")return row.detail==="failed";
      if(filter==="missing-inventory")return row.orderLimit==null;
      return true;
    });
    filtered=globalThis.savedViews?.filter("top100",filtered)??filtered;
    element("top100-result-count").textContent=rows.length?`已采 ${model.page_count}/${model.expected_pages} 页 · 去重后 ${originalCount} 件 · 当前范围 ${rows.length} 件 · 库存参考 ${inventoryCount}/${rows.length} 件有值`:"快照保存在当前账号下";
    for(const button of panel.querySelectorAll("[data-top-export]"))button.disabled=exporting||!rows.length;
    const pages=Math.max(1,Math.ceil(filtered.length/PAGE_SIZE));
    page=Math.min(page,pages);
    inventoryRows=filtered;
    inventoryPage=filtered.slice((page-1)*PAGE_SIZE,page*PAGE_SIZE);
    renderBatchControls();
    const results=element("top100-results");
    globalThis.savedViews?.mount("top100",results,()=>{page=1;renderList();},()=>({search,scope,filter}),value=>{
      if(scope!==value.scope)inventorySelection.clear();
      element("top100-search").value=search=value.search;
      element("top100-filter").value=filter=value.filter;
      element("top100-scope").value=scope=value.scope;
    });
    if(!filtered.length){
      results.innerHTML=`<div class="top100-empty"><strong>${rows.length?"没有匹配的商品":"暂无榜单数据"}</strong><p>${rows.length?"调整搜索条件或切换筛选。":"从上方开始采集，或选择已有快照。"}</p></div>`;
      return;
    }
    const score=row=>row.rating==null?"—":`<span class="star">★ ${num(row.rating,1)}</span>`;
    const badgeText=(count,text)=>count?`<span class="top100-count" title="${esc(text)}">${esc(count)}</span>`:"—";
    const previous=model.comparison;
    const previousRank=row=>previous?.ranks[row.itemId]||null;
    const movement=row=>{
      const rank=previousRank(row);
      if(!previous)return "—";
      if(rank==null||scope==="first"&&rank>100)return "新进";
      return rank>row.rank?"↑ "+num(rank-row.rank):rank<row.rank?"↓ "+num(row.rank-rank):"持平";
    };
    const html=inventoryPage.map(row=>`
      <tr>
        <td><div class="top-stock-rank"><input type="checkbox" class="checkbox" data-top-stock="${esc(row.itemId)}" aria-label="勾选库存刷新 · Item ${esc(row.itemId)}"><span class="rank-number ${row.rank<=3?"top":""}">${row.rank}</span></div>${previous?`<small class="table-date-zone">${movement(row)}</small>`:""}</td>
        <td class="top100-product">
          ${row.image?`<img src="${esc(row.image)}" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer">`:'<span class="top100-image-placeholder" aria-hidden="true">—</span>'}
          <div><a class="top100-item-link" href="${esc(row.url)}" target="_blank" rel="noopener noreferrer">${esc(row.title)}</a>
            <small>${esc(row.brand||"品牌未知")} · ${esc(row.itemId)} · 第 ${row.page} 页${row.sponsored?" · Sponsored":""}
              <button type="button" class="row-action" data-top100-voc="${esc(row.itemId)}" aria-label="评论分析 · Item ${esc(row.itemId)}" title="查看该商品的 VOC 报告，不会自动采集评论或调用 AI">评论分析 →</button>
              ${watchDesk.star(row.itemId,row.title,"www.walmart.com")}
            </small>
          </div>
        </td>
        <td class="top100-number" data-label="当前价 / 原价" title="${esc(row.priceSource==="product"?"商品页":row.priceSource==="listing"?"榜单页":"")}"><strong>${esc(row.priceText||(row.price==null?"—":money(row.price)))}</strong>${row.wasPrice?`<del>${esc(row.wasPrice)}</del>`:""}</td>
        ${inventoryCell(row)}
        <td class="top100-number" data-label="评分">${score(row)}<small>${row.reviews==null?"—":num(row.reviews)} 条评分/评论</small></td>
        <td data-label="销量标">${badgeText(row.salesCount,row.salesText)}</td>
        <td data-label="加购标">${badgeText(row.cartCount,row.cartText)}</td>
        <td data-label="抢购进度" title="${esc(row.claimText)}">${esc(row.claimText||"—")}</td>
        <td data-label="详情"><span class="badge ${row.detail==="failed"?"warn":""}" title="${esc(row.detailError||"")}">${row.detail==="ok"?"已补全":row.detail==="failed"?"待重试":"待补抓"}</span></td>
      </tr>`).join("");
    const scopedIds=new Set(rows.map(row=>row.itemId));
    const dropped=previous?Object.entries(previous.ranks).filter(([item,rank])=>(scope==="all"||rank<=100)&&!scopedIds.has(item)).length:0;
    results.innerHTML=`
      ${previous?`<p class="chart-note">本次 ${dateLabel(model.created_at)} · 对比 ${dateLabel(previous.previous_at)} · ${dropped} 件跌出当前范围</p>`:""}
      <div class="table-scroll" tabindex="0" aria-label="榜单商品表，可横向滚动">
        <table class="data-table"><thead><tr><th>排名</th><th>商品</th><th>当前价 / 原价</th><th title="Walmart 页面返回的可下单数量">库存参考</th><th>评分</th><th>销量标</th><th>加购标</th><th>抢购进度</th><th>详情</th></tr></thead>
        <tbody>${html}</tbody></table>
      </div>
      <div class="top100-pages"><button class="btn small" id="top100-prev" ${page===1?"disabled":""}>上一页</button><span>第 ${page} / ${pages} 页</span><button class="btn small" id="top100-next" ${page===pages?"disabled":""}>下一页</button></div>`;
    element("top100-prev").onclick=()=>{page--;renderList();};
    element("top100-next").onclick=()=>{page++;renderList();};
    renderBatchControls();
  }

  function renderState(newRuns){
    if(!isMounted())return;
    runs=newRuns;
    const current=model;
    element("top100-history").innerHTML=runs.length?runs.map(run=>`<option value="${esc(run.id)}" ${run.id===chosen?"selected":""}>${esc(run.name)} · ${dateLabel(run.created_at)} · ${esc(QUALITY[run.quality?.state]||stateLabel(run))} · ${run.item_count} 件</option>`).join(""):'<option value="">暂无快照</option>';
    element("top100-progress").textContent=current?.progress||"等待首次采集。";
    const quality=current?.quality;
    for(const id of ["top100-compare","top100-opportunities"]){
      const btn=element(id);
      btn.disabled=quality?.state!=="complete"||!current?.id;
      btn.title=btn.disabled?"完整榜单可用于调研":"查看该榜单的最新完整快照";
    }
    element("top100-quality").hidden=!quality;
    element("top100-quality-reason").hidden=!quality?.reason||quality.reason===current.progress;
    if(quality){
      const observed=quality.observed_sort;
      const requested=quality.requested_sort;
      element("top100-quality").textContent=`${QUALITY[quality.state]} · 已采 ${current.page_count}/${current.expected_pages} 页 · 实际排序 ${SORT[observed]||observed||"未确认"}${requested&&observed!==requested?`（请求 ${SORT[requested]||requested}）`:""} · 邮编 ${quality.observed_zip||"未确认"}`;
      element("top100-quality-reason").textContent=quality.reason;
    }
    const badge=element("top100-status");
    badge.hidden=!current;
    badge.textContent=current?stateLabel(current):"";
    badge.className="badge"+(current?.paused||current?.status==="partial"?" warn":current?.status==="failed"?" error":"");
    const bar=element("top100-bar");
    bar.hidden=!current||!ACTIVE.has(current.status);
    const inventory=current?.inventory;
    const readingInventory=current?.phase==="inventory"&&inventory;
    bar.value=readingInventory?inventory.processed/inventory.total*100:
      current?.phase==="detail"?((current.detail_ok+current.detail_failed)/Math.max(1,current.item_count))*100:
      current?(current.page_count/Math.max(1,current.expected_pages))*100:0;
    const inventoryStatus=element("top100-inventory-status");
    inventoryStatus.hidden=!inventory;
    inventoryStatus.textContent=readingInventory?current.progress:inventory?.message||"";
    const details=element("top100-detail-progress");
    details.hidden=current?.phase!=="detail"||!current.item_count;
    if(!details.hidden)details.textContent=`详情已补 ${current.detail_ok}/${current.item_count} 件 · 未补 ${current.item_count-current.detail_ok} 件`;
    const rows=current?.rows||[];
    const metrics=[["商品",rows.length,"按 Item ID 去重"],["有销量标",rows.filter(row=>row.salesCount).length,"页面显示已售角标"],["有加购标",rows.filter(row=>row.cartCount).length,"页面显示加购角标"],["已补全详情",current?.detail_ok||0,current?.detail_failed?`${current.detail_failed} 件可重试`:"可在采集后补抓"]];
    element("top100-metrics").innerHTML=metrics.map(([label,value,note])=>`<div class="kpi"><div class="kpi-label">${label}</div><div class="kpi-value">${num(value)}<small>件</small></div><div class="kpi-note">${note}</div></div>`).join("");
    renderList();
  }

  async function refresh(target=chosen){
    if(!isMounted())return;
    const seq=++request;
    const {default_url,presets:newPresets,personal_presets:personal=[],runs}=await apiTop();
    let older;
    if(target&&!runs.some(run=>run.id===target)){
      try{
        older=await apiTop("/"+encodeURIComponent(target));
        if(!isMounted()||seq!==request)return;
        runs.push(older);
      }catch(e){
        if(e.status!==404)throw e;
        if(!isMounted()||seq!==request)return;
        toast("这份榜单已删除，请选择其他快照。",true);
      }
    }
    const selected=runs.some(run=>run.id===target)?target:(runs.find(run=>ACTIVE.has(run.status))||
      runs.find(run=>run.quality?.state==="complete")||runs[0])?.id||"";
    const result=older||(selected?await apiTop("/"+encodeURIComponent(selected)):null);
    if(seq!==request||!isMounted())return;
    if(model?.id!==selected)inventorySelection.clear();
    chosen=selected;
    model=result;
    if(vocReturn?.id===selected&&!search&&!filter){
      element("top100-search").value=search=vocReturn.search;
      element("top100-filter").value=filter=vocReturn.filter;
      page=vocReturn.page;
    }
    vocReturn=null;
    renderPresets(newPresets,personal);
    if(!element("top100-url").value)element("top100-url").value=result?.url||default_url;
    element("top100-preset").value=presets.some(item=>item.url===element("top100-url").value)?element("top100-url").value:"";
    renderState(runs);
    if(chosen)globalThis.lookupDesk?.track("top100",chosen);
  }

  async function command(command,mode="missing"){
    if(pending||!model)return;
    const id=model.id;
    const targetScope=scope;
    const params=command==="inventory"?{scope:targetScope,mode,item_ids:stockTargets(mode),stale_hours:staleHours}:{};
    if(command==="delete"&&!window.confirm("删除当前 TOP100 快照及其中的商品记录？"))return;
    pending=true;
    renderBatchControls();
    try{
      if(command==="retry"||command==="inventory")await browserCollector.requireForQuery("top100");
      await apiTop("/"+encodeURIComponent(id),{action:command,...params});
      if(command==="inventory"&&mode==="selected"&&model?.id===id)inventorySelection.clear();
      browserCollector.wake();
    }finally{pending=false;if(isMounted())renderBatchControls();}
    page=1;
    await refresh(command==="delete"?"":id);
  }

  async function mount(root){
    panel=document.createElement("section");
    panel.className="top100-workspace";
    panel.innerHTML=markup();
    root.replaceChildren(panel);
    model=null;
    inventorySelection.clear();
    element("top100-stock-age").value=staleHours;
    presets=[];
    builtInPresets=[];
    search=filter="";
    page=1;
    element("top100-form").onsubmit=event=>{
      event.preventDefault();
      if(pending||batchPending())return;
      action(async()=>{
        pending=true;
        const options={...collectionOptions(),url:element("top100-url").value};
        renderBatchControls();
        try{
          await browserCollector.requireForQuery("top100");
          const result=await apiTop("",options);
          browserCollector.wake();
          search=filter="";
          page=1;
          if(isMounted()){
            element("top100-search").value="";
            element("top100-filter").value="";
          }
          await refresh(result.id);
        }finally{
          pending=false;
          if(isMounted())await refresh();
        }
      });
    };
    element("top100-preset").onchange=event=>{
      if(event.target.value)element("top100-url").value=event.target.value;
    };
    element("top100-url").oninput=event=>{
      element("top100-preset").value=presets.some(item=>item.url===event.target.value)?event.target.value:"";
    };
    element("top100-add").onclick=()=>action(async()=>{
      const input=element("top100-url");
      if(!input.reportValidity())return;
      const list=await extensionAPI(`/api/top100/preview?${new URLSearchParams({url:input.value})}`);
      top100Batch.select([list],true);
    });
    element("top100-select-all").onclick=()=>top100Batch.select(presets,true);
    element("top100-deselect-all").onclick=()=>top100Batch.select(presets,false);
    element("top100-new-preset").onclick=()=>openPresetEditor();
    element("top100-batch-choices").onclick=event=>{
      const id=event.target.closest("[data-top100-edit]")?.dataset.top100Edit;
      if(id)openPresetEditor(presets.find(preset=>preset.id===id));
    };
    element("top100-batch-choices").onchange=event=>{
      const {value,checked}=event.target;
      const list=presets.find(item=>item.url===value);
      if(list)top100Batch.select([list],checked);
    };
    element("top100-batch-queue").onclick=event=>{
      const button=event.target.closest("button[data-top100-remove]");
      if(button)top100Batch.remove(button.dataset.top100Remove);
    };
    element("top100-folder").onclick=()=>action(()=>top100Batch.pick());
    element("top100-batch-start").onclick=()=>action(async()=>{
      const options=batchOptions();
      element("top100-batch-presets").open=false;
      if(!top100Batch.state.directory)await top100Batch.pick();
      if(top100Batch.state.directory)await top100Batch.run(options);
    });
    element("top100-batch-mode").onchange=renderBatchControls;
    element("top100-batch-pause").onclick=top100Batch.pause;
    element("top100-batch-clear").onclick=()=>action(async()=>{
      await top100Batch.clear();
      if(isMounted()&&!top100Batch.state.options&&!top100Batch.state.entries.length)showBatchOptions(null);
    });
    element("top100-batch-retry").onclick=()=>action(top100Batch.retry);
    element("top100-detail").onchange=event=>{element("top100-workers").disabled=!event.target.checked;};
    element("top100-compare").onclick=()=>marketDesk.openCompare(chosen,"top100",[...inventorySelection]);
    element("top100-opportunities").onclick=()=>marketDesk.openGroup("top100",chosen);
    element("top100-history").onchange=event=>action(async()=>{page=1;await refresh(event.target.value);});
    element("top100-results").onclick=event=>{
      const id=event.target.closest("button[data-top100-voc]")?.dataset.top100Voc;
      if(!id||!model)return;
      vocReturn={id:model.id,search,filter,page};
      openProductVoc(id,new URL(model.url).hostname);
    };
    element("top100-search").oninput=event=>{search=event.target.value;page=1;renderList();};
    element("top100-scope").value=scope;
    element("top100-scope").onchange=event=>{scope=event.target.value;inventorySelection.clear();page=1;renderList();};
    const toggle=(ids,checked)=>{
      for(const iid of ids)checked?inventorySelection.add(iid):inventorySelection.delete(iid);
      renderBatchControls();
    };
    element("top100-results").onchange=e=>{
      if(e.target.matches("[data-top-stock]"))toggle([e.target.dataset.topStock],e.target.checked);
    };
    element("top100-stock-page").onchange=e=>toggle(inventoryPage.map(r=>r.itemId),e.target.checked);
    element("top100-stock-all").onclick=()=>toggle(inventoryRows.map(r=>r.itemId),true);
    element("top100-stock-clear").onclick=()=>{inventorySelection.clear();renderBatchControls();};
    element("top100-stock-age").oninput=e=>{
      if(e.target.validity.valid){staleHours=e.target.valueAsNumber;renderList();}
      else renderBatchControls();
    };
    element("top100-stock-age").onchange=e=>{if(!e.target.validity.valid){e.target.value=staleHours;renderList();}};
    for(const mode of ["selected","stale"])element("top100-stock-"+mode).onclick=()=>action(()=>command("inventory",mode));
    element("top100-filter").onchange=event=>{filter=event.target.value;page=1;renderList();};
    for(const commandName of ["stop","retry","delete","inventory"])element("top100-"+commandName).onclick=()=>action(()=>command(commandName));
    for(const button of panel.querySelectorAll("[data-top-export]")){
      button.onclick=()=>action(async()=>{
        if(exporting||!model?.rows.length)return;
        exporting=true;
        renderBatchControls();
        renderList();
        const status=element("top100-export-status");
        try{
          status.textContent="正在准备导出…";
          status.textContent=await top100Export.run(button.dataset.topExport,{...model,rows:scopedRows()},(done,total)=>{
            status.textContent=`正在处理主图 ${done} / ${total}…`;
          });
        }catch(error){
          status.textContent=error.message;
          throw error;
        }finally{exporting=false;if(isMounted())renderBatchControls();renderList();}
      });
    }
    renderState([]);
    renderBatch();
    await Promise.all([refresh(),top100Batch.restore()]);
    if(isMounted())showBatchOptions(top100Batch.state.options);
  }

  window.addEventListener("top100-change",()=>{if(isMounted())action(()=>refresh());});
  window.addEventListener("top100-batch-change",renderBatch);
  window.addEventListener("top100-batch-run",event=>{
    chosen=event.detail;
    page=1;
    if(isMounted())action(()=>refresh(chosen));
  });
  globalThis.top100View={mount,choose(id){chosen=id;vocReturn=null;}};
})();
