"use strict";
const {english, text: tr} = uiLanguage;
const get = id => document.getElementById(id);
const submit = get("auth-submit");
const toggle = get("switch-mode");
const forgot = get("forgot-password");
const username = get("username");
const password = get("password");
const confirmation = get("confirm-password");
const verificationFields = {};
const modes = english ? {
  login: {title: "Sign in to your workspace", hint: "Use your username or verified email address.", submit: "Sign in", pending: "Signing in…"},
  register: {title: "Request an account", hint: "Verify your email and submit your application. An administrator must approve your account before you can sign in.", submit: "Request access", pending: "Submitting…"},
  reset: {title: "Reset your password", hint: "Enter your verified email to receive a code and choose a new password.", submit: "Verify and reset password", pending: "Resetting…"},
} : {
  login: {title: "登录调研工作台", hint: "可使用用户名或已绑定的邮箱登录。", submit: "登录", pending: "正在登录…"},
  register: {title: "使用邮箱注册", hint: "验证邮箱后提交注册，账号由管理员审批开通。", submit: "注册并申请开通", pending: "正在提交注册…"},
  reset: {title: "重置密码", hint: "使用账号已绑定的邮箱接收验证码，设置新密码。", submit: "验证并重置密码", pending: "正在重置密码…"},
};
let mode = "login";

function showPassword(input, visible) {
  input.type = visible ? "text" : "password";
  const button = get(input.id + "-toggle");
  button.setAttribute("aria-pressed", String(visible));
  button.setAttribute("aria-label", english
    ? (visible ? "Hide " : "Show ") + (input === password ? "password" : "password confirmation")
    : (visible ? "隐藏" : "显示") + (input === password ? "密码" : "确认密码"));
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
  if (!response.ok) {
    const message = typeof data.detail === "string" ? data.detail : "操作失败，请稍后重试。";
    throw Error(tr(message, authMessages.get(message) || "Could not complete this request. Try again or contact the administrator."));
  }
  return data;
}

const authMessages = new Map([
  ["注册已关闭，请联系管理员。", "Registration is closed. Contact the administrator."],
  ["此用户名已被使用，请更换用户名。", "This username is taken. Choose another."],
  ["账号须为 3–80 位字母、数字或 _ @ . + -。", "Use 3–80 letters, digits or _ . + - for your username."],
  ["请使用不含 @ 的用户名，邮箱请填写在邮箱栏。", "Use a username without @. Enter your email separately."],
  ["密码长度须为 12–128 个字符。", "Passwords must contain 12–128 characters."],
  ["验证码不正确或已失效，请重新输入或获取验证码。", "The code is incorrect or has expired. Try again or request a new code."],
  ["账号或密码错误。", "Incorrect username, email or password."],
  ["账号尚未开通或已停用，请联系管理员。", "Your account is pending approval or disabled. Contact the administrator."],
  ["邮箱格式不正确，请修改后重试。", "Enter a valid email address."],
  ["邮箱后缀暂不支持，请改用 Gmail、163、QQ、Outlook 等主流邮箱。", "Unsupported email provider. Try Gmail, 163, QQ or Outlook."],
  ["此邮箱已关联账号，请更换邮箱或使用已有账号登录。", "This email is already in use. Sign in or choose another address."],
  ["此邮箱已作为旧账号登录名，请登录该账号后绑定邮箱。", "Sign in with your existing account to link this email."],
  ["请求过于频繁，请稍后重试。", "Too many requests. Please try again later."],
  ["验证码邮件发送失败，请稍后重试或联系管理员。", "Could not send the email. Try again later or contact the administrator."],
]);
const config = fetch("/api/auth/config").then(response => response.json());
config.then(settings => { toggle.hidden = !settings.registration_enabled; }).catch(() => {});

async function prepareVerification(target, enabled) {
  if (verificationFields[target]) return;
  const {emailFields, verification} = await import("/assets/email-verification.js?v=2.3.67");
  get(target + "-email-fields").innerHTML = emailFields(target);
  const reset = target === "reset";
  verificationFields[target] = verification(target, {
    enabled,
    send(email) {
      if (reset) return authRequest("password/reset/code", {email});
      if (!username.reportValidity()) throw Error(tr("请先填写用户名。", "Enter your username first."));
      return authRequest("register/code", {username: username.value.trim(), email});
    },
    notice(text, error) {
      if (mode !== target) return;
      notice(reset && !error ? tr("如果该邮箱已绑定且账号已启用，验证码将发送至该邮箱，10 分钟内有效。", "If this email belongs to an active account, a code will be sent. It expires in 10 minutes.") : text, error);
    },
  });
  if (reset) {
    get("reset-email").placeholder = tr("输入已绑定的邮箱", "Enter your verified email");
    get("reset-email").oninput = () => {
      get("reset-code").value = "";
      if (enabled) notice("");
    };
  }
}

