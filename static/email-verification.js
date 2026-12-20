const en = document.documentElement.lang === "en";
export function emailFields(prefix) {
  return `<label class="field"><span>${en ? 'Email' : '邮箱'}</span><input class="input" id="${prefix}-email" autocomplete="email" inputmode="email" maxlength="254" placeholder="${en ? 'name@example.com' : '例如 name@qq.com'}"></label>
    <div class="field"><label for="${prefix}-code">${en ? 'Email verification code' : '邮箱验证码'}</label><div class="email-code-row">
      <input class="input" id="${prefix}-code" inputmode="numeric" autocomplete="one-time-code" maxlength="6" placeholder="${en ? '6 digits' : '6 位数字'}">
      <button class="btn" id="${prefix}-send" type="button">${en ? 'Send code' : '发送验证码'}</button>
    </div></div>`;
}

export function verification(prefix, {enabled, send, notice}) {
  const email = document.getElementById(`${prefix}-email`);
  const code = document.getElementById(`${prefix}-code`);
  const button = document.getElementById(`${prefix}-send`);
  let timer, sending = false;

  function address() {
    const value = email.value.trim();
    if (!/^[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+$/u.test(value)) {
      email.focus();
      throw Error(en ? "Enter a valid email address." : "邮箱格式不正确，请修改后重试。");
    }
    return value;
  }

  function cooldown(seconds) {
    clearTimeout(timer);
    if (!button.isConnected) return;
    button.disabled = !enabled || sending || seconds > 0;
    button.textContent = en ? (seconds > 0 ? `Resend in ${seconds}s` : "Send code")
      : (seconds > 0 ? `${seconds} 秒后重发` : "发送验证码");
    if (seconds > 0) timer = setTimeout(() => cooldown(seconds - 1), 1000);
  }

  cooldown(0);
  button.onclick = async () => {
    sending = true;
    button.disabled = true;
    let resend = 0;
    try {
      const recipient = address();
      const result = await send(recipient);
      resend = result.resend_after;
      notice(en ? `Code sent to ${recipient}. It expires in 10 minutes.` : `验证码已发至 ${recipient}，10 分钟内有效。`);
      code.focus();
    } catch (error) {
      notice(error.message, true);
    } finally {
      sending = false;
      cooldown(resend);
    }
  };

  return {
    values() {
      const recipient = address();
      const value = code.value.trim();
      if (!/^[0-9]{6}$/.test(value)) {
        code.focus();
        throw Error(en ? "Enter the six-digit code from your email." : "请输入邮件中的 6 位验证码。");
      }
      return {email: recipient, code: value};
    },
    email,
    clear() { email.value = ""; code.value = ""; cooldown(0); },
  };
}
