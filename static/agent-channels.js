/* Settings live only inside the assistant panel. No secrets in HTML, storage or URLs. */
globalThis.agentChannels = (() => {
  const url = "/api/agent/channels";
  const protocols = {chat:"Chat Completions", responses:"Responses", anthropic:"Claude Messages"};
  const guards = new WeakMap();
  const canLeave = root => guards.get(root)?.() ?? true;

  function mount(root, settings, onUpdate) {
    const panel = document.createElement("section");
    panel.className = "ac-settings";
    root.replaceChildren(panel);
    const find = selector => panel.querySelector(selector);
    const mounted = () => panel.isConnected && root.contains(panel);
    let busy = false, dirty = false;

    guards.set(root, () => !mounted() || !dirty || confirm("渠道配置尚未保存，确定放弃修改吗？"));
    function status(message, error = false) {
      const box = find(".ac-status");
      box.textContent = message;
      box.classList.toggle("ac-error", error);
    }

    // Never apply an old response after the panel has been replaced.
    async function run(button, operation) {
      if (busy) return;
      busy = true;
      const fields = find("fieldset"), label = button.textContent;
      const key = find("#ac-key")?.value.trim();
      fields.disabled = true;
      button.textContent = "处理中…";
      status("");
      try {
        await operation();
      } catch (error) {
        const message = error.message || "操作失败，请重试。";
        if (mounted()) status(key ? message.replaceAll(key, "••••") : message, true);
      } finally {
        fields.disabled = false;
        button.textContent = label;
        busy = false;
      }
    }

    async function change(payload, message) {
      const result = await api(url, payload);
      if (!mounted()) return;
      settings = result;
      dirty = false;
      list(message);
      onUpdate?.(result);
    }

    function list(message = "") {
      root.scrollTop = 0;
      const {channels, active_id, providers, limit, storage_ready} = settings;
      const count = channels.filter(c => !c.readonly).length;
      const full = count >= limit;
      panel.innerHTML = `
        <fieldset>
          <div class="ac-heading">
            <h3>我的渠道 <small>${count} / ${limit}</small></h3>
            <button class="btn small" id="ac-add" type="button" ${full || !storage_ready ? "disabled" : ""}>＋ 添加渠道</button>
          </div>
          ${!storage_ready ? `<p class="ac-error">服务器暂未启用密钥存储，请联系管理员。</p>` :
            full ? `<p>渠道数量已达上限，删除旧渠道后可继续添加。</p>` : ""}
          ${channels.map((c, index) => {
            const active = active_id === c.id;
            const provider = providers.find(p => p.id === c.provider);
            return `<div class="ac-row${active ? " ac-current" : ""}" data-index="${index}">
              <div class="ac-info">
                <strong>${esc(c.name)}</strong>
                ${active ? `<span class="ac-badge">当前使用</span>` : ""}
                ${c.readonly ? `<span class="ac-badge">沿用 VOC</span>` : ""}
                ${!c.configured ? `<small>未配置</small>` : ""}
                <small class="ac-details">${esc(provider?.label || c.provider)} · ${esc(c.model || "未选择模型")} · ${esc(protocols[c.protocol])}</small>
                ${provider?.custom ? `<small class="ac-details">${esc(c.base_url)}</small>` : ""}
              </div>
              <div class="ac-actions">
                ${!active && c.configured ? `<button type="button" class="btn small" data-act="select">使用</button>` : ""}
                ${c.configured ? `<button type="button" class="btn small" data-act="test">测试</button>` : ""}
                ${c.readonly ? "" : `<button type="button" class="btn small" data-act="edit">编辑</button>
                  <button type="button" class="btn small danger" data-act="delete">删除</button>`}
              </div>
            </div>`;
          }).join("")}
          ${channels.some(c => c.readonly) ? `<p>VOC 渠道使用你在商品评论中保存的配置，可前往商品评论 VOC 修改。</p>` : ""}
          <div class="ac-status" role="status" aria-live="polite"></div>
        </fieldset>`;
      status(message);
      find("fieldset").onclick = event => {
        const button = event.target.closest("button");
        if (!button || busy) return;
        if (button.id === "ac-add") return editor();
        const c = channels[Number(button.closest(".ac-row").dataset.index)];
        const action = button.dataset.act;
        if (action === "edit") return editor(c);
        if (action === "delete" && !confirm(`确定删除渠道「${c.name}」及其密钥吗？此操作无法撤销。`)) return;
        run(button, async () => {
          if (action === "test") {
            const response = await api(url + "/test", {id:c.id, revision:c.revision});
            if (mounted()) status(`${c.name} · ${response.message || "连接成功"}`);
          } else {
            await change({action, id:c.id, revision:c.revision}, action === "delete" ? "渠道已删除。" : `已切换至「${c.name}」。`);
          }
        });
      };
    }

    function editor(channel) {
      root.scrollTop = 0;
      const {channels, providers, active_id} = settings;
      let provider = providers.find(p => p.id === (channel?.provider || "deepseek")) || providers[0];
      const active = !!channel && channel.id === active_id;
      const options = providers.flatMap(p => p.custom
        ? Object.keys(protocols).map(protocol => ({provider:p, protocol, label:{
          chat:"兼容中转", responses:"Responses 中转", anthropic:"Claude 中转"
        }[protocol]}))
        : [{provider:p, protocol:p.protocol, label:p.label}]);
      panel.innerHTML = `
        <fieldset>
          <div class="ac-heading">
            <h3>${channel ? "编辑渠道" : "添加模型渠道"}</h3>
            ${channels.length ? `<button type="button" class="btn small" id="ac-back">返回列表</button>` : ""}
          </div>
          <p>选择服务商，填入该平台的 API 密钥。只使用你信任的渠道，服务商可能按用量收费。</p>
          <div class="ac-presets" role="group" aria-label="模型服务商">
            ${options.map((option, i) => `<button type="button" data-preset="${i}">
              <span>${esc(option.label)}</span>
              <small>${option.provider.custom ? "自定义地址" : "官方直连"}</small>
            </button>`).join("")}
          </div>
          <div class="ac-grid">
            <label>渠道名称<input class="input" id="ac-name" maxlength="50" placeholder="自定义名称"></label>
            <label>接口协议<select class="input" id="ac-protocol"></select></label>
          </div>
          <label>接口地址<input class="input" id="ac-base" type="url" maxlength="512" autocomplete="off" spellcheck="false" placeholder="https://example.com/v1"></label>
          <small id="ac-help"></small>
          <label>API 密钥<input class="input" id="ac-key" type="password" maxlength="512" autocomplete="new-password" spellcheck="false" autocapitalize="off"></label>
          <small id="ac-key-hint"></small>
          <div class="ac-heading ac-models">
            <label for="ac-model">使用模型</label>
            <button type="button" id="ac-fetch" class="btn small">获取模型列表</button>
          </div>
          <select class="input" id="ac-model"></select>
          <input class="input" id="ac-manual" maxlength="160" placeholder="输入服务商提供的模型 ID" aria-label="模型 ID" autocomplete="off" spellcheck="false" hidden>
          <small id="ac-model-hint"></small>
          ${active ? "" : `<label class="ac-activate"><input type="checkbox" id="ac-use" ${!channel || !active_id ? "checked" : ""}>保存后设为当前渠道</label>`}
          <div class="ac-footer">
            <div class="ac-status" role="status" aria-live="polite"></div>
            <div class="ac-actions ac-bottom">
              <button class="btn" type="button" id="ac-test">测试连接</button>
              <button class="btn primary" type="button" id="ac-save">保存渠道</button>
            </div>
          </div>
        </fieldset>`;
      const name = find("#ac-name"), protocol = find("#ac-protocol"), base = find("#ac-base");
      const key = find("#ac-key"), model = find("#ac-model"), manual = find("#ac-manual");
      const chosen = () => model.value || manual.value.trim();
      const reusable = () => channel?.configured && provider.id === channel.provider &&
        protocol.value === channel.protocol && base.value.trim() === channel.base_url;

      function models(ids, value, fetched = false) {
        const choices = Array.from(new Set(ids.filter(Boolean)));
        model.replaceChildren(...choices.map(id => new Option(id, id)), new Option("手动输入模型 ID", ""));
        model.value = choices.includes(value) ? value : value && !fetched ? "" : choices[0] || "";
        manual.value = model.value ? "" : value || "";
        manual.hidden = !!model.value;
        find("#ac-model-hint").textContent = fetched
          ? choices.length ? `已读取 ${choices.length} 个模型，请确认选择。` : "服务商未返回模型，请手动输入。"
          : choices.length ? "已提供常用模型，也可以用密钥获取可用列表。" : "填好地址和密钥后可获取模型列表，或直接输入模型 ID。";
      }
      function keyHint() {
        key.placeholder = reusable() ? "已保存，留空沿用原密钥" : "粘贴此服务商的 API 密钥";
        find("#ac-key-hint").textContent = reusable() ? "填写新密钥将替换原密钥。" :
          channel ? "连接信息变更后需重新输入密钥。" : "密钥仅供当前账号使用，保存后不会显示明文。";
      }
      function highlight() {
        panel.querySelectorAll("[data-preset]").forEach((button, i) => {
          const o = options[i];
          button.setAttribute("aria-pressed", String(o.provider === provider && (!provider.custom || o.protocol === protocol.value)));
        });
      }
      function preset(option, initial = false) {
        const old = initial && channel;
        const autoName = !name.value.trim() || name.value === provider.label;
        provider = option.provider;
        if (old || autoName) name.value = old ? channel.name : provider.label;
        const allowed = provider.custom ? Object.keys(protocols) : provider.id === "openai" ? ["chat", "responses"] : [provider.protocol];
        protocol.replaceChildren(...allowed.map(p => new Option(protocols[p], p)));
        protocol.disabled = allowed.length === 1;
        protocol.value = option.protocol;
        base.readOnly = !provider.custom;
        base.value = old ? channel.base_url : provider.base_url || "";
        find("#ac-help").textContent = provider.custom
          ? "仅支持 HTTPS 公网域名和默认端口。请填写 API 根地址，勿附带密钥或请求参数。"
          : "已自动填入官方地址。使用其他地址请选择中转渠道。";
        key.value = "";
        highlight();
        keyHint();
        models(provider.models || [], old ? channel.model : "");
      }
      preset({provider, protocol:channel?.protocol || provider.protocol}, true);
      find("fieldset").oninput = event => {
        dirty = true;
        status("");
        if ([base, protocol].includes(event.target)) {
          key.value = "";
          highlight();
          keyHint();
        }
        if ([base, protocol, key].includes(event.target)) models(provider.models || [], chosen());
      };
      find(".ac-presets").onclick = event => {
        const button = event.target.closest("[data-preset]");
        if (!button || button.getAttribute("aria-pressed") === "true") return;
        dirty = true;
        status("");
        preset(options[Number(button.dataset.preset)]);
      };
      model.onchange = () => {
        manual.hidden = !!model.value;
        if (!manual.hidden) manual.focus();
      };
      if (channels.length) find("#ac-back").onclick = () => {
        if (!canLeave(root)) return;
        dirty = false;
        list();
      };
      function reject(field, message) {
        status(message, true);
        field.focus();
      }
      function submit(button, action) {
        const body = {
          name:name.value.trim(), provider:provider.id, protocol:protocol.value, base_url:base.value.trim(), model:chosen()
        };
        if (channel) Object.assign(body, {id:channel.id, revision:channel.revision});
        if (!body.name) return reject(name, "请填写渠道名称。");
        if (provider.custom) {
          let destination;
          try { destination = new URL(body.base_url); } catch {}
          if (!destination || destination.protocol !== "https:" || destination.port ||
              destination.username || destination.password || /[?#]/.test(body.base_url) ||
              !destination.hostname.includes(".") || /^[\d.]+$/.test(destination.hostname)) {
            return reject(base, "请输入 HTTPS 公网域名地址，不要包含账号、端口号、参数或片段。");
          }
        }
        if (key.value.trim()) body.api_key = key.value.trim();
        if ((!body.api_key && !reusable()) || (body.api_key && body.api_key.length < 8)) {
          return reject(key, "请填写有效的 API 密钥。");
        }
        if (action !== "models" && !body.model) return reject(manual, "请获取模型列表并选择模型，或手动输入模型 ID。");
        run(button, async () => {
          if (action === "save") {
            await change({...body, action, activate:active || find("#ac-use").checked}, "渠道已保存。");
            return;
          }
          const response = await api(`${url}/${action}`, body);
          if (!mounted()) return;
          if (action === "models") {
            models(response.models, body.model, true);
            dirty ||= chosen() !== body.model;
          }
          else status(response.message || "连接成功。");
        });
      }
      for (const [id, action] of [["fetch","models"],["test","test"],["save","save"]]) {
        const button = find(`#ac-${id}`);
        button.onclick = () => submit(button, action);
      }
    }
    if (!settings.channels.length && settings.storage_ready) editor();
    else list();
  }

  return {mount, canLeave};
})();
