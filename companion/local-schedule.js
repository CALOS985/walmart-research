"use strict";

const localSchedule = (() => {
  const preference = "local-schedule-account";
  const runnerKey = "local-schedule-runner";
  const pulse = "local-schedule-pulse";
  const due = "local-schedule-due";
  const runnerUrl = `${PORTAL}/local-collector`;
  let syncing;

  const owner = async () => (await chrome.storage.local.get(preference))[preference];
  const tracked = async () => (await chrome.storage.session.get(runnerKey))[runnerKey];

  async function badge(waiting) {
    await chrome.action.setBadgeText({text: waiting ? "!" : ""});
    await chrome.action.setTitle({title: waiting ? "沃尔玛定时采集等待处理" : "打开沃尔玛调研看板"});
  }

  async function runner(account) {
    const record = await tracked();
    if (!record || record.account !== account) return null;
    const tab = await chrome.tabs.get(record.tab).catch(() => null);
    return tab && (tab.url === runnerUrl || tab.pendingUrl === runnerUrl) ? record : null;
  }

  async function wake() {
    if (syncing) return syncing;
    syncing = (async () => {
      const account = await owner();
      if (!account) return;
      if (!await chrome.alarms.get(pulse)) await chrome.alarms.create(pulse, {periodInMinutes: 1});
      const response = await fetch(`${PORTAL}/api/browser/local-status`, {
        credentials: "include", redirect: "error", cache: "no-store", signal: AbortSignal.timeout(12000)
      });
      if (!response.ok) return;
      const status = await response.json();
      if (status.account_id !== account || await owner() !== account) return;
      const when = Date.parse(status.next_run_at);
      if (when > Date.now()) await chrome.alarms.create(due, {when});
      else await chrome.alarms.clear(due);
      if (!status.ready || await runner(account)) return;
      if (await owner() !== account) return;
      const tab = await chrome.tabs.create({url: "about:blank", active: false});
      await chrome.storage.session.set({[runnerKey]: {tab: tab.id, account, waiting: false}});
      if (await owner() === account) await chrome.tabs.update(tab.id, {url: runnerUrl});
      else await chrome.tabs.remove(tab.id).catch(() => {});
    })().finally(() => { syncing = null; });
    return syncing;
  }

  async function focus(record) {
    const tab = await chrome.tabs.update(record.tab, {active: true});
    await chrome.windows.update(tab.windowId, {focused: true});
  }

  async function openWaiting() {
    const record = await runner(await owner());
    if (!record?.waiting) return false;
    await focus(record);
    return true;
  }

  async function removed(tabId) {
    const record = await tracked();
    if (record?.tab !== tabId) return false;
    await chrome.storage.session.remove(runnerKey);
    await badge(false);
    return true;
  }

  async function deviceStatus(account) {
    const enabled = await owner() === account;
    const record = enabled ? await runner(account) : null;
    return {enabled, running: Boolean(record), waiting: Boolean(record?.waiting)};
  }

  async function dispatch(message, sender) {
    const account = message.account_id;
    if (typeof account !== "string" || !/^[a-f0-9-]{36}$/.test(account)) throw Error("定时采集账号无效。");
    const fromRunner = new URL(sender.url).pathname === "/local-collector";
    if (fromRunner) {
      const record = await tracked();
      if (record?.tab !== sender.tab.id || record.account !== account || await owner() !== account) {
        throw Error("此标签页没有当前账号的本机定时任务。");
      }
      if (message.type === "LOCAL_RUNNER_READY") return {ready: true};
      if (message.type === "LOCAL_RUNNER_IDLE") {
        await chrome.tabs.remove(record.tab);
        return {closed: true};
      }
      if (message.type === "LOCAL_RUNNER_WAITING") {
        const waiting = message.waiting === true;
        if (waiting !== record.waiting) {
          await chrome.storage.session.set({[runnerKey]: {...record, waiting}});
          await badge(waiting);
        }
        return {waiting};
      }
      throw Error("定时运行页命令无效。");
    }
    if (message.type === "LOCAL_GET") return deviceStatus(account);
    if (message.type === "LOCAL_SET" && typeof message.enabled === "boolean") {
      const previous = await owner();
      if (message.enabled) {
        await chrome.storage.local.set({[preference]: account});
        if (previous && previous !== account) {
          const old = await runner(previous);
          if (old) await chrome.tabs.remove(old.tab).catch(() => {});
        }
        await wake().catch(() => {});
      } else if (previous === account) {
        await chrome.storage.local.remove(preference);
        await Promise.all([chrome.alarms.clear(pulse), chrome.alarms.clear(due)]);
        const record = await runner(account);
        if (record) await chrome.tabs.remove(record.tab).catch(() => {});
      }
      return deviceStatus(account);
    }
    if (message.type === "LOCAL_SYNC") {
      if (await owner() === account) await wake().catch(() => {});
      return deviceStatus(account);
    }
    if (message.type === "LOCAL_OPEN") {
      const record = await owner() === account ? await runner(account) : null;
      if (!record) throw Error("本机当前没有正在运行的定时任务。");
      await focus(record);
      return deviceStatus(account);
    }
    throw Error("本机定时采集命令无效。");
  }

  const check = () => { wake().catch(() => {}); };
  chrome.alarms.onAlarm.addListener(alarm => { if (alarm.name === pulse || alarm.name === due) check(); });
  chrome.runtime.onStartup.addListener(check);
  chrome.runtime.onInstalled.addListener(check);
  check();
  return {dispatch, openWaiting, removed};
})();