function renderMode(target, settings) {
  mode = target;
  const hash = mode === "login" ? "" : "#" + mode;
  // A normal visit to /login stays there. Also support links from the project page.
  if (location.hash && location.hash !== hash) history.replaceState(null, "", location.pathname + location.search + hash);
  const switcher = get("auth-language");
  uiLanguage.switchLink(switcher);
  switcher.hash = hash;
  document.title = modes[mode].title + tr(" · 沃尔玛调研", " · Walmart Research");
  const login = mode === "login", register = mode === "register", reset = mode === "reset";
  const unavailable = !login && !settings.email_verification_enabled;
  get("auth-title").textContent = modes[mode].title;
  get("auth-hint").textContent = modes[mode].hint;
  get("username-field").hidden = username.disabled = reset;
  get("username-label").textContent = register ? tr("用户名", "Username") : tr("用户名或邮箱", "Username or email");
  username.placeholder = register ? tr("设置用户名", "Choose a username") : tr("输入用户名或邮箱", "Username or email");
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
  get("password-label").textContent = reset ? tr("新密码", "New password") : tr("密码", "Password");
  get("confirm-label").textContent = reset ? tr("确认新密码", "Confirm new password") : tr("确认密码", "Confirm password");
  get("confirm-field").hidden = confirmation.disabled = login;
  confirmation.required = !login;
  get("remember-field").hidden = forgot.hidden = !login;
  password.autocomplete = login ? "current-password" : "new-password";
  submit.textContent = modes[mode].submit;
  submit.disabled = unavailable;
  toggle.hidden = login && !settings.registration_enabled;
  toggle.textContent = login ? tr("还没有账号？申请注册 →", "New here? Request an account →") : reset ? tr("← 返回登录", "← Back to sign in") : tr("已有账号？返回登录 →", "Already registered? Sign in →");
  document.querySelector(".auth-foot").textContent = reset
    ? tr("尚未绑定邮箱或无法收取验证码？请联系管理员。", "No verified email or missing code? Contact the administrator.")
    : tr("新账号需管理员审批开通。遇到登录问题请联系管理员。", "New accounts require approval. Contact the administrator if you need help.");
  notice(unavailable ? english ? "Email verification is not configured. Contact the administrator." : `邮件服务尚未启用，暂时无法${reset ? "重置密码" : "注册"}。请联系管理员。` : "", unavailable);
  (reset ? get("reset-email") : username).focus();
}

async function changeMode(target) {
  toggle.disabled = forgot.disabled = submit.disabled = true;
  try {
    const settings = await config;
    if (target === "register" && !settings.registration_enabled) target = "login";
    if (target !== "login") await prepareVerification(target, settings.email_verification_enabled);
    renderMode(target, settings);
  } catch {
    submit.disabled = false;
    notice(tr("暂时无法加载邮箱验证，请刷新后重试或联系管理员。", "Email verification could not load. Refresh the page or contact the administrator."), true);
  } finally {
    toggle.disabled = forgot.disabled = false;
  }
}
function followAuthLink() {
  const target = location.hash === "#register" ? "register" : location.hash === "#reset" ? "reset" : "login";
  if (target !== mode && !toggle.disabled) changeMode(target);
}
followAuthLink();
window.addEventListener("hashchange", followAuthLink);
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
        throw Error(tr("两次密码不同。", "The passwords do not match."));
      }
      get(mode + "-email-fields").disabled = true;
      if (mode === "reset") {
        await authRequest("password/reset", payload);
        globalThis.accountPrivacy?.notify();
        username.value = payload.email;
        get("remember-device").checked = false;
        renderMode("login", await config);
        toggle.disabled = forgot.disabled = false;
        notice(tr("密码已重置，请使用新密码登录。", "Password reset. Sign in with your new password."));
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
