"use strict";
// Keep only the interface language. Do not derive it from account or research data.
window.uiLanguage = (() => {
  const url = new URL(location.href);
  const preferred = url.searchParams.get("lang");
  let lang = preferred === "en" || preferred === "zh" ? preferred : null;
  try {
    if (lang) localStorage.setItem("walmart-ui-lang", lang);
    else lang = localStorage.getItem("walmart-ui-lang");
  } catch { /* An explicit URL also works with blocked storage. */ }
  const english = lang === "en";
  document.documentElement.lang = english ? "en" : "zh-CN";
  const text = (zh, en) => english ? en : zh;
  function switchLink(anchor) {
    const target = new URL(location.href);
    target.searchParams.set("lang", english ? "zh" : "en");
    anchor.href = target.pathname + target.search + target.hash;
    anchor.hreflang = anchor.lang = english ? "zh-CN" : "en";
    anchor.textContent = text("English", "中文");
  }
  return {english, text, switchLink};
})();
