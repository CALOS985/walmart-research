"use strict";
const $=s=>document.querySelector(s),esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
let rows=[],mode="users",filter="all",query="",loadSequence=0;
const date=v=>v?new Date(v).toLocaleString("zh-CN",{timeZone:"Asia/Shanghai",hour12:false}):"—";
const actions={registered_pending:"访客注册待审批",user_enabled:"开通使用权",user_disabled:"停用使用权",user_created:"管理员创建用户",password_reset:"管理员重置密码",password_reset_email:"邮箱验证重置密码",password_changed:"用户修改密码",login:"用户登录",admin_created_by_operator:"服务器创建管理员",password_reset_by_operator:"服务器重置密码"};
Object.assign(actions,{user_data_cleared:"清除用户数据",user_deleted:"删除用户"});
function toast(message,error=false){const e=$("#admin-toast");e.textContent=message;e.className=error?"error":"";e.hidden=false;clearTimeout(toast.timer);toast.timer=setTimeout(()=>e.hidden=true,6000);}
async function action(fn){try{await fn();}catch(e){toast(e.message,true);}}
function modal(title,hint,body){$("#admin-modal-title").textContent=title;$("#admin-modal-hint").textContent=hint;$("#admin-modal-body").innerHTML=body;$("#admin-modal").showModal();}
function renderUsers(){
  const visible=rows.filter(u=>(filter==="all"||(filter==="enabled"?u.enabled:!u.enabled))&&u.username.includes(query.toLowerCase()));
  $("#admin-content").innerHTML=`<section class="panel"><div class="panel-head"><div><h2>用户列表</h2><p>注册账号等待开通；停用后所有会话失效，未完成任务取消。</p></div><div class="table-tools"><select class="input" id="user-filter"><option value="all">全部用户</option><option value="pending">待开通 / 已停用</option><option value="enabled">已启用</option></select><input class="search" id="user-search" placeholder="搜索账号" aria-label="搜索账号" value="${esc(query)}"></div></div><div class="table-scroll"><table class="data-table"><thead><tr><th scope="col">账号</th><th scope="col">邮箱</th><th scope="col">角色</th><th>使用权</th><th>关键词 / 任务</th><th>注册时间</th><th>最近登录</th><th>管理操作</th></tr></thead><tbody>${visible.map(u=>`<tr><td><strong>${esc(u.username)}</strong></td><td class="admin-user-email">${u.email?esc(u.email):'<span class="muted">未绑定</span>'}</td><td>${u.role==="admin"?"管理员":"访客"}</td><td><span class="badge ${u.enabled?"":"warn"}">${u.enabled?"已启用":"待开通 / 已停用"}</span></td><td>${u.keyword_count} / ${u.run_count}</td><td>${esc(date(u.created_at))}</td><td>${esc(date(u.last_login))}</td><td>${u.role!=="admin"?`<button class="btn small ${u.enabled?"":"primary"}" data-toggle="${u.id}">${u.enabled?"停用":"开通"}</button> `:""}<button class="row-action" data-reset="${u.id}">重置密码</button>${u.role==="user"?` <button type="button" class="btn small" data-user-data="clear_data" data-user-id="${esc(u.id)}">清除数据</button> <button type="button" class="btn small danger" data-user-data="delete_user" data-user-id="${esc(u.id)}">删除用户</button>`:""}</td></tr>`).join("")||'<tr><td colspan="8" class="muted">暂无符合条件的用户</td></tr>'}</tbody></table></div></section>`;
  $("#user-filter").value=filter;$("#user-filter").onchange=e=>{filter=e.target.value;renderUsers();};
  $("#user-search").oninput=e=>{query=e.target.value;const pos=e.target.selectionStart;renderUsers();$("#user-search").focus();$("#user-search").setSelectionRange(pos,pos);};
  document.querySelectorAll("[data-toggle]").forEach(button=>button.onclick=()=>{const u=rows.find(u=>u.id===button.dataset.toggle);modal(u.enabled?"停用用户":"开通使用权",u.username,`<p class="help-copy">${u.enabled?"停用后将立即撤销此账号的所有登录，取消排队及正在执行的采集任务。已有数据保留。":"开通后，该访客即可登录、搜索关键词并管理自己的数据。"}</p><div class="form-actions"><button class="btn ${u.enabled?"danger":"primary"}" id="confirm-access">${u.enabled?"确认停用":"确认开通"}</button></div>`);$("#confirm-access").onclick=()=>action(async()=>{await extensionAPI("/api/admin/users/"+u.id,{enabled:!u.enabled});$("#admin-modal").close();toast(u.enabled?"用户已停用":"使用权已开通");await load();});});
  document.querySelectorAll("[data-reset]").forEach(b=>b.onclick=()=>passwordModal(rows.find(u=>u.id===b.dataset.reset)));
  document.querySelectorAll("[data-user-data]").forEach(button=>button.onclick=()=>{
    const user=rows.find(row=>row.id===button.dataset.userId);
    if(user)userDataModal(user,button.dataset.userData);
  });
}
function userDataModal(user,operation){
  const removing=operation==="delete_user";
  const label=removing?"删除用户":"清除数据";
  const accountEffect=removing?"同时删除登录账号及绑定邮箱。":"用户重新登录后可从空白看板开始。";
  modal(removing?"删除用户":"清除用户数据",user.username,`<form id="admin-data-form">
    <p class="help-copy">此操作会永久删除该用户的关键词、采集记录、排名与库存、TOP100、商品评论和个人配置，并撤销现有登录会话。${accountEffect}</p>
    <label class="field"><span>输入用户名确认</span><input id="admin-data-username" class="input" autocomplete="off" maxlength="80" spellcheck="false" required></label>
    <p id="admin-data-error" class="notice warn" role="alert" hidden></p>
    <div class="form-actions"><button class="btn" id="admin-data-cancel" type="button">取消</button><button class="btn danger" id="admin-data-confirm" type="submit" disabled>确认${label}</button></div>
  </form>`);
  const form=$("#admin-data-form"),input=$("#admin-data-username"),confirm=$("#admin-data-confirm");
  input.oninput=()=>{confirm.disabled=input.value.trim()!==user.username;};
  $("#admin-data-cancel").onclick=()=>$("#admin-modal").close();
  form.onsubmit=async event=>{
    event.preventDefault();
    const username=input.value.trim();
    if(confirm.disabled||username!==user.username)return;
    confirm.disabled=input.disabled=true;
    const feedback=$("#admin-data-error");
    feedback.hidden=true;
    try{
      await extensionAPI("/api/admin/users/"+user.id,{action:operation,confirm_username:username});
    }catch(error){
      if(form.isConnected){feedback.textContent=error.message;feedback.hidden=false;}
      else toast(error.message,true);
      confirm.disabled=input.disabled=false;
      return;
    }
    if($("#admin-data-form")===form)$("#admin-modal").close();
    toast(removing?"用户及看板数据已删除":"用户看板数据已清除");
    await action(load);
  };
}
function passwordModal(u){modal("重置用户密码",u.username,`<form id="reset-form"><label class="field"><span>新密码 · 12–128 字符</span><input class="input" type="password" id="reset-password" minlength="12" maxlength="128" autocomplete="new-password" required></label><p class="help-copy">保存后该用户所有登录会话失效，需用新密码重新登录。</p><div class="form-actions"><button class="btn primary" type="submit">重置密码</button></div></form>`);$("#reset-form").onsubmit=e=>{e.preventDefault();action(async()=>{await extensionAPI("/api/admin/users/"+u.id,{password:$("#reset-password").value});$("#admin-modal").close();if(u.id===serverUser.id){location.assign("/login");return;}toast("密码已重置");await load();});};}
async function load(){
  const sequence=++loadSequence;
  const data=await extensionAPI("/api/admin/users");
  if(sequence!==loadSequence)return;
  rows=data.users;
  const enabled=rows.filter(u=>u.enabled).length,online=Date.now()/1000-(data.worker_heartbeat||0)<180;
  $("#admin-kpis").innerHTML=[["全部用户",rows.length,"包含管理员和访客"],["已启用",enabled,"可以登录并查询"],["待开通 / 已停用",rows.length-enabled,"等待管理员管理授权"],["采集进程",online?"在线":"离线","服务器后台任务进程"]].map(([t,v,n])=>`<div class="kpi"><div class="kpi-label">${t}</div><div class="kpi-value">${v}</div><div class="kpi-note">${n}</div></div>`).join("");
  if(mode==="users"){renderUsers();return;}
  const logs=await extensionAPI("/api/admin/audit");
  if(sequence!==loadSequence)return;
  $("#admin-content").innerHTML=`<section class="panel"><div class="panel-head"><div><h2>管理操作记录</h2><p>最近 200 条账号与登录记录 · 不记录密码</p></div></div><div class="table-scroll"><table class="data-table"><thead><tr><th>时间</th><th>操作人</th><th>对象账号</th><th>操作</th></tr></thead><tbody>${logs.map(l=>`<tr><td>${esc(date(l.created_at))}</td><td>${esc(l.actor)}</td><td>${esc(l.target)}</td><td>${esc(actions[l.action]||l.action)}</td></tr>`).join("")}</tbody></table></div></section>`;
}
$("#create-user").onclick=()=>{modal("创建访客账号","管理员创建后即可交付给使用者",`<form id="create-form"><label class="field"><span>账号</span><input class="input" id="create-name" minlength="3" maxlength="80" autocomplete="off" required></label><label class="field"><span>初始密码 · 至少 12 字符</span><input class="input" id="create-password" type="password" minlength="12" maxlength="128" autocomplete="new-password" required></label><label class="inline-check"><input class="checkbox" id="create-enabled" type="checkbox" checked>立即开通使用权</label><div class="form-actions"><button class="btn primary" type="submit">创建账号</button></div></form>`);$("#create-form").onsubmit=e=>{e.preventDefault();action(async()=>{await extensionAPI("/api/admin/users",{username:$("#create-name").value,password:$("#create-password").value,enabled:$("#create-enabled").checked});$("#admin-modal").close();toast("用户已创建");await load();});};};
function showAdminPage(){
  const audit=location.pathname==="/admin/logs";
  mode=audit?"audit":"users";
  const label=audit?"管理操作记录":"用户与使用权";
  document.title=label+" - 沃尔玛调研";
  $("#admin-breadcrumb").textContent=label;
  dashboardRoutes.highlight($("#users-tab"),!audit);
  dashboardRoutes.highlight($("#audit-tab"),audit);
  if($("#admin-modal").open)$("#admin-modal").close();
  $("#admin-content").replaceChildren();
  window.scrollTo({top:0,behavior:"instant"});
  action(load);
}
for(const id of ["#users-tab","#audit-tab"]){
  dashboardRoutes.link($(id),path=>{
    dashboardRoutes.visit(path);
    showAdminPage();
  });
}
window.addEventListener("popstate",showAdminPage);
$("#refresh-admin").onclick=()=>action(load);$("#admin-modal-close").onclick=()=>$("#admin-modal").close();
$("#admin-logout").onclick=()=>action(async()=>{await extensionAPI("/api/auth/logout",{});sessionStorage.clear();location.assign("/login");});
serverReady.then(u=>{if(u.role!=="admin"){location.replace("/overview");return;}$("#admin-name").textContent=u.username;showAdminPage();});
setInterval(()=>{if(!document.hidden&&!$("#admin-modal").open)action(load);},15000);
