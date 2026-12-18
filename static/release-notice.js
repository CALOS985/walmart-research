"use strict";

(() => {
  const controls = document.querySelector(".browser-collector .collector-controls");
  const launch = document.createElement("button");
  launch.type = "button";
  launch.className = "btn";
  launch.textContent = "更新说明";
  launch.hidden = true;
  controls.append(launch);

  const dialog = document.createElement("dialog");
  dialog.id = "release-notice";
  dialog.setAttribute("aria-labelledby", "release-title");
  dialog.innerHTML = `
    <header class="modal-head">
      <div><h2 id="release-title">看板已更新</h2><p id="release-assistant" role="status"></p></div>
      <form method="dialog"><button class="icon-btn" type="submit" aria-label="关闭更新说明">×</button></form>
    </header>
    <ul class="release-changes" id="release-changes"></ul>
    <section class="release-install">
      <h3>安装或更新采集助手</h3>
      <ol>
        <li>下载 ZIP 并解压。已有助手时，可将新版文件覆盖到原扩展目录。</li>
        <li>打开 <code>chrome://extensions</code> 或 <code>edge://extensions</code>，开启开发者模式。更新原目录后点「重新加载」，首次安装时点「加载已解压的扩展程序」，选择含 <code>manifest.json</code> 的目录。</li>
        <li>看到安装或更新成功页后，点击「打开沃尔玛调研看板」，再点击「连接插件」。也可以刷新已打开的看板。</li>
      </ol>
    </section>
    <form class="form-actions" method="dialog">
      <button class="btn" type="submit" autofocus>我知道了</button>
      <a class="btn primary" id="release-download" href="/api/browser/download" data-native-download download></a>
    </form>`;
  document.body.append(dialog);

  let release, seenKey, memorySeen, lastCheck = 0, checking = false;

  function seen() {
    if (memorySeen === release.notice_version) return true;
    try { return localStorage.getItem(seenKey) === release.notice_version; }
    catch { return false; }
  }

  function assistantStatus() {
    if (!release) return;
    const target = `v${release.assistant_version}`;
    const status = browserCollector.assistantStatus(release.assistant_version);
    const label = dialog.querySelector("#release-assistant");
    dialog.querySelector(".release-install").hidden = status.current;
    if (status.current) label.textContent = `已检测到采集助手 v${status.version}，可以使用当前功能。`;
    else if (status.version) label.textContent = `当前采集助手 v${status.version}，请下载并更新至 ${target}。`;
    else label.textContent = status.checking ? "正在检测当前采集助手…" : `请在当前浏览器安装采集助手 ${target}。`;
  }

  function openNotice(automatic) {
    if (!release || globalThis.serverSignedOut || document.querySelector("dialog[open]")) return;
    if (automatic && (document.hidden || seen())) return;
    assistantStatus();
    dialog.showModal();
    memorySeen = release.notice_version;
    try { localStorage.setItem(seenKey, memorySeen); } catch { /* The current page still remembers the notice. */ }
  }

  function show(automatic) {
    if (automatic && seenKey && navigator.locks) {
      navigator.locks.request(seenKey, () => openNotice(true)).catch(() => openNotice(true));
    } else {
      openNotice(automatic);
    }
  }

  async function check() {
    if (checking || globalThis.serverSignedOut || document.hidden) return;
    if (release && Date.now() - lastCheck < 300000) {
      show(true);
      return;
    }
    checking = true;
    try {
      const user = await serverReady;
      const next = await extensionAPI("/api/browser/release");
      const noticeVersion = next.notice_version || next.server_version;
      seenKey = `walmart-release-seen:${user.id}`;
      if (noticeVersion !== release?.notice_version || next.assistant_version !== release?.assistant_version) {
        release = {...next, notice_version: noticeVersion};
        dialog.querySelector("#release-title").textContent = `看板已更新至 v${noticeVersion}`;
        dialog.querySelector("#release-download").textContent = `下载采集助手 v${release.assistant_version}`;
        const items = release.changes.slice(0, 5).map(change => {
          const item = document.createElement("li");
          const title = document.createElement("strong");
          const detail = document.createElement("p");
          title.textContent = change.title;
          detail.textContent = change.detail;
          item.append(title, detail);
          return item;
        });
        dialog.querySelector("#release-changes").replaceChildren(...items);
        assistantStatus();
      }
      lastCheck = Date.now();
      launch.hidden = false;
      show(true);
    } catch { /* A temporary connection issue must not interrupt the dashboard. */ }
    finally { checking = false; }
  }

  launch.onclick = () => show(false);
  window.addEventListener("collector-version-change", assistantStatus);
  document.addEventListener("close", event => { if (event.target !== dialog) show(true); }, true);
  document.addEventListener("visibilitychange", check);
  window.addEventListener("focus", check);
  setInterval(check, 300000);
  check();
})();
