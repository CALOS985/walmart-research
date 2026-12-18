"use strict";
serverReady.then(user=>{
  const accountButton = document.getElementById("account-open");
  const reminderKey = `walmart-email-reminder:${user.id}`;
  let prompted = sessionStorage.getItem(reminderKey) === "1";

  async function openBinding() {
    const {emailFields, verification} = await import("/assets/email-verification.js?v=2.3.38");
    modal("绑定邮箱", "绑定后，可以使用邮箱或原用户名登录。", `<form id="bind-email-form">
      ${emailFields("bind")}
      <p class="notice" id="bind-email-feedback" role="status" hidden></p>
      <div class="form-actions"><button class="btn" id="bind-email-later" type="button">稍后绑定</button>
        <button class="btn primary" id="bind-email-submit" type="submit">验证并绑定</button></div>
    </form>`);
    prompted = true;
    sessionStorage.setItem(reminderKey, "1");
    document.getElementById("bind-email-later").onclick = () => document.getElementById("modal").close();
    const feedback = document.getElementById("bind-email-feedback");
    const notice = (text, error) => {
      feedback.textContent = text;
      feedback.className = error ? "notice warn" : "notice";
      feedback.hidden = false;
    };
    const fields = verification("bind", {enabled: user.email_verification_enabled, notice,
      send: email => extensionAPI("/api/auth/email/code", {email})});
    if (user.username.includes("@")) fields.email.value = user.username;
    document.getElementById("bind-email-form").onsubmit = async event => {
      event.preventDefault();
      const button = document.getElementById("bind-email-submit");
      button.disabled = true;
      try {
        const {email} = await extensionAPI("/api/auth/email/bind", fields.values());
        user.email = email;
        if (document.getElementById("bind-email-form")) document.getElementById("modal").close();
        toast("邮箱已绑定，可使用邮箱或用户名登录。");
      } catch (error) {
        notice(error.message, true);
      } finally {
        button.disabled = false;
      }
    };
  }

  if (!user.email && user.email_verification_enabled && !prompted) {
    const remind = () => {
      if (prompted || user.email || globalThis.serverSignedOut || document.querySelector("dialog[open]")) return;
      prompted = true;
      action(openBinding);
    };
    document.addEventListener("close", remind, true);
    setTimeout(remind, 750);
  }
  accountButton.textContent=user.username;
  document.getElementById("admin-link").hidden=user.role!=="admin";
  document.getElementById("logout").onclick=()=>action(async()=>{await extensionAPI("/api/auth/logout",{});sessionStorage.clear();location.assign("/login");});
  accountButton.onclick=()=>{
    modal("账号设置",user.username,`<div class="email-code-row"><p id="account-email-status"></p><button type="button" class="btn" id="account-bind-email" hidden>绑定邮箱</button></div><form id="password-form"><label class="field"><span>原密码</span><input class="input" id="old-password" type="password" autocomplete="current-password" required></label><label class="field"><span>新密码 · 12–128 字符</span><input class="input" id="new-password" type="password" minlength="12" maxlength="128" autocomplete="new-password" required></label><label class="field"><span>确认新密码</span><input class="input" id="repeat-password" type="password" minlength="12" maxlength="128" autocomplete="new-password" required></label><div class="form-actions"><button class="btn primary" type="submit">更新密码并重新登录</button></div></form>`);
    document.getElementById("account-email-status").textContent = user.email ? `已绑定邮箱 ${user.email}` :
      user.email_verification_enabled ? "尚未绑定邮箱" : "邮件服务启用后可绑定邮箱。";
    const bind = document.getElementById("account-bind-email");
    bind.hidden = Boolean(user.email) || !user.email_verification_enabled;
    bind.onclick = () => action(openBinding);
    document.getElementById("password-form").onsubmit=e=>{e.preventDefault();action(async()=>{const p=document.getElementById("new-password").value;if(p!==document.getElementById("repeat-password").value)throw Error("两次密码不同。");await extensionAPI("/api/auth/password",{old_password:document.getElementById("old-password").value,password:p});sessionStorage.clear();location.assign("/login");});};
  };
}).catch(()=>{/* The login transport redirects an expired or revoked session. */});
