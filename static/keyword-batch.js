"use strict";
// One progress strip survives page switches. The server owns the queue and its capacity.
globalThis.keywordBatches=(()=>{
  let working=false,filter="all",page=1,signature="";
  const size=25;
  const pending=b=>b&&["running","paused"].includes(b.status);
  function strip(){
    const b=state.batch, box=$("#keyword-progress");
    if(!box)return;
    box.hidden=!b||!(["keywords","jobs","overview","product"].includes(view))||(!pending(b)&&view!=="jobs");
    if(box.hidden){signature="";return;}
    const key=JSON.stringify([view,b,working]);
    if(signature===key)return;
    signature=key;
    const button=(code,label)=>`<button type="button" class="btn small ${code==="cancel"?"danger":""}" data-batch-op="${code}" ${working?"disabled":""}>${label}</button>`;
    const done=b.completed+b.failed+b.cancelled+b.skipped;
    const title={running:"批量采集",paused:"已暂停续排",completed:"批次已结束",cancelled:"批次已取消"}[b.status];
    const hint=b.status==="paused"?"已入队的任务会继续，剩余关键词等待恢复。":
      b.quota_blocked?"今日额度已用完，北京时间零点后，有可用的采集助手时继续。":
      pending(b)?"空出名额后自动续排，请保持看板打开并连接采集助手。":"已保存的快照可在关键词总览查看。";
    box.innerHTML=`<div class="kb-main"><div class="kb-line"><strong>${title} · ${num(b.total)} 个词</strong>
      <span>已完成 ${num(b.completed)}</span><span>采集中 ${num(b.running)}</span><span>排队 ${num(b.queued)}</span>
      <span>待加入 ${num(b.pending)}</span>${b.waiting?`<b>待处理 ${num(b.waiting)}</b>`:""}
      ${b.failed?`<b>失败或不完整 ${num(b.failed)}</b>`:""}${b.skipped?`<span>跳过 ${num(b.skipped)}</span>`:""}${b.cancelled?`<span>取消 ${num(b.cancelled)}</span>`:""}</div>
      <progress aria-label="批次已结束词数" max="${b.total}" value="${done}"></progress>
      <small>${hint} · 今日已用 ${num(b.quota_used)} / ${num(b.quota_limit)} 次 · ${date(b.created_at)} 创建</small></div>
      <div class="kb-line">${view==="jobs"?"":button("list","采集记录")}
      ${pending(b)?(b.status==="paused"?button("resume","恢复续排"):b.pending?button("pause","暂停续排"):"")+button("cancel","取消批次"):
        b.status==="completed"&&b.failed?button("retry","重试失败项"):""}</div>`;
    box.onclick=e=>{
      const op=e.target.closest("[data-batch-op]")?.dataset.batchOp;
      if(!op||working)return;
      if(op==="list"){filter="all";page=1;setView("jobs");return;}
      if(op==="cancel"){
        modal("取消本次批量采集？","仅停止本批次未完成的任务，已保存的数据和其他任务保留。",
          '<div class="form-actions"><button class="btn" id="batch-keep">继续采集</button><button class="btn danger" id="batch-stop">确认取消批次</button></div>');
        $("#batch-keep").onclick=()=>$("#modal").close();
        $("#batch-stop").onclick=()=>command(b.id,op);
        return;
      }
      command(b.id,op);
    };
  }
  function command(id,op){
    if(working)return;
    working=true;strip();
    const button=$("#batch-stop");
    if(button)button.disabled=true;
    action(async()=>{
      try{
        const res=await api("/api/collect/batch",{batch_id:id,action:op});
        if(button?.isConnected)$("#modal").close();
        toast(res.message||"批次已更新");
        await refreshState();
        if(view==="jobs")renderJobs();
      }finally{
        working=false;strip();
        if(button)button.disabled=false;
      }
    });
  }
  function list(){
    const groups={all:"全部记录",active:"进行中",waiting:"待人工处理",problem:"失败或不完整",done:"已完成",cancelled:"已取消"};
    const rows=state.runs.filter(run=>{
      const status=runStatus(run);
      return filter==="all"||filter==="waiting"&&status==="waiting"||filter==="active"&&["queued","running"].includes(status)||
        filter==="problem"&&["failed","interrupted","partial"].includes(status)||filter==="done"&&status.startsWith("completed")||
        filter==="cancelled"&&status==="cancelled";
    });
    const pages=Math.max(1,Math.ceil(rows.length/size));
    page=Math.min(pages,page);
    const filterBox=`<select class="input" aria-label="按任务状态筛选" id="run-filter">${Object.entries(groups).map(([value,label])=>`<option value="${value}" ${filter===value?"selected":""}>${label}</option>`).join("")}</select>`;
    const foot=`<div class="table-foot"><span>${num(rows.length)} 条 · 每页 ${size} 条</span><span><button class="row-action" id="run-prev" ${page===1?"disabled":""}>← 上一页</button> ${page} / ${pages} <button class="row-action" id="run-next" ${page===pages?"disabled":""}>下一页 →</button></span></div>`;
    return {rows:rows.slice((page-1)*size,page*size),filterBox,foot};
  }
  function bind(){
    $("#run-filter").onchange=event=>{filter=event.target.value;page=1;renderJobs();$("#run-filter").focus();};
    $("#run-prev").onclick=()=>{page--;renderJobs();};
    $("#run-next").onclick=()=>{page++;renderJobs();};
  }
  return {strip,list,bind,pending};
})();
