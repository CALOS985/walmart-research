"use strict";

document.getElementById("version").textContent = "v" + chrome.runtime.getManifest().version;
if (new URLSearchParams(location.search).get("updated") === "1") {
  const heading = "采集助手更新成功";
  document.getElementById("title").textContent = heading;
  document.title = heading + " · 沃尔玛调研";
  document.getElementById("next-step").textContent = "新版助手已在当前浏览器启用。打开看板，或刷新已打开的看板，再点击「连接插件」。";
}
