"use strict";
(() => {
  const active = new Set(["queued", "running"]);
  const jobs = "/api/top100/jobs";
  const path = "/api/top100/batch";
  const state = {id: null, loaded: false, entries: [], directory: null, index: 0, options: null,
    running: false, picking: false, pauseRequested: false, message: ""};
  const changed = () => window.dispatchEvent(new Event("top100-batch-change"));
  const completed = () => `批量查询结束，已保存 ${state.entries.filter(entry => entry.file).length} / ${state.entries.length} 份 Excel。`;

  function holder() {
    const key = "walmart-top100-runner";
    let id = localStorage.getItem(key);
    if (!id) {
      id = crypto.randomUUID();
      localStorage.setItem(key, id);
    }
    return id;
  }

  function command(action, fields = {}) {
    return extensionAPI(path, {action, batch_id: state.id, holder: holder(), ...fields});
  }

  function adopt(reply) {
    const batch = reply.batch;
    state.id = batch?.id || null;
    state.options = batch?.options || null;
    state.entries = batch?.entries.map(entry => ({status: "等待采集", detail: "", ...entry})) || [];
    const next = state.entries.findIndex(entry => entry.outcome === "pending");
    state.index = next < 0 ? state.entries.length : next;
  }

  async function restore() {
    if (state.loaded || state.running) return;
    const reply = await extensionAPI(path);
    if (reply.batch) {
      adopt(reply);
      state.message = state.index < state.entries.length ? "已恢复批量队列。点击「选择文件夹并继续」，选回原保存目录。" : completed();
    }
    state.loaded = true;
    changed();
  }

  async function exclusive(work) {
    await navigator.locks.request(`walmart-top100:${serverUser.id}`, {ifAvailable: true}, async lock => {
      if (!lock) throw Error("批量查询正在同一浏览器的另一个看板运行。");
      await work();
    });
  }

  function select(lists, checked) {
    if (state.options || state.running) return;
    if (checked) {
      const selected = new Set(state.entries.map(entry => entry.url));
      for (const list of lists) {
        if (selected.has(list.url)) continue;
        state.entries.push({...list, id: crypto.randomUUID(), status: "等待采集", detail: ""});
        selected.add(list.url);
      }
    } else {
      const removed = new Set(lists.map(list => list.url));
      state.entries = state.entries.filter(entry => !removed.has(entry.url));
    }
    changed();
  }

  function remove(id) {
    if (state.options || state.running) return;
    state.entries = state.entries.filter(entry => entry.id !== id);
    changed();
  }

  async function clear() {
    if (state.running) return;
    if (state.options) {
      if (state.index < state.entries.length && !window.confirm("清空已保存的批量队列？已有快照和 Excel 可继续使用。")) return;
      await exclusive(async () => adopt(await command("clear")));
    }
    Object.assign(state, {id: null, entries: [], index: 0, options: null, message: "", pauseRequested: false});
    changed();
  }

  async function retry() {
    if (state.running) return;
    await exclusive(async () => adopt(await command("retry")));
    state.message = "失败榜单已重新排队。选择保存文件夹后可继续。";
    changed();
  }

  async function pick() {
    if (state.running || state.picking) return;
    state.picking = true;
    changed();
    try {
      state.directory = await window.showDirectoryPicker({id: "walmart-top100", mode: "readwrite"});
    } catch (error) {
      if (error.name !== "AbortError") throw error;
    } finally {
      state.picking = false;
      changed();
    }
  }

  async function existingFile(name) {
    try {
      return await (await state.directory.getFileHandle(name)).getFile();
    } catch (error) {
      if (error.name === "NotFoundError") return null;
      if (error.name === "TypeMismatchError") return {size: -1};
      throw error;
    }
  }

  async function checksum(bytes) {
    const digest = await crypto.subtle.digest("SHA-256", bytes);
    return Array.from(new Uint8Array(digest), value => value.toString(16).padStart(2, "0")).join("");
  }

  async function writeExcel(entry, name, bytes) {
    if (globalThis.serverSignedOut) throw Error("登录已失效，请重新登录。");
    let filename = name;
    for (let suffix = 2; ; suffix++) {
      const existing = await existingFile(filename);
      if (!existing || (existing.size === 0 && filename === entry.stage?.name)) break;
      filename = name.replace(/\.xlsx$/, `-${suffix}.xlsx`);
    }
    const digest = await checksum(bytes);
    await command("stage", {entry_id: entry.id, name: filename, digest, size: bytes.byteLength});
    const file = await state.directory.getFileHandle(filename, {create: true});
    const writer = await file.createWritable();
    try {
      await writer.write(bytes);
      await command("claim");
      await writer.close();
    } catch (error) {
      await writer.abort().catch(() => {});
      throw error;
    }
    return digest;
  }

  async function collect(entry) {
    const jobPath = `${jobs}/${entry.id}`;
    await command("prepare", {entry_id: entry.id});
    browserCollector.wake();
    window.dispatchEvent(new CustomEvent("top100-batch-run", {detail: entry.id}));
    for (;;) {
      const run = await extensionAPI(jobPath + "?summary=1");
      if (!active.has(run.status)) break;
      entry.status = run.paused ? "待手动验证" : "采集中";
      entry.detail = run.progress;
      changed();
      await new Promise(resolve => setTimeout(resolve, 1500));
    }
    const snapshot = await extensionAPI(jobPath);
    if (!snapshot.rows.length) {
      return command("failed", {entry_id: entry.id});
    }
    entry.status = "已采集 · 正在保存 Excel";
    entry.detail = "";
    changed();
    const stage = entry.stage;
    if (stage) {
      const file = await existingFile(stage.name);
      if (file?.size === stage.size && await checksum(await file.arrayBuffer()) === stage.digest) {
        return command("saved", {entry_id: entry.id, digest: stage.digest, detail: "已核对并确认原 Excel 文件。"});
      }
    }
    let digest;
    const result = await top100Export.run("xlsx", snapshot, (done, total) => {
      entry.detail = `处理主图 ${done} / ${total}`;
      changed();
    }, async (name, bytes) => {
      digest = await writeExcel(entry, name.replace(/\.xlsx$/, `-${entry.id}.xlsx`), bytes);
    });
    return command("saved", {entry_id: entry.id, digest,
      detail: snapshot.status === "completed" ? result : `${result} ${snapshot.progress}`});
  }

  async function run(options) {
    if (state.running || state.picking || !state.loaded || !state.directory || state.index >= state.entries.length) return;
    state.running = true;
    state.message = "";
    state.pauseRequested = false;
    changed();
    try {
      if (await state.directory.requestPermission({mode: "readwrite"}) !== "granted") {
        throw Error("请选择允许写入的文件夹。");
      }
      await exclusive(async () => {
        await browserCollector.requireForQuery("top100");
        const latest = await extensionAPI(path);
        if (state.options && latest.batch?.id !== state.id) throw Error("已保存的队列有变更，请刷新看板。");
        if (latest.batch && latest.batch.id === state.id) adopt(latest);
        if (!state.options) {
          state.id ||= crypto.randomUUID();
          adopt(await command("create", {...options, urls: state.entries.map(entry => entry.url)}));
        }
        await command("claim");
        const heartbeat = setInterval(() => command("claim").catch(() => {}), 15000);
        try {
          if (state.options.detail_enabled !== options.detail_enabled || state.options.workers !== options.workers) {
            adopt(await command("options", options));
          }
          while (state.index < state.entries.length && !state.pauseRequested) {
            const entry = state.entries[state.index];
            entry.status = "正在核对采集进度";
            entry.detail = "";
            changed();
            adopt(await collect(entry));
            changed();
          }
          state.message = state.index === state.entries.length ? completed() : "批量已暂停，可以继续剩余榜单。";
        } finally {
          clearInterval(heartbeat);
          await command("release").catch(() => {});
        }
      });
    } catch (error) {
      if (state.options && state.index < state.entries.length) {
        const latest = await extensionAPI(path).catch(() => null);
        if (latest?.batch?.id === state.id) adopt(latest);
        const entry = state.entries[state.index];
        if (entry) {
          if (!entry.status.startsWith("已采集")) entry.status = "待继续";
          entry.detail = error.message;
        }
      }
      state.message = `批量已暂停。${error.message}`;
    } finally {
      state.running = false;
      changed();
    }
  }

  function pause() {
    state.pauseRequested = true;
    state.message = "当前榜单处理完成后暂停。";
    changed();
  }

  globalThis.top100Batch = {state, restore, select, remove, clear, retry, pick, run, pause};
})();
