"use strict";
globalThis.briefMail=(()=>{
  let changed=0, checked=0;
  function setUnread(n){
    const bell=$("#brief-bell");
    if(!bell)return;
    changed++;
    checked=Date.now();
    const label="通知中心 · 今日未读 "+num(n)+" 条";
    bell.title=label;
    bell.setAttribute("aria-label",label);
    const count=$("b",bell);
    count.textContent=n>99?"99+":String(n);
    count.hidden=!n;
  }
  async function refresh(){
    if(document.hidden||view==="briefing"||Date.now()-checked<180000)return;
    const version=changed;
    checked=Date.now();
    try{
      const data=await api("/api/briefing/unread");
      if(version===changed)setUnread(data.unread);
    }catch{
      if(version===changed){
        $("#brief-bell").title="打开通知中心核对最新提醒";
        $("#brief-bell b").hidden=true;
        $("#brief-bell").setAttribute("aria-label","打开通知中心");
      }
    }
  }
  function install(){
    if(!$("#brief-bell")){
      const bell=document.createElement("button");
      bell.id="brief-bell";
      bell.type="button";
      bell.className="btn small";
      bell.setAttribute("aria-label","通知中心");
      bell.title="通知中心";
      bell.innerHTML='<svg width="17" height="17" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"><path d="M18 9a6 6 0 0 0-12 0c0 6-2 6-2 8h16c0-2-2-2-2-8ZM10 20a2.5 2.5 0 0 0 4 0M12 3V2"/></svg><b hidden></b>';
      bell.onclick=()=>{
        briefingDesk.seed({days:1,tab:"unread"});
        setView("briefing");
      };
      $(".top-right").prepend(bell);
      document.addEventListener("visibilitychange",refresh);
    }
    refresh();
  }
  function open(){
    modal("邮件订阅","经营简报 · 北京时间",'<div id="brief-sub" aria-live="polite">正在获取订阅设置…</div>');
    const box=$("#brief-sub");
    return action(async()=>{
      const d=await api("/api/brief-mail");
      if(!box.isConnected||!$("#modal").open)return;
      const available=d.email&&d.available;
      const status={sending:"已安排发送",sent:"邮件已交给发信服务",failed:"发送失败，请检查邮箱或联系管理员",empty:"暂无新数据，已跳过",skipped:"账号或订阅已变更，已跳过"};
      box.innerHTML=`<div class="bm-banner"><div><strong>${d.enabled?"已订阅":"暂未订阅"}</strong>
        <span>${esc(d.email||"尚未绑定邮箱")}</span></div>
        ${!available?`<p>${d.email?"站点暂未启用发信服务。":"请先在账号中绑定并验证邮箱。"}仍可在站内查看简报。</p>`:d.enabled?`<p>下次发送　${esc(d.next_at)}</p>`:""}
        ${d.last_at?`<p>${esc(d.last_at)} · ${esc(status[d.status]||"")}</p>`:""}</div>
        <form id="bm-form">
          ${available?`<div class="bm-options">
            <label>发送频率<select class="input" id="bm-cycle"><option value="daily">日报</option><option value="weekly">周报</option></select></label>
            <label id="bm-week">每周<select class="input" id="bm-day">${[..."一二三四五六日"].map((v,i)=>`<option value="${i+1}">周${v}</option>`).join("")}</select></label>
            <label>发送时间<input class="input" type="time" id="bm-time" required value="${esc(d.time)}"></label>
          </div><p id="bm-period"></p>`:""}
          <p>仅发送统计摘要和最多 10 条提醒，不含评论原文。每天最多一封，无新数据时跳过，不调用 AI。可随时在这里退订。</p>
          <div class="bm-actions">
            ${d.enabled?'<button class="btn" type="button" id="bm-off">取消订阅</button>':""}
            <button class="btn" type="button" id="bm-cancel">关闭</button>
            ${available?`<button class="btn primary" type="submit" id="bm-save">${d.enabled?"保存设置":"确认订阅"}</button>`:""}
          </div>
        </form>`;
      $("#bm-cancel").onclick=()=>$("#modal").close();
      const save=enabled=>action(async()=>{
        const buttons=$$("button",box);
        buttons.forEach(b=>b.disabled=true);
        try{
          const result=await api("/api/brief-mail",enabled?{enabled,frequency:$("#bm-cycle").value,
            weekday:Number($("#bm-day").value),time:$("#bm-time").value}:{enabled});
          if(box.isConnected&&$("#modal").open)$("#modal").close();
          toast(enabled?"已保存订阅，下次发送 "+result.next_at+"（北京时间）":"已取消邮件订阅");
        }finally{buttons.forEach(b=>b.disabled=false);}
      });
      if(d.enabled)$("#bm-off").onclick=()=>save(false);
      if(!available)return;
      const cycle=$("#bm-cycle");
      cycle.value=d.frequency;
      $("#bm-day").value=d.weekday;
      cycle.onchange=()=>{
        const week=cycle.value==="weekly";
        $("#bm-week").hidden=!week;
        $("#bm-period").textContent=week?"每周发送截至前一天的 7 天汇总。":"每天发送前一自然日的简报。";
      };
      cycle.onchange();
      $("#bm-form").onsubmit=e=>{e.preventDefault();save(true);};
    });
  }
  return {install,setUnread,open};
})();
