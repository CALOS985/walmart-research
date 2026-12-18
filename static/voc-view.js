"use strict";

(() => {
  const PATH = "/api/voc/jobs";
  const MODEL_PATH = "/api/voc/model";
  const ACTIVE = new Set(["queued", "running", "verifying"]);
  const AGAIN = new Set(["verifying", "paused", "stopped", "limited", "failed"]);
  const STATES = {queued:"等待采集",running:"采集中",verifying:"等待人工验证",paused:"已暂停",
    stopped:"已停止",limited:"已到本轮上限",failed:"采集中断",completed:"已遍历评论分页",imported:"导入样本"};
  const TABS = {overview:"分析概览",reviews:"评论明细",product:"商品资料"};
  const CLOUDS = {all:"全部词汇",negative:"差评词汇",positive:"好评词汇",phrases:"英文双词组"};
  const sentiment = {positive:"正面",negative:"负面",neutral:"中性"};
  const VARIANTS = {all:"全部评论",current:"仅当前变体",other:"其他变体",unknown:"归属未知"};
  const METHODS = {"":"全部来源",ai:"AI 标签",rule:"本地规则"};
  const suggestions = new Map([
    ["质量 / 耐用性","核对出现问题的部件和使用时长，区分收货破损与使用中的故障。"],
    ["性能 / 效果","核对买家的使用条件与商品页标注的性能参数。"],
    ["尺寸 / 规格","对照尺寸图、规格单位和买家实际使用的空间。"],
    ["易用 / 清洁","找出评论中操作困难的步骤，检查说明书和清洁指引。"],
    ["外观 / 设计","对比展示图、商品变体和买家描述的外观差异。"],
    ["噪音 / 气味 / 触感","核对出现不适的使用环境，看看是否集中在同一个场景。"],
    ["价格 / 性价比","对比购买价格、配件和实际体验，核对买家的价值预期。"],
    ["物流 / 包装","区分到货时效与包装破损，核对受影响的商品变体。"],
    ["售后 / 退换货","梳理反馈集中在哪个售后环节，核对退换货说明。"],
    ["售前 / 信息准确性","对照商品描述、规格和实际收到的商品。"],
    ["推荐 / 品牌","核对买家不愿推荐的具体原因，区分产品与服务问题。"]
  ]);
  let panel, job, jobs=[], ai={}, tab="overview", reviewPage=1, tag="", reviewRows=[], cloud="all";
  let selected="", seed=null, timer, polling=false, busy=false, generation=0, filterGeneration=0;
  let variantScope="all", tone="", appliedFilters={};
  let topicLabel="", evidenceMethod="", evidenceRows=[], evidenceGeneration=0, emptyStatus="";
  const $=id=>panel.querySelector("#"+id);
  const mounted=()=>panel?.isConnected;
  const n=value=>value==null?"—":Number(value).toLocaleString("zh-CN");
  const percent=value=>value==null?"—":`${value}%`;
  const path=(tail="",id=selected)=>PATH+"/"+encodeURIComponent(id)+tail;
  const time=value=>new Date(value).toLocaleString("zh-CN",{timeZone:"Asia/Shanghai",hour12:false});
  const empty=message=>`<p class="voc-empty">${esc(message)}</p>`;
  const options=(values)=>Object.entries(values).map(([key,label])=>`<option value="${esc(key)}">${esc(label)}</option>`).join("");

  function markup(){
    return `
    <div class="panel voc-toolbar">
      <label><span>历史任务</span><select class="input" id="voc-history"></select></label>
      <span class="badge" id="voc-badge" hidden></span>
      <div class="voc-actions">
        <button class="btn small" type="button" id="voc-toggle-setup" aria-controls="voc-setup" aria-expanded="true" hidden>采集与导入</button>
        <button class="btn small" id="voc-import" type="button">导入评论文件</button>
        <button class="btn small" id="voc-to-compare" type="button">多竞品对比</button>
        <button class="btn small" id="voc-model-open" type="button">配置 AI 模型</button>
      </div>
    </div>
    <div class="voc-setup-grid" id="voc-setup">
      <section class="panel panel-padding voc-setup" aria-labelledby="voc-input-title">
        <h2 id="voc-input-title">采集或导入评论</h2>
        <form id="voc-form">
          <label class="field"><span>Item ID 或 Walmart 商品链接</span><input class="input" id="voc-item" placeholder="输入商品编号或粘贴链接" required maxlength="1000" autocomplete="off"></label>
          <div class="voc-form-grid">
            <label class="field"><span>站点</span><select class="input" id="voc-host"><option value="www.walmart.com">消费者站</option><option value="business.walmart.com">商业站</option></select></label>
            <label class="field"><span>评论排序</span><select class="input" id="voc-sort"><option value="submission-desc">最新发布</option><option value="relevancy">相关度</option></select></label>
            <label class="field"><span>本轮页数</span><input class="input" id="voc-limit" type="number" min="1" max="200" required value="20"></label>
            <label class="field"><span>间隔（秒）</span><input class="input" id="voc-delay" type="number" min="3" max="60" required value="5"></label>
          </div>
          <div class="voc-actions">
            <button class="btn primary" id="voc-start" type="submit">开始采集</button>
          </div>
          <input id="voc-files" type="file" accept=".html,.htm,.json,.csv" multiple hidden>
          <p class="voc-note">支持 HTML、JSON、CSV。浏览器采集时请保持看板打开。</p>
        </form>
      </section>
      <section class="panel panel-padding voc-setup" aria-labelledby="voc-task-title">
        <div class="voc-heading"><h2 id="voc-task-title">采集任务</h2></div>
        <p id="voc-progress" class="voc-task-status" role="status"></p>
        <p id="voc-task-info" class="voc-note"></p>
        <progress id="voc-progress-bar" max="100" value="0" aria-label="评论分页进度" hidden></progress>
        <div id="voc-actions" class="voc-actions">
          <button class="btn small" id="voc-pause" hidden>暂停</button>
          <button class="btn small" id="voc-resume" hidden>继续采集</button>
          <button class="btn small" id="voc-stop" hidden>停止采集</button>
          <button class="btn small" id="voc-position" hidden>指定下一页</button>
        </div>
        <details id="voc-logs" hidden><summary>采集记录</summary><ul id="voc-log-list" class="voc-log-list"></ul></details>
      </section>
    </div>
    <section id="voc-results" class="panel">
      <header class="voc-results-head">
        <div><h2 id="voc-result-title">评论分析</h2><p class="voc-note" id="voc-sample"></p></div>
        <div class="voc-result-tools">
          <label class="field" id="voc-scope-field" hidden><span>评论范围</span>
            <select id="voc-scope" class="input">${options(VARIANTS)}</select>
          </label>
          <div class="voc-actions" id="voc-exports" role="group" aria-label="导出当前筛选结果" hidden>
            <a class="btn small" data-native-download download data-export="csv">CSV</a>
            <a class="btn small" data-native-download download data-export="json">JSON</a>
            <a class="btn small primary" data-native-download download data-export="html">离线报告</a>
          </div>
        </div>
      </header>
      <nav class="voc-tabs" aria-label="VOC 分析分区">
        ${Object.entries(TABS).map(([key,label])=>`<button type="button" data-voc-tab="${key}" aria-pressed="${key==="overview"}">${label}</button>`).join("")}
      </nav>
      <div id="voc-overview" class="voc-content"></div>
      <div id="voc-reviews" class="voc-content" hidden>
        <form id="voc-filters" class="voc-filter-form">
          <label class="field"><span>搜索评论</span><input id="voc-search" class="input" type="search" placeholder="标题、正文或作者" maxlength="160"></label>
          <label class="field"><span>评分</span><select id="voc-star" class="input">${options({"":"全部评分",bad:"差评（1–2 星）",good:"好评（4–5 星）",complaints:"低星与高星（不含 3 星）",none:"无有效评分"})}${[5,4,3,2,1].map(i=>`<option value="${i}">${i} 星</option>`).join("")}</select></label>
          <label class="field"><span>标签来源</span><select id="voc-method" class="input">${options(METHODS)}</select></label>
          <label class="field"><span>购买状态</span><select id="voc-verified" class="input">${options({"":"全部",yes:"已验证购买",no:"未显示验证徽章",unknown:"状态未知"})}</select></label>
          <label class="field"><span>开始日期</span><input id="voc-from" class="input" type="date"></label>
          <label class="field"><span>结束日期</span><input id="voc-to" class="input" type="date"></label>
          <button type="submit" class="btn primary">筛选</button>
          <button type="button" class="btn" id="voc-reset">重置</button>
        </form>
        <p id="voc-review-count" class="voc-note" role="status"></p>
        <div id="voc-review-table"></div>
        <div class="voc-actions voc-pagination">
          <button class="btn small" id="voc-prev">上一页</button><span id="voc-page"></span><button class="btn small" id="voc-next">下一页</button>
        </div>
      </div>
      <div id="voc-product" class="voc-content" hidden></div>
    </section>`;
  }

  function setupOpen(open){
    const toggle=$("voc-toggle-setup");
    $("voc-setup").hidden=!open;
    toggle.setAttribute("aria-expanded",String(open));
    toggle.textContent=open?"收起采集区":"采集任务";
    const button=$("voc-import");
    if(open)$("voc-start").after(button);
    else toggle.after(button);
  }

  function drawTask(){
    if(!mounted())return;
    const using=jobs.some(row=>ACTIVE.has(row.status));
    const placeholder=selected?"":`<option value="" disabled selected>${jobs.length?"选择其他历史任务":"暂无任务"}</option>`;
    $("voc-history").innerHTML=placeholder+jobs.map(row=>`<option value="${esc(row.id)}" ${row.id===selected?"selected":""}>${esc(row.product?.name||"评论报告")} · ${siteName(row.host)} · Item ${esc(row.item_id)} · ${esc(time(row.created_at))}</option>`).join("");
    $("voc-history").disabled=busy||!jobs.length;
    $("voc-toggle-setup").hidden=!job?.count||ACTIVE.has(job.status);
    if($("voc-toggle-setup").hidden&&$("voc-setup").hidden)setupOpen(true);
    $("voc-start").disabled=busy||using;
    $("voc-import").disabled=busy;
    $("voc-badge").hidden=!job;
    $("voc-badge").className="badge"+(job&&["failed","verifying","limited"].includes(job.status)?" warn":"");
    $("voc-badge").textContent=STATES[job?.status]||"";
    $("voc-progress").textContent=job?.progress||emptyStatus||"输入商品后可采集或导入评论。";
    $("voc-task-info").textContent=job?`已保存 ${n(job.count)} 条 · 已采 ${n(job.pages_completed.length)}/${n(job.total_pages)} 页 · 去重 ${n(job.duplicates)} 条`:"";
    $("voc-progress-bar").hidden=!job?.total_pages;
    if(job?.total_pages)$("voc-progress-bar").value=Math.min(100,100*job.pages_completed.length/job.total_pages);
    $("voc-pause").hidden=!job||!ACTIVE.has(job.status);
    $("voc-stop").hidden=!job||(!ACTIVE.has(job.status)&&job.status!=="paused");
    $("voc-resume").hidden=!job||!AGAIN.has(job.status);
    $("voc-resume").textContent=job?.status==="verifying"?"验证后继续":"继续采集";
    $("voc-position").hidden=!job||!AGAIN.has(job.status)||job.status==="verifying";
    for(const button of $("voc-actions").querySelectorAll("button"))button.disabled=busy;
    $("voc-logs").hidden=!job?.logs.length;
    $("voc-log-list").innerHTML=job?.logs.slice(-12).reverse().map(row=>`<li><time>${esc(time(row.time))}</time>${esc(row.text)}</li>`).join("")||"";
    $("voc-result-title").textContent=job?.product?.name||"评论分析";
    $("voc-sample").textContent=job?[
      siteName(job.host),`Item ${job.item_id}`,job.shared_variant_reviews?"Walmart 多变体共用评论":"",
      `${VARIANTS[job.variant_scope||"all"]} ${n(job.analysis?.metrics.count)} / ${n(job.count)} 条`,
      job.total_text!=null?`网站文字评论 ${n(job.total_text)} 条`:"",
      job.total_rating!=null?`全部评分 ${n(job.total_rating)} 条`:""
    ].filter(Boolean).join(" · "):"";
    $("voc-results").hidden=!job;
    $("voc-scope-field").hidden=!job;
    if(job?.variant_counts){
      $("voc-scope").innerHTML=options(Object.fromEntries(Object.entries(VARIANTS)
        .map(([key,label])=>[key,`${label} · ${n(job.variant_counts[key])} 条`])));
      $("voc-scope").value=variantScope;
    }
    updateExports();
  }

  function updateExports(){
    $("voc-exports").hidden=!job?.count;
    if(!job)return;
    const filters=tab==="reviews"?appliedFilters:{};
    for(const link of $("voc-exports").querySelectorAll("a")){
      const query=new URLSearchParams({format:link.dataset.export,variant:variantScope,...filters});
      link.href=path("/export?"+query);
      link.title=tab==="reviews"?"导出评论明细的当前筛选结果":"导出当前评论范围";
    }
  }

  function reasons(title,data,group,polarity,highStar=false){
    const items=data.items.slice(0,8).map(item=>`
      <button type="button" class="voc-reason" data-voc-tag="${esc(item.label)}" data-voc-group="${group}" data-voc-tone="${polarity}"><span>${esc(item.label)}</span><b>${n(item.count)} 条 · ${percent(item.percent)}</b></button>
      ${item.examples[0]?`<p class="voc-quote">${esc(item.examples[0].text.slice(0,220))}</p>`:""}`).join("");
    const note=highStar?`在 ${n(data.denominator)} 条 4–5 星评论中，${n(data.count)} 条提到负面方面。`:`样本 ${n(data.denominator)} 条 · 未识别原因 ${n(data.unmatched)} 条`;
    return `<section class="voc-block${highStar?" voc-high-star":""}"><div class="voc-heading"><h3>${title}</h3>
      ${highStar&&data.count?`<button type="button" class="btn small" data-voc-group="good" data-voc-tone="negative">查看 ${n(data.count)} 条抱怨</button>`:""}</div>
      <p class="voc-note">${note}</p>
      ${items||empty("暂无可统计的原因。")}</section>`;
  }

  // A rating cannot be both low and high. Within each group the server
  // already counts each review once per label, regardless of tag count.
  function priorities(analysis){
    const groups=new Map();
    for(const [name,source] of [["bad",analysis.negative],["high",analysis.high_star_complaints]]){
      for(const {label,count} of source.items){
        if(!groups.has(label))groups.set(label,{label,bad:0,high:0});
        groups.get(label)[name]=count;
      }
    }
    return [...groups.values()].sort((a,b)=>b.bad-a.bad||b.high-a.high).slice(0,3);
  }

  function brief(a,top){
    const m=a.metrics, high=a.high_star_complaints.count;
    const headline=top?.bad?`${n(m.bad)} 条差评中，${n(top.bad)} 条提到「${top.label}」`:
      top?`${n(top.high)} 条高星评论提到「${top.label}」方面的不足`:
      m.bad?`有 ${n(m.bad)} 条差评，暂未识别出具体问题`:
      m.rated?"当前样本未发现差评或带有负面标签的高星评论":"当前范围暂无有效评分";
    const context=[top?.bad&&high?`另有 ${n(high)} 条高星评论提到不足`:"",
      a.negative.unmatched?`${n(a.negative.unmatched)} 条差评待人工判断`:"",
      m.rated<30?"样本少于 30 条，仅供参考":""].filter(Boolean);
    return `<div class="voc-brief">
      <div><strong>${esc(headline)}</strong>${context.length?`<p class="voc-note">${context.join(" · ")}</p>`:""}</div>
      ${m.bad?`<button type="button" data-voc-group="bad" class="btn small">查看 ${n(m.bad)} 条差评</button>`:""}
    </div>`;
  }

  function topicsMarkup(topics){
    const reviewed=new Set(job.reviewed_topics||[]);
    return `<div class="voc-heading"><h3>建议优先复核</h3>
      <span class="voc-note" role="status">已复核 ${topics.filter(t=>reviewed.has(t.label)).length} / ${topics.length}</span></div>
      ${topics.map(({label,bad,high},i)=>{
        const counts=[bad?`${n(bad)} 条差评`:"",high?`${n(high)} 条高星反馈`:""].filter(Boolean);
        const tip=suggestions.get(label)||"对照原文和商品变体，核实问题出现的使用场景。";
        return `<button class="voc-topic" type="button" aria-pressed="${label===topicLabel}" data-voc-topic="${i}" aria-controls="voc-evidence-panel">
          <span class="voc-actions"><span class="voc-index">0${i+1}</span><strong>${esc(label)}</strong>
          ${reviewed.has(label)?'<span class="badge">已复核</span>':""}</span>
          <span class="voc-tip">${esc(tip)}</span>
          <span class="voc-heading"><span>${counts.join(" · ")}</span><b>查看 ${n(bad+high)} 条原文 →</b></span>
        </button>`;
      }).join("")}`;
  }

  function topicFilters(){
    return {variant:variantScope,tag:topicLabel,sentiment:"negative",star:"complaints",method:evidenceMethod};
  }

  function evidenceControls(){
    const topics=priorities(job.analysis);
    const reviewed=new Set(job.reviewed_topics||[]);
    const next=topics.findIndex(t=>t.label!==topicLabel&&!reviewed.has(t.label));
    $("voc-topics").innerHTML=topicsMarkup(topics);
    $("voc-topic-actions").innerHTML=`${next>=0?`<button class="row-action" type="button" data-voc-topic="${next}">下一项待复核 →</button>`:"<span></span>"}
      <button type="button" class="btn small ${reviewed.has(topicLabel)?"":"primary"}" id="voc-topic-toggle">
      ${reviewed.has(topicLabel)?"撤销复核":"标记已复核"}</button>`;
    $("voc-topic-toggle").onclick=()=>respond(async()=>{
      const label=topicLabel,id=selected,scope=variantScope,origin=panel;
      const button=$("voc-topic-toggle");
      button.disabled=true;
      try{
        const result=await extensionAPI(path("/review-topic"),{label,variant:scope,
          reviewed:!reviewed.has(label),revision:job.topic_revisions?.[label]});
        if(!mounted()||panel!==origin||id!==selected||scope!==variantScope||!$("voc-topics"))return;
        job.reviewed_topics=result.reviewed_topics;
        evidenceControls();
      }finally{button.disabled=false;}
    });
  }

  async function showEvidence(){
    const request=++evidenceGeneration, target=$("voc-topic-quotes");
    evidenceRows=[];
    $("voc-topic-title").textContent=topicLabel;
    $("voc-topic-actions").hidden=true;
    target.innerHTML=empty("正在读取评论原文…");
    const current=()=>target.isConnected&&request===evidenceGeneration;
    let data;
    try{
      data=await extensionAPI(path("/reviews?"+new URLSearchParams(topicFilters())));
    }catch{
      if(current()){
        target.innerHTML=empty("评论读取失败。")+'<button class="btn small" type="button" id="voc-retry">重试</button>';
        $("voc-retry").onclick=showEvidence;
      }
      return;
    }
    if(!current())return;
    evidenceRows=data.rows.slice(0,3);
    if(!evidenceRows.length){
      target.innerHTML=empty("此来源没有匹配的原文，可切换为全部来源。");
      return;
    }
    target.innerHTML=evidenceRows.map((row,index)=>{
      const tag=row.analysis.tags.find(t=>t.label===topicLabel&&t.sentiment==="negative"&&t.dimension!=="人群与场景");
      return `<button type="button" class="voc-excerpt" data-voc-excerpt="${index}">
        <span class="voc-heading"><span class="voc-actions"><b>★ ${n(row.rating)}</b>${esc(row.date||"日期未知")}</span>
        <span class="badge ${row.analysis.method==="ai"?"":"voc-rule"}">${row.analysis.method==="ai"?"AI 标签":"本地规则"}</span></span>
        <span class="voc-excerpt-body">${esc(tag?.evidence||row.text||row.title)}</span>
        <span class="voc-heading"><span>${esc(reviewOrigin(row))}</span><strong>完整评论 ↗</strong></span>
      </button>`;
    }).join("")+`<button type="button" id="voc-topic-all" class="row-action">在评论明细查看 ${n(data.total)} 条匹配原文 →</button>`;
    $("voc-topic-all").onclick=()=>filterReviews(topicFilters());
    $("voc-topic-actions").hidden=false;
  }

  function selectTopic(index){
    topicLabel=priorities(job.analysis)[index].label;
    evidenceMethod=$("voc-topic-method").value="";
    evidenceControls();
    showEvidence();
    if(matchMedia("(max-width:800px)").matches)$("voc-evidence-panel").scrollIntoView({block:"start"});
    else $("voc-topics").querySelector('[aria-pressed="true"]').focus({preventScroll:true});
  }

  // This panel is local to a report and its variant scope. Discard stale
  // responses after a job switch, an analysis refresh or a close/reopen.
  function bindChanges(){
    const toggle=$("voc-change-toggle"), box=$("voc-changes");
    if(!toggle)return;
    const peers=jobs.filter(row=>row.host===job.host&&row.item_id!==job.item_id&&row.sort===job.sort&&
      row.source===job.source&&row.count&&!ACTIVE.has(row.status)&&row.ai_status!=="running");
    let turn=0, filters={}, result=null;
    function close(){
      ++turn;
      box.hidden=true;
      toggle.setAttribute("aria-expanded","false");
      toggle.textContent="看新增问题";
      toggle.focus({preventScroll:true});
    }
    toggle.onclick=()=>{
      if(!box.hidden){close();return;}
      result=null;
      box.hidden=false;
      toggle.setAttribute("aria-expanded","true");
      toggle.textContent="收起复盘";
      load(filters);
    };
    const titles={fresh:"本次新采",published:"其中新发布",all:"本次全部"};
    function coverage(stats,id){
      return `<div class="voc-change-stats">${id?`<strong>Item ${esc(id)}</strong>`:""}
        <span>1–2 星差评 <b>${n(stats.bad)}</b> 条</span>
        <span>AI 覆盖 <b>${n(stats.ai)} / ${n(stats.bad)}</b>${stats.bad?" · "+percent(stats.coverage):""}</span>
        <span>本地规则 ${n(stats.rule)} 条</span></div>`;
    }
    function render(a){
      const current=a.current, peer=a.peer;
      const origin=peer?`按评论发布日期对照，两款商品均取 ${a.start} 至 ${a.end}（含首尾）。实际采集深度和分析覆盖率可能不同。`:
        a.previous_at?`上次记录 ${time(a.previous_at)}（北京时间）。新采指同站点、同商品及所选变体范围下，历史未见的评论 ID。新发布只计新采中发布日期晚于 ${a.since} 且不晚于 ${a.end} 的评论。`:
          "当前范围首次有记录，已作为基准。再次采集或导入同一商品后，可查看新增评论。";
      const ratio=(count,share,stats)=>a.small?`${n(count)} 条`:`${n(count)} / ${n(stats.analyzed)} · ${percent(share)}`;
      const chooser=peers.length?`<select id="voc-change-compare" class="input" aria-label="选择对照商品">
        <option value="">对照其他商品 · 近 30 天</option>${peers.map(row=>`<option value="${esc(row.id)}" ${filters.compare===row.id?"selected":""}>Item ${esc(row.item_id)} · ${esc(time(row.created_at))}</option>`).join("")}
      </select>`:"";
      const side=peer&&a.side==="peer"?a.peer_item:job.item_id;
      const note=a.small?`${peer?"至少一方":"当前来源"}已分析差评不足 ${a.minimum} 条，仅列出条数和原文，不计算主题占比。`:
        "占比按本主题差评数除以当前来源已分析的差评数计算。一条评论可提及多个问题，同主题只计一次。";
      box.innerHTML=`<div class="voc-heading">
        <div><h3>新增问题复盘</h3><span class="voc-note">${esc(VARIANTS[variantScope])} · 沿用已有标签，不消耗模型额度</span></div>
        <div class="voc-actions">${chooser}
          <select id="voc-change-method" class="input" aria-label="复盘标签来源">
            <option value="ai" ${a.method==="ai"?"selected":""}>AI 标签</option>
            <option value="rule" ${a.method==="rule"?"selected":""}>本地规则</option>
          </select>
          <button type="button" data-change-close class="row-action">收起</button>
        </div>
      </div>
      <div class="voc-change-windows">${Object.entries(titles).map(([key,name])=>{
        const disabled=key!=="all"&&!a.previous_at, v=a.counts[key];
        return `<button type="button" data-window="${key}" aria-pressed="${a.window===key}" ${disabled?"disabled":""}>
          <span>${name}</span><strong>${disabled?"—":n(v.total)+" 条"}</strong>
          <small>${disabled?"缺少历史记录":"其中差评 "+n(v.bad)+" 条"}</small></button>`;
      }).join("")}</div>
      <p class="voc-note">${esc(origin)}${a.shared?` 两款商品有 ${n(a.shared)} 条共用评论，已从双方样本中剔除。`:""}</p>
      <div class="voc-change-summary">${coverage(current,peer?job.item_id:"")}${peer?coverage(peer,a.peer_item):""}</div>
      <div class="voc-analysis-grid">
        <div>
          <h3>${peer?"两款商品的差评主题":titles[a.window]+" · 差评主题"} · ${esc(METHODS[a.method])}</h3>
          <p class="voc-note">${note}</p>
          ${peer?`<div class="voc-change-row peer voc-note"><span>问题</span><span>当前商品</span><span>对照商品</span></div>`:""}
          <button type="button" class="voc-change-row ${peer?"peer":""}" data-issue="-1" aria-pressed="${!a.topic}"><span>全部差评</span>
            <span>${n(current.analyzed)} 条</span>${peer?`<span>${n(peer.analyzed)} 条</span>`:""}</button>
          ${a.topics.map((issue,i)=>`<button type="button" class="voc-change-row ${peer?"peer":""}" data-issue="${i}" aria-pressed="${a.topic===issue.label}">
            <span>${esc(issue.label)}</span><span>${ratio(issue.count,issue.percent,current)}</span>
            ${peer?`<span>${ratio(issue.peer_count,issue.peer_percent,peer)}</span>`:""}</button>`).join("")}
          ${a.topics.length?"":empty(current.bad&&!current.analyzed?"此来源暂无差评，可切换标签来源。":current.bad?"所选差评未识别出负面主题，可直接查看原文。":"当前范围暂无差评。")}
        </div>
        <div id="voc-change-evidence">
          <div class="voc-heading"><h3>${esc(a.topic||"差评原文")} · ${n(a.total)} 条</h3>
            ${peer?`<select id="voc-change-side" class="input" aria-label="选择原文商品"><option value="current">当前商品</option><option value="peer" ${a.side==="peer"?"selected":""}>对照商品</option></select>`:""}</div>
          ${a.rows.map((row,i)=>{
            const tag=row.analysis.tags.find(t=>(!a.topic||t.label===a.topic)&&t.sentiment==="negative"&&t.dimension!=="人群与场景");
            return `<button type="button" class="voc-excerpt" data-change-review="${i}">
              <span class="voc-heading"><b>★ ${n(row.rating)} · ${esc(row.date||"日期未知")}</b><span>${esc(reviewOrigin(row,side))}</span></span>
              <span class="voc-excerpt-body">${esc(tag?.evidence||row.text||row.title||"仅评分")}</span>
              <span class="voc-heading"><span>${esc(tag?.label||"未识别负面主题")}</span><strong>完整评论 ↗</strong></span>
            </button>`;
          }).join("")||empty("当前范围没有匹配原文。")}
          ${a.pages>1?`<div class="voc-heading voc-note"><button type="button" class="row-action" data-change-page="-1" ${a.page===1?"disabled":""}>上一页</button>
            ${n(a.page)} / ${n(a.pages)} <button type="button" class="row-action" data-change-page="1" ${a.page===a.pages?"disabled":""}>下一页</button></div>`:""}
        </div>
      </div>`;
    }
    async function load(next,focusEvidence=false){
      const ticket=++turn;
      filters=next;
      box.setAttribute("aria-busy","true");
      if(!result)box.innerHTML='<p role="status" class="voc-empty">正在对照已保存的评论…</p>';
      try{
        const data=await extensionAPI(path("/changes?"+new URLSearchParams({...next,variant:variantScope})));
        if(ticket!==turn||!box.isConnected)return;
        result=data;
        filters={...next,method:data.method,window:data.window,page:data.page,side:data.side,topic:data.topic};
        render(data);
        if(focusEvidence&&matchMedia("(max-width:800px)").matches)$("voc-change-evidence").scrollIntoView({block:"start"});
      }catch{
        if(ticket!==turn||!box.isConnected)return;
        result=null;
        box.innerHTML=empty("复盘数据暂时无法读取。")+'<button class="btn small" type="button" data-change-retry>重试</button>';
      }finally{if(ticket===turn)box.setAttribute("aria-busy","false");}
    }
    box.onchange=event=>{
      const {id,value}=event.target;
      if(id==="voc-change-method")load({...filters,method:value,topic:"",page:1});
      if(id==="voc-change-compare")load({window:value?"compare":"all",compare:value,method:filters.method});
      if(id==="voc-change-side")load({...filters,side:value,page:1});
    };
    box.onclick=event=>{
      const data=event.target.closest("button")?.dataset;
      if(!data)return;
      if(data.changeClose!==undefined)return close();
      if(data.changeRetry!==undefined)return load(filters);
      if(!result||box.getAttribute("aria-busy")==="true")return;
      if(data.window)return load({window:data.window,method:filters.method});
      if(data.issue!==undefined){
        const issue=result.topics[Number(data.issue)];
        return load({...filters,topic:issue?.label||"",page:1,side:issue&&!issue.count?"peer":"current"},true);
      }
      if(data.changePage)return load({...filters,page:result.page+Number(data.changePage)},true);
      if(data.changeReview!==undefined)showReview(result.rows[Number(data.changeReview)],result.side==="peer"?result.peer_item:job.item_id);
    };
  }

  function drawOverview(){
    const a=job?.analysis;
    if(!a){$("voc-overview").innerHTML=empty("采集或导入评论后，这里显示评分、趋势和原因。");return;}
    const m=a.metrics;
    const cards=[
      ["平均评分",n(m.average),`有效评分 ${n(m.rated)} 条`],
      ["差评率",percent(m.bad_rate),`${n(m.bad)} 条 · 1–2 星`],
      ["好评率",percent(m.good_rate),`${n(m.good)} 条 · 4–5 星`],
      ["近 30 天",n(m.recent_count),`近期差评率 ${percent(m.recent_bad_rate)}`],
      ["验证购买",percent(m.verified_rate),`状态已知 ${n(m.verified_known)} 条`],
      ["有图或视频",percent(m.media_rate),`状态已知 ${n(m.media_known)} 条`]
    ];
    const months=a.trend.slice(-18);
    const max=Math.max(1,...months.map(row=>row.count));
    const aiRunning=job.ai_status==="running";
    const topics=priorities(a);
    const ready=topics.length&&!aiRunning&&!ACTIVE.has(job.status);
    const aiCount=m.ai_count||0;
    $("voc-overview").innerHTML=`
      <section class="voc-ai">
        <div class="voc-ai-data">
          <button type="button" data-voc-method="ai" ${aiCount?"":"disabled"} title="查看 AI 分析的评论">
            AI 已分析 <strong>${n(aiCount)} / ${n(m.count)}</strong> 条
            ${m.count?`<span class="badge">覆盖 ${percent(Math.round(aiCount*1000/m.count)/10)}</span>`:""}
          </button>
          <button type="button" data-voc-method="rule" ${m.count>aiCount?"":"disabled"}>本地规则 <b>${n(m.count-aiCount)}</b> 条</button>
        </div>
        <div class="voc-actions">
          <span>${esc(ai.configured?`${ai.label} · ${ai.model}`:"配置个人模型后即可启用 AI")}</span>
          ${m.count&&!aiRunning&&!ACTIVE.has(job.status)?'<button id="voc-change-toggle" type="button" class="btn small" aria-expanded="false" aria-controls="voc-changes">看新增问题</button>':""}
          ${aiRunning?'<button id="voc-ai-stop" type="button" class="btn small">停止 AI 分析</button>':
            `<button id="voc-ai-start" type="button" class="btn small primary" ${!ai.configured||m.count===aiCount||ACTIVE.has(job.status)?"disabled":""}>AI 语义分析</button>`}
        </div>
        ${job.ai_message?`<p class="voc-note" role="status">${esc(job.ai_message)}${aiRunning?` ${n(job.ai_done)}/${n(job.ai_total)} 条`:""}</p>`:""}
      </section>
      <section class="voc-block voc-changes" id="voc-changes" aria-label="新增问题复盘" hidden></section>
      ${m.count?brief(a,topics[0]):empty("当前范围暂无评论。请选择其他评论范围或采集更多评论。")}
      ${ready?`<div class="voc-analysis-grid voc-focus">
        <section id="voc-topics" class="voc-block"></section>
        <section class="voc-block" id="voc-evidence-panel">
          <div class="voc-heading">
            <div><span class="voc-note">相关原文节选</span><h3 id="voc-topic-title" aria-live="polite"></h3></div>
            <select class="input" aria-label="筛选原文来源" id="voc-topic-method">${options(METHODS)}</select>
          </div>
          <div id="voc-topic-quotes"></div>
          <div id="voc-topic-actions" class="voc-heading" hidden></div>
        </section>
      </div>`:""}
      <div class="voc-metrics">${cards.map(([title,value,detail])=>`<article><h3>${title}</h3><strong>${value}</strong><p>${esc(detail)}</p></article>`).join("")}</div>
      <div class="voc-analysis-grid">
        <section class="voc-block"><h3>星级分布</h3>
          ${m.rated?a.stars.map(row=>`<button type="button" class="voc-bar-row" data-voc-star="${row.star}"><span>${row.star} 星</span><span class="voc-track"><i style="width:${row.percent||0}%"></i></span><b>${n(row.count)}</b></button>`).join(""):empty("暂无有效评分。")}
        </section>
        <section class="voc-block"><h3>月度趋势</h3>
          <div class="voc-trend">${months.length?months.map(row=>`<div class="voc-trend-row"><span>${esc(row.month)}</span><span class="voc-track"><i style="width:${100*row.count/max}%"></i></span><b>${n(row.count)} 条</b><span>${n(row.average)} 分</span><span>差评 ${percent(row.bad_rate)}</span></div>`).join(""):empty("暂无有效日期。")}</div>
        </section>
        ${reasons("差评原因",a.negative,"bad","negative")}
        ${reasons("好评原因",a.positive,"good","positive")}
        ${reasons("高星中的抱怨",a.high_star_complaints,"good","negative",true)}
      </div>
      <section class="voc-block voc-spaced"><h3>四维价值标签</h3><div class="voc-dimensions">
        ${a.dimensions.map(group=>`<div><h4>${esc(group.dimension)}</h4>${group.items.length?group.items.map(item=>`<button type="button" class="voc-reason" data-voc-tag="${esc(item.label)}"><span>${esc(item.label)}</span><b>${n(item.count)}</b></button>`).join(""):empty("暂无标签。")}</div>`).join("")}
      </div></section>
      <div class="voc-analysis-grid voc-spaced">
        <section class="voc-block"><div class="voc-heading"><h3>关键词云</h3><button class="btn small" type="button" id="voc-png">下载 PNG</button></div>
          <label class="field"><span>词汇范围</span><select class="input" id="voc-cloud-type">${options(CLOUDS)}</select></label>
          <div id="voc-cloud" class="voc-cloud"></div>
          <form id="voc-words" class="voc-actions"><input class="input" id="voc-excluded" maxlength="1000" aria-label="排除词" value="${esc(job.stopwords)}" placeholder="输入要排除的词，用空格分隔"><button type="submit" class="btn small">应用排除词</button></form>
        </section>
        <section class="voc-block"><h3>样本与风险提示</h3>
          ${a.risks.length?`<ul class="voc-risk">${a.risks.map(item=>`<li class="${item.level==="warning"?"warn":""}">${esc(item.text)}</li>`).join("")}</ul>`:empty("当前样本未触发规则风险。")}
        </section>
      </div>`;
    bindChanges();
    if(ready){
      if(!topics.some(t=>t.label===topicLabel))topicLabel=topics[0].label;
      $("voc-topic-method").value=evidenceMethod;
      $("voc-topic-method").onchange=event=>{evidenceMethod=event.target.value;showEvidence();};
      evidenceControls();
      if(tab==="overview")showEvidence();
    }
    $("voc-cloud-type").value=cloud;
    drawCloud();
    $("voc-cloud-type").onchange=event=>{cloud=event.target.value;drawCloud();};
    $("voc-png").onclick=downloadCloud;
    $("voc-words").onsubmit=event=>{event.preventDefault();action(async()=>{
      await extensionAPI(path(),{action:"words",words:$("voc-excluded").value});
      await openJob(selected);
    });};
    if($("voc-ai-start"))$("voc-ai-start").onclick=aiConsent;
    if($("voc-ai-stop"))$("voc-ai-stop").onclick=()=>action(async()=>{
      await extensionAPI(path("/ai-stop"),{});
      await openJob(selected);
    });
  }

  function drawCloud(){
    const words=job.analysis.words[cloud].slice(0,30);
    const max=Math.max(1,...words.map(word=>word.count));
    $("voc-cloud").innerHTML=words.length?words.map(row=>
      `<button type="button" data-voc-word="${esc(row.word)}" style="font-size:${12+16*row.count/max}px" title="${n(row.count)} 次">${esc(row.word)}</button>`).join(""):empty("暂无关键词。");
    $("voc-png").disabled=!words.length;
  }

  function downloadCloud(){
    const words=job.analysis.words[cloud].slice(0,30);
    if(!words.length)return;
    const canvas=document.createElement("canvas");
    canvas.width=1100; canvas.height=700;
    const ctx=canvas.getContext("2d");
    ctx.fillStyle="#f5f8f7";ctx.fillRect(0,0,1100,700);
    ctx.fillStyle="#153640";ctx.font="bold 34px sans-serif";ctx.fillText(`Walmart VOC · ${job.item_id}`,38,62);
    const max=words[0].count;
    let x=38,y=130;
    for(const word of words){
      ctx.font=`bold ${18+26*word.count/max}px sans-serif`;
      const measured=ctx.measureText(word.word).width+32;
      if(x+measured>1070){x=38;y+=62;}
      if(y>670)break;
      ctx.fillStyle=x===38?"#07696c":"#315467";
      ctx.fillText(word.word,x,y,1032);
      x+=measured;
    }
    const link=document.createElement("a");
    link.download=`walmart-${job.item_id}-voc-${cloud}.png`;
    link.href=canvas.toDataURL("image/png");link.click();
  }

  async function downloadReport(link){
    const item=job.item_id;
    const format=link.dataset.export;
    const response=await fetch(link.href,{credentials:"same-origin",cache:"no-store"});
    globalThis.accountPrivacy?.guardResponse(response);
    if(!response.ok)throw Error("报告下载失败，请核对当前账号和任务。");
    const blob=await response.blob();
    if(globalThis.serverSignedOut)return;
    const url=URL.createObjectURL(blob);
    const file=document.createElement("a");
    file.href=url;
    file.download=`walmart-${item}-voc.${format}`;
    file.click();
    setTimeout(()=>URL.revokeObjectURL(url),30000);
  }

  async function openModelSettings(){
    const settings=await extensionAPI(MODEL_PATH);
    if(!mounted())return;
    renderModelSettings(settings);
  }

  function renderModelSettings(settings){
    const active=settings.active;
    const hasKey=active.source==="personal";
    const list=settings.providers.map(p=>`<option value="${esc(p.id)}" ${p.available?"":"disabled"}>${esc(p.label)}${p.available?"":"（待配置网关）"}</option>`).join("");
    modal("配置 AI 模型","商品评论 VOC",`
      <form id="voc-model-form" autocomplete="off">
        <label class="field"><span>模型厂商</span><select class="input" name="provider" required>${list}</select></label>
        <label class="field" id="voc-model-choice-field"><span>模型</span><select class="input" name="model_choice"></select></label>
        <label class="field" id="voc-custom-model-field" hidden><span>模型 ID</span><input class="input" name="model" maxlength="160" required spellcheck="false" placeholder="填写服务商控制台中的模型 ID"></label>
        <label class="field"><span id="voc-model-key-label">API Key</span><input class="input" type="password" name="api_key" maxlength="512" autocomplete="new-password" spellcheck="false" aria-labelledby="voc-model-key-label" aria-describedby="voc-model-key-help"><small id="voc-model-key-help"></small></label>
        <details class="voc-model-endpoint"><summary>查看接口地址</summary><code id="voc-model-endpoint"></code></details>
        <div class="form-actions voc-model-actions">
          <button class="btn primary" type="submit" value="test">保存并测试</button>
          <button class="btn" type="submit" value="save">仅保存</button>
          <button class="btn" id="voc-model-test" type="button" ${hasKey&&active.configured?"":"disabled"}>测试已保存模型</button>
          ${hasKey?'<button class="btn" id="voc-model-remove" type="button">移除个人配置</button>':""}
        </div>
        <p class="voc-note" id="voc-model-status" role="status"></p>
      </form>
      <section class="voc-model-links" aria-labelledby="voc-model-links-title">
        <h3 id="voc-model-links-title">API Key 快捷入口</h3>
        <div class="voc-actions">${settings.links.map(([label,href])=>`<a class="btn small" href="${esc(href)}" target="_blank" rel="noopener noreferrer">${esc(label)} ↗</a>`).join("")}</div>
        <p class="voc-note">WorkBuddy 需要可用的 Chat Completions 网关。腾讯云 Token Plan 使用 TokenHub 签发的独立密钥。</p>
      </section>`);
    const dialog=document.getElementById("modal"),form=document.getElementById("voc-model-form");
    const {provider,model_choice:picker,model,api_key:key}=form.elements;
    const status=document.getElementById("voc-model-status");
    const checkModel=revision=>extensionAPI(MODEL_PATH+"/test",{config_revision:revision});
    if(hasKey)provider.value=active.provider;
    function showCustomModel(){
      const custom=!picker.value;
      document.getElementById("voc-custom-model-field").hidden=!custom;
      model.disabled=!custom;
    }
    function describe(){
      const choice=settings.providers.find(p=>p.id===provider.value);
      const keep=hasKey&&active.provider===choice.id;
      const saved=keep?active.model:"";
      const pastedAddress=saved.includes("://")||saved.startsWith("//");
      const models=choice.models||(choice.example?[{id:choice.example,label:choice.example}]:[]);
      picker.innerHTML=models.map(({id,label},index)=>`<option value="${esc(id)}">${esc(label)}${index===0?"（推荐）":""}</option>`).join("")+`<option value="">手动填写模型 ID</option>`;
      document.getElementById("voc-model-choice-field").hidden=!models.length;
      picker.value=saved&&!pastedAddress?saved:(models[0]?.id||"");
      if(picker.selectedIndex<0)picker.value="";
      model.value=pastedAddress?"":saved;
      showCustomModel();
      key.value="";
      key.required=!keep;
      document.getElementById("voc-model-endpoint").textContent=choice.endpoint||"当前网关尚未配置。";
      document.getElementById("voc-model-key-help").textContent=keep?"已有密钥，留空可保留。":"仅保存在当前账号，保存后不显示。";
      status.textContent=pastedAddress?"原配置填入了接口网址。保存后将使用你选择的模型。":"";
    }
    picker.onchange=showCustomModel;
    provider.onchange=describe;describe();
    dialog.addEventListener("close",()=>{key.value="";},{once:true});
    form.onsubmit=event=>{
      event.preventDefault();
      run(async()=>{
        const result=await extensionAPI(MODEL_PATH,{provider:provider.value,model:picker.value||model.value.trim(),api_key:key.value.trim()});
        key.value="";
        let message="模型已保存。";
        if(event.submitter?.value!=="save"){
          status.textContent="模型已保存，正在用测试文本检查连接…";
          try{message+=(await checkModel(result.active.revision)).message;}
          catch(error){message+=`连接测试失败。${error.message}`;}
        }
        update(result,message);
      });
    };
    document.getElementById("voc-model-test").onclick=()=>run(async()=>{
      status.textContent="正在用测试文本检查连接…";
      const result=await checkModel(active.revision);
      status.textContent=result.message;
    });
    const remove=document.getElementById("voc-model-remove");
    if(remove)remove.onclick=()=>run(async()=>update(await extensionAPI(MODEL_PATH,{action:"remove"}),"已移除个人模型配置。"));
    function update(result,message){
      ai=result.active;
      if(mounted())drawOverview();
      if(dialog.open&&form.isConnected){
        renderModelSettings(result);
        document.getElementById("voc-model-status").textContent=message;
      }
    }
    async function run(work){
      const controls=[...form.querySelectorAll("button:enabled, input:enabled, select:enabled")];
      controls.forEach(control=>control.disabled=true);
      try{await work();}
      catch(error){status.textContent=error.message;}
      finally{controls.forEach(control=>control.disabled=false);}
    }
  }

  function aiConsent(){
    const id=selected, variant=variantScope, revision=ai.revision;
    modal("确认发送评论用于 AI 分析","VOC",`<p>将按「${esc(VARIANTS[variant])}」范围，把待分析评论的编号、标题、正文和评分发送给 ${esc(ai.label)} 的模型 ${esc(ai.model)}。已完成的评论会跳过。</p>
      <form id="voc-ai-form"><label class="field"><span>本轮最多分析条数</span><input id="voc-ai-limit" class="input" type="number" min="1" max="80" value="8" required></label><div class="form-actions"><button class="btn primary" type="submit">确认发送并分析</button></div></form>`);
    document.getElementById("voc-ai-form").onsubmit=event=>{event.preventDefault();action(async()=>{
      const form=event.target;
      form.querySelector("button").disabled=true;
      try{
        await extensionAPI(path("/ai",id),{confirm:true,variant,config_revision:revision,limit:Number(document.getElementById("voc-ai-limit").value)});
        document.getElementById("modal").close();
        if(selected===id)await openJob(id);
      }finally{form.querySelector("button").disabled=false;}
    });};
  }

  function drawProduct(){
    const p=job?.product||{};
    if(!Object.keys(p).length){$("voc-product").innerHTML=empty("当前任务没有可展示的商品资料。");return;}
    const items=[["Item ID",job.item_id],["品牌",p.brand],["销售方",p.seller],["价格",p.price],
      ["库存状态",({IN_STOCK:"有库存",OUT_OF_STOCK:"缺货"})[p.stock]||p.stock],["网站评分",p.site_average],["商品页评分数",p.site_rating_count]];
    $("voc-product").innerHTML=`<section class="voc-block">
      <div class="voc-product-head">${p.image?`<img src="${esc(p.image)}" alt="" referrerpolicy="no-referrer">`:""}<div><h3>${esc(p.name||job.item_id)}</h3>
      <a href="https://${esc(job.host)}/ip/${esc(job.item_id)}" target="_blank" rel="noopener noreferrer">打开 Walmart 商品页 ↗</a></div></div>
      <dl class="voc-product-specs">${items.filter(([,value])=>value!=null&&value!=="").map(([key,value])=>`<div><dt>${key}</dt><dd>${esc(value)}</dd></div>`).join("")}</dl>
      ${p.description?`<h3>商品描述</h3><p>${esc(p.description)}</p>`:""}
      ${p.selling_points?.length?`<h3>卖点</h3><ul>${p.selling_points.map(value=>`<li>${esc(value)}</li>`).join("")}</ul>`:""}
      ${[["商品亮点",p.highlights],["商品规格",p.specifications]].map(([title,values])=>values?.length?
        `<h3>${title}</h3><dl class="voc-product-specs">${values.map(value=>`<div><dt>${esc(value.name)}</dt><dd>${esc(value.value)}</dd></div>`).join("")}</dl>`:"").join("")}
    </section>`;
  }

  async function showReviews(){
    const request=++filterGeneration;
    const id=selected;
    if(!id){
      $("voc-review-table").innerHTML=empty("暂无评论。");
      $("voc-prev").disabled=$("voc-next").disabled=true;
      return;
    }
    const query=new URLSearchParams({page:reviewPage,variant:variantScope,...appliedFilters});
    reviewRows=[];
    $("voc-review-table").innerHTML=empty("正在读取评论…");
    $("voc-review-count").textContent=$("voc-page").textContent="";
    $("voc-prev").disabled=$("voc-next").disabled=true;
    const data=await extensionAPI(path("/reviews?"+query));
    if(!mounted()||selected!==id||request!==filterGeneration)return;
    reviewRows=data.rows;
    reviewPage=data.page;
    const cap=Math.max(1,Math.ceil(data.total/20));
    $("voc-prev").disabled=reviewPage<=1;
    $("voc-next").disabled=reviewPage>=cap;
    $("voc-page").textContent=`第 ${reviewPage} / ${cap} 页`;
    const activeLabel=[tag,sentiment[tone],appliedFilters.method&&METHODS[appliedFilters.method]].filter(Boolean).join(" · ");
    $("voc-review-count").textContent=`${n(data.total)} 条匹配评论${activeLabel?" · "+activeLabel:""}`;
    $("voc-review-table").innerHTML=data.rows.length?`<div class="table-scroll"><table class="data-table voc-review-table"><thead><tr><th>评分</th><th>评论</th><th>日期</th><th>评论所属变体</th><th>来源</th><th></th></tr></thead><tbody>${data.rows.map((r,i)=>`<tr>
      <td>${r.rating?`★ ${r.rating}`:"—"}</td><td><strong>${esc(r.title||"无标题")}</strong><p>${esc(r.text.slice(0,180))}</p></td>
      <td>${esc(r.date||"未知")}</td><td>${esc(reviewOrigin(r))}</td><td>${r.source_page?`第 ${esc(r.source_page)} 页`:"导入"}<br><span class="badge ${r.analysis.method==="ai"?"":"voc-rule"}">${r.analysis.method==="ai"?"AI 标签":"本地规则"}</span></td><td><button class="btn small" type="button" data-voc-review="${i}">查看原文</button></td>
    </tr>`).join("")}</tbody></table></div>`:empty("当前筛选没有匹配评论。");
  }

  function reviewOrigin(review,itemId=job.item_id){
    if(review.item_id)return `Item ${review.item_id}${review.item_id===itemId?" · 当前变体":" · 其他变体"}`;
    return review.item_id_source==="legacy"?"归属未知（历史记录）":"归属未知";
  }

  function showReview(r,itemId=job.item_id){
    if(!r)return;
    modal(r.title||"评论原文",`${r.date||"日期未知"} · ${r.rating?r.rating+" 星":"无有效评分"} · ${reviewOrigin(r,itemId)}`,`
      <p class="voc-note">${esc(r.author||"匿名")} · ${r.verified===true?"已验证购买":r.verified===false?"未显示验证徽章":"购买状态未知"} · ${r.source_page?"第 "+r.source_page+" 页":"导入样本"}</p>
      <p class="voc-original">${esc(r.text||"此记录仅含评分。")}</p>
      ${r.variant?.length?`<p class="voc-note">变体 ${esc(Array.isArray(r.variant)?r.variant.join(" · "):r.variant)}</p>`:""}
      <h3>标签与证据 · ${r.analysis.method==="ai"?"AI":"本地规则"}</h3>
      ${r.analysis.tags.map(t=>`<div class="voc-evidence"><span class="badge">${esc(t.dimension)} · ${esc(t.label)} · ${esc(sentiment[t.sentiment])}</span><blockquote>${esc(t.evidence)}</blockquote></div>`).join("")||empty("暂无可验证的标签。")}`);
  }

  async function setTab(next){
    tab=next;
    for(const name of Object.keys(TABS)){
      $("voc-"+name).hidden=name!==tab;
      panel.querySelector(`[data-voc-tab="${name}"]`).setAttribute("aria-pressed",String(name===tab));
    }
    updateExports();
    if(tab==="reviews")await showReviews();
    if(tab==="overview"&&$("voc-topic-quotes")&&!$("voc-topic-quotes").hasChildNodes())showEvidence();
  }

  async function openJob(id,scope=selected===id?variantScope:"all"){
    const request=++generation;
    const changed=selected!==id;
    const query=new URLSearchParams({variant:scope});
    const wasCollecting=ACTIVE.has(job?.status);
    $("voc-history").disabled=$("voc-scope").disabled=true;
    if(changed)$("voc-results").hidden=true;
    let data;
    try{
      data=await extensionAPI(path("?"+query,id));
    }finally{
      if(mounted()&&request===generation){
        $("voc-history").disabled=$("voc-scope").disabled=false;
        if(!data)drawTask();
      }
    }
    if(!mounted()||request!==generation)return;
    if(changed||scope!==variantScope){
      topicLabel=evidenceMethod="";
      reviewPage=1;
    }
    if(changed){
      resetFilters();
      $("voc-item").value=data.item_id;
      $("voc-host").value=data.host;
    }
    selected=id;variantScope=scope;job=data;
    if(selected)globalThis.lookupDesk?.track("voc",selected);
    jobs=jobs.map(row=>row.id===id?data:row);
    if(changed||wasCollecting)setupOpen(!job.count||ACTIVE.has(job.status)||AGAIN.has(job.status));
    drawTask();drawOverview();drawProduct();
    if(tab==="reviews")await showReviews();
  }

  async function loadList(preferred=selected,target=null){
    const origin=panel;
    const data=await extensionAPI(PATH+(target?"?"+new URLSearchParams({item_id:target.id,host:target.host}):""));
    if(!mounted()||panel!==origin)return;
    if(preferred&&!target&&!data.jobs.some(row=>row.id===preferred)){
      try{
        data.jobs.push(await extensionAPI(path("",preferred)));
      }catch(e){
        if(e.status!==404)throw e;
        if(mounted()&&panel===origin)toast("这份评论报告已删除，请选择其他报告。",true);
      }
      if(!mounted()||panel!==origin)return;
    }
    jobs=data.jobs;ai=data.ai;
    let next;
    if(target){
      const matches=jobs.filter(row=>row.host===target.host&&String(row.item_id)===String(target.id));
      next=matches.find(row=>row.count>0)||matches[0];
    }else next=jobs.find(row=>row.id===preferred)||jobs[0];
    if(next)await openJob(next.id);
    else{
      if(target)emptyStatus=`当前商品暂无报告。可直接采集或导入 ${siteName(target.host)} Item ${target.id} 的评论。`;
      selected="";job=null;drawTask();drawOverview();drawProduct();
    }
  }

  async function poll(){
    if(!mounted()||document.hidden||polling||busy||$("voc-history").disabled)return;
    const watching=ACTIVE.has(job?.status)||job?.ai_status==="running"?job:jobs.find(row=>ACTIVE.has(row.status));
    if(!watching)return;
    polling=true;
    const id=watching.id, origin=panel,initial=generation;
    try{
      const update=await extensionAPI(path("/status",id));
      if(!mounted()||panel!==origin||initial!==generation)return;
      jobs=jobs.map(row=>row.id===id?update:row);
      if(id!==selected){drawTask();return;}
      const previous=job;
      if(ACTIVE.has(previous.status)&&!ACTIVE.has(update.status)&&update.count&&!AGAIN.has(update.status))setupOpen(false);
      job={...job,...update};
      drawTask();
      if((ACTIVE.has(previous.status)&&!ACTIVE.has(update.status))||
        previous.ai_status!==update.ai_status||previous.ai_done!==update.ai_done||
        (update.count!==previous.count&&tab==="reviews")){
        await openJob(id);
      }
    }catch{/* Keep the last saved status during a temporary disconnect. */}
    finally{polling=false;}
  }

  function values(){
    return {item_id:$("voc-item").value.trim(),host:$("voc-host").value,sort:$("voc-sort").value,
      page_limit:Number($("voc-limit").value),delay_seconds:Number($("voc-delay").value)};
  }

  async function importFiles(list){
    if(!list.length)return;
    if(list.length>100||list.reduce((sum,file)=>sum+file.size,0)>12000000)throw Error("请选择最多 100 个文件，总大小不超过 12 MB。");
    const base=values();
    const files=await Promise.all(list.map(async file=>{
      const bytes=await file.arrayBuffer();
      let content;
      try{content=new TextDecoder("utf-8",{fatal:true}).decode(bytes);}
      catch{content=new TextDecoder("gb18030").decode(bytes);}
      return {name:file.name,content};
    }));
    const imported=await extensionAPI("/api/voc/import",{...base,files});
    await loadList(imported.id);
  }

  function respond(work){
    if(busy)return;
    action(async()=>{
      busy=true;drawTask();
      try{await work();}
      finally{busy=false;if(mounted())drawTask();}
    });
  }

  async function control(type,next){
    const id=selected;
    if(type==="resume")await browserCollector.requireForQuery("voc");
    await extensionAPI(path("",id),{action:type,...(next==null?{}:{next_page:next})});
    browserCollector.wake();
    await loadList(id);
  }

  function resetFilters(){
    $("voc-filters").reset();tag="";tone="";appliedFilters={};reviewPage=1;
  }

  function applyFilters(){
    appliedFilters={q:$("voc-search").value.trim(),star:$("voc-star").value,verified:$("voc-verified").value,method:$("voc-method").value,
      from:$("voc-from").value,to:$("voc-to").value,tag,sentiment:tone};
    reviewPage=1;
    updateExports();
  }

  function filterReviews(filters){
    resetFilters();
    tag=filters.tag||"";
    tone=filters.sentiment||"";
    $("voc-star").value=filters.star||"";
    $("voc-search").value=filters.q||"";
    $("voc-method").value=filters.method||"";
    applyFilters();
    action(()=>setTab("reviews"));
    $("voc-results").scrollIntoView({block:"start"});
  }

  function position(){
    modal("指定下一页","VOC",`<form id="voc-page-form"><label class="field"><span>从评论页开始</span><input class="input" id="voc-page-number" type="number" min="1" max="10000" value="${job.next_page}" required></label><div class="form-actions"><button class="btn primary" type="submit">保存并继续</button></div></form>`);
    document.getElementById("voc-page-form").onsubmit=event=>{event.preventDefault();respond(async()=>{
      const value=Number(document.getElementById("voc-page-number").value);
      document.getElementById("modal").close();
      await control("resume",value);
    });};
  }

  async function mount(root,siteHost){
    clearInterval(timer);
    panel=document.createElement("div");panel.className="voc-workspace";panel.innerHTML=markup();
    root.replaceChildren(panel);
    const preferred=selected,origin=panel,target=seed;
    seed=null;selected="";emptyStatus="";
    job=null;tab="overview";jobs=[];generation++;filterGeneration++;variantScope="all";resetFilters();
    const site=$("voc-host"), host=target?.host||siteHost;
    if([...site.options].some(option=>option.value===host))site.value=host;
    if(target)$("voc-item").value=target.id;
    $("voc-toggle-setup").onclick=()=>setupOpen($("voc-setup").hidden);
    setupOpen(true);
    $("voc-form").onsubmit=event=>{event.preventDefault();respond(async()=>{
      await browserCollector.requireForQuery("voc");
      const created=await extensionAPI(PATH,values());
      browserCollector.wake();await loadList(created.id);
    });};
    $("voc-import").onclick=()=>{
      // Always show the selected Item ID before associating a local file with it.
      if($("voc-setup").hidden){
        setupOpen(true);
        $("voc-item").select();
        $("voc-item").focus();
        toast("请核对商品编号和站点，再选择导入评论文件。");
      }else $("voc-files").click();
    };
    $("voc-model-open").onclick=()=>action(openModelSettings);
    for(const link of $("voc-exports").querySelectorAll("a"))link.onclick=event=>{
      event.preventDefault();
      if(job?.count)action(()=>downloadReport(link));
    };
    $("voc-files").onchange=event=>{
      const files=[...event.target.files];event.target.value="";
      respond(()=>importFiles(files));
    };
    $("voc-history").onchange=event=>action(()=>openJob(event.target.value));
    $("voc-to-compare").onclick=()=>{
      const id=$("voc-history").value;
      vocCompareDesk.seed({ids:id?[id]:[]});
      setView("voc-compare");
    };
    $("voc-scope").onchange=event=>action(()=>openJob(selected,event.target.value));
    for(const type of ["pause","resume","stop"])$("voc-"+type).onclick=()=>respond(()=>control(type));
    $("voc-position").onclick=position;
    $("voc-filters").onsubmit=event=>{event.preventDefault();applyFilters();action(showReviews);};
    $("voc-reset").onclick=()=>{resetFilters();updateExports();action(showReviews);};
    $("voc-prev").onclick=()=>{reviewPage--;action(showReviews);};
    $("voc-next").onclick=()=>{reviewPage++;action(showReviews);};
    panel.addEventListener("click",event=>{
      const data=event.target.closest("[data-voc-tab],[data-voc-tag],[data-voc-group],[data-voc-star],[data-voc-word],[data-voc-review],[data-voc-topic],[data-voc-excerpt],[data-voc-method]")?.dataset;
      if(!data)return;
      if(data.vocTab){action(()=>setTab(data.vocTab));return;}
      if(data.vocReview!==undefined){showReview(reviewRows[Number(data.vocReview)]);return;}
      if(data.vocTopic!==undefined){selectTopic(Number(data.vocTopic));return;}
      if(data.vocExcerpt!==undefined){showReview(evidenceRows[Number(data.vocExcerpt)]);return;}
      filterReviews({tag:data.vocTag,sentiment:data.vocTone,star:data.vocStar||data.vocGroup,q:data.vocWord,method:data.vocMethod});
    });
    drawTask();drawOverview();drawProduct();
    await loadList(preferred,target);
    if(mounted()&&panel===origin)timer=setInterval(()=>{if(mounted())poll();else clearInterval(timer);},3500);
  }

  window.addEventListener("voc-change",poll);
  globalThis.vocView={mount,choose(id){selected=id;seed=null;},prefill(id,host){seed={id:String(id),host:host==="walmart.com"?"www.walmart.com":host};}};
})();
