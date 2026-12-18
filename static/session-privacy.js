"use strict";
// Never broadcast Item IDs, usernames, credentials or research data between tabs.
(() => {
  const protectedPage = location.pathname !== "/login";
  const login = () => globalThis.dashboardRoutes?.loginURL() || "/login";
  let channel, checking = false;
  try { channel = new BroadcastChannel("walmart-account-session"); } catch {}
  function reset(target = "/") {
    if (globalThis.serverSignedOut) return;
    globalThis.serverSignedOut = true;
    // Hide immediately, before navigation or any outstanding request can repaint old data.
    document.documentElement.style.visibility = "hidden";
    document.querySelectorAll("input,textarea").forEach(input => input.value = "");
    document.querySelectorAll("#view-content,#admin-content,#modal-body,#admin-modal-body").forEach(node => node.replaceChildren());
    location.replace(target);
  }
  function guardResponse(response) {
    if (globalThis.serverSignedOut) throw Error("登录状态已改变，正在重新加载。");
    const account = response.headers.get("X-Account-ID");
    if (account && globalThis.serverUser && account !== serverUser.id) {
      reset();
      throw Error("登录账号已改变，正在重新加载。");
    }
  }
  async function check() {
    if (!protectedPage || document.hidden || checking || !globalThis.serverUser || globalThis.serverSignedOut) return;
    checking = true;
    try {
      const response = await fetch("/api/auth/me", {credentials: "same-origin", cache: "no-store"});
      guardResponse(response);
      if ([401, 403].includes(response.status)) { reset(login()); return; }
      if (response.ok && (await response.json()).user.id !== serverUser.id) reset();
    } catch { /* A network interruption is not a confirmed account change. */ }
    finally { checking = false; }
  }
  globalThis.accountPrivacy = {guardResponse, reset, expired() { reset(login()); }, notify() { channel?.postMessage("changed"); }};
  if (protectedPage) {
    if (channel) channel.onmessage = event => { if (event.data === "changed") reset(); };
    addEventListener("focus", check);
    document.addEventListener("visibilitychange", check);
    addEventListener("pagehide", () => { document.documentElement.style.visibility = "hidden"; });
    addEventListener("pageshow", async event => {
      if (!event.persisted) return;
      // Revalidate before restoring a protected history entry from the page cache.
      try {
        const response = await fetch("/api/auth/me", {credentials:"same-origin",cache:"no-store"});
        if (response.ok && globalThis.serverUser && (await response.json()).user.id === serverUser.id) {
          reset(location.pathname);
          return;
        }
      } catch { /* Unknown identity: discard the previous route as well as the DOM. */ }
      reset();
    });
    setInterval(check, 30000);
  }
})();
