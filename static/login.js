"use strict";
const get = id => document.getElementById(id);
const submit = get("auth-submit");
const toggle = get("switch-mode");
const forgot = get("forgot-password");
const username = get("username");
const password = get("password");
const confirmation = get("confirm-password");
const verificationFields = {};
const modes = {
  login: {title: "登录调研工作台", hint: "可使用用户名或已绑定的邮箱登录。", submit: "登录", pending: "正在登录…"},
  register: {title: "使用邮箱注册", hint: "验证邮箱后提交注册，账号由管理员审批开通。", submit: "注册并申请开通", pending: "正在提交注册…"},
  reset: {title: "重置密码", hint: "使用账号已绑定的邮箱接收验证码，设置新密码。", submit: "验证并重置密码", pending: "正在重置密码…"},
};
let mode = "login";

function showPassword(input, visible) {
  input.type = visible ? "text" : "password";
  const button = get(input.id + "-toggle");
  button.setAttribute("aria-pressed", String(visible));
  button.setAttribute("aria-label", (visible ? "隐藏" : "显示") + (input === password ? "密码" : "确认密码"));
}
for (const input of [password, confirmation]) {
  get(input.id + "-toggle").onclick = () => showPassword(input, input.type === "password");
  window.addEventListener("pagehide", () => showPassword(input, false));
}

function notice(text, error = false) {
  const message = get("auth-message");
  message.textContent = text;
  message.className = error ? "notice warn" : "notice";
  message.hidden = !text;
}

async function authRequest(path, payload) {
  const response = await fetch(`/api/auth/${path}`, {method: "POST", credentials: "same-origin",
    headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload)});
  const data = await response.json();
  if (!response.ok) throw Error(typeof data.detail === "string" ? data.detail : "操作失败，请稍后重试。");
  return data;
}

const config = fetch("/api/auth/config").then(response => response.json());
config.then(settings => { toggle.hidden = !settings.registration_enabled; }).catch(() => {});

async function prepareVerification(target, enabled) {
  if (verificationFields[target]) return;
  const {emailFields, verification} = await import("/assets/email-verification.js?v=2.3.66");
  get(target + "-email-fields").innerHTML = emailFields(target);
  const reset = target === "reset";
  verificationFields[target] = verification(target, {
    enabled,
    send(email) {
      if (reset) return authRequest("password/reset/code", {email});
      if (!username.reportValidity()) throw Error("请先填写用户名。");
      return authRequest("register/code", {username: username.value.trim(), email});
    },
    notice(text, error) {
      if (mode !== target) return;
      notice(reset && !error ? "如果该邮箱已绑定且账号已启用，验证码将发送至该邮箱，10 分钟内有效。" : text, error);
    },
  });
  if (reset) {
    get("reset-email").placeholder = "输入已绑定的邮箱";
    get("reset-email").oninput = () => {
      get("reset-code").value = "";
      if (enabled) notice("");
    };
  }
}

function renderMode(target, settings) {
  mode = target;
  const login = mode === "login", register = mode === "register", reset = mode === "reset";
  const unavailable = !login && !settings.email_verification_enabled;
  get("auth-title").textContent = modes[mode].title;
  get("auth-hint").textContent = modes[mode].hint;
  get("username-field").hidden = username.disabled = reset;
  get("username-label").textContent = register ? "用户名" : "用户名或邮箱";
  username.placeholder = register ? "设置用户名" : "输入用户名或邮箱";
  username.maxLength = register ? 80 : 254;
  for (const name of ["register", "reset"]) {
    const fields = get(name + "-email-fields");
    fields.hidden = fields.disabled = mode !== name;
  }
  if (reset) {
    get("reset-email").value = username.value.includes("@") ? username.value.trim() : "";
  } else if (verificationFields.reset) {
    get("reset-email").value = get("reset-code").value = "";
  }
  password.value = confirmation.value = "";
  showPassword(password, false);
  showPassword(confirmation, false);
  get("password-label").textContent = reset ? "新密码" : "密码";
  get("confirm-label").textContent = reset ? "确认新密码" : "确认密码";
  get("confirm-field").hidden = confirmation.disabled = login;
  confirmation.required = !login;
  get("remember-field").hidden = forgot.hidden = !login;
  password.autocomplete = login ? "current-password" : "new-password";
  submit.textContent = modes[mode].submit;
  submit.disabled = unavailable;
  toggle.hidden = login && !settings.registration_enabled;
  toggle.textContent = login ? "还没有账号？申请注册 →" : reset ? "← 返回登录" : "已有账号？返回登录 →";
  document.querySelector(".auth-foot").textContent = reset
    ? "尚未绑定邮箱或无法收取验证码？请联系管理员。"
    : "新账号需管理员审批开通。遇到登录问题请联系管理员。";
  notice(unavailable ? `邮件服务尚未启用，暂时无法${reset ? "重置密码" : "注册"}。请联系管理员。` : "", unavailable);
  (reset ? get("reset-email") : username).focus();
}

async function changeMode(target) {
  toggle.disabled = forgot.disabled = submit.disabled = true;
  try {
    const settings = await config;
    if (target !== "login") await prepareVerification(target, settings.email_verification_enabled);
    renderMode(target, settings);
  } catch {
    submit.disabled = false;
    notice("暂时无法加载邮箱验证，请刷新后重试或联系管理员。", true);
  } finally {
    toggle.disabled = forgot.disabled = false;
  }
}
forgot.onclick = () => changeMode("reset");
toggle.onclick = () => changeMode(mode === "login" ? "register" : "login");

get("auth-form").onsubmit = async event => {
  event.preventDefault();
  if (submit.disabled) return;
  submit.disabled = toggle.disabled = forgot.disabled = true;
  submit.textContent = modes[mode].pending;
  notice("");
  try {
    if (mode !== "login") {
      const payload = {...verificationFields[mode].values(), password: password.value};
      if (payload.password !== confirmation.value) {
        confirmation.focus();
        throw Error("两次密码不同。");
      }
      get(mode + "-email-fields").disabled = true;
      if (mode === "reset") {
        await authRequest("password/reset", payload);
        globalThis.accountPrivacy?.notify();
        username.value = payload.email;
        get("remember-device").checked = false;
        renderMode("login", await config);
        toggle.disabled = forgot.disabled = false;
        notice("密码已重置，请使用新密码登录。");
        password.focus();
        return;
      }
      await authRequest("register", {...payload, username: username.value.trim()});
      verificationFields.register.clear();
      password.value = confirmation.value = "";
      location.replace("/register/pending");
      return;
    }
    await authRequest("login", {username: username.value.trim(), password: password.value, remember_device: get("remember-device").checked});
    password.value = "";
    globalThis.accountPrivacy?.notify();
    let next = new URLSearchParams(location.search).get("next");
    // The separately hosted Sorftime app sends an expired tab to bare /login.
    if (!next && document.referrer) {
      const previous = new URL(document.referrer);
      if (previous.origin === location.origin && previous.pathname === "/sorftime/") next = "/sorftime/";
    }
    location.replace(dashboardRoutes.loginTarget(next));
  } catch (error) {
    notice(error.message, true);
    if (mode !== "login") get(mode + "-email-fields").disabled = false;
    submit.disabled = toggle.disabled = forgot.disabled = false;
    submit.textContent = modes[mode].submit;
  }
};
