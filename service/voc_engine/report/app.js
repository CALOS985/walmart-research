(() => {
  "use strict";

  const $ = id => document.getElementById(id);
  const state = JSON.parse($("report-data").textContent);
  const {analysis, reviews} = state;
  const {metrics} = analysis;
  const number = new Intl.NumberFormat("zh-CN");
  const count = value => number.format(value);
  const pct = value => value == null ? "—" : count(value) + "%";
  const esc = value => String(value ?? "").replace(/[&<>"']/g, ch => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[ch]);
  const track = value => `<span class="track" aria-hidden="true"><span style="--fill:${Math.max(0, Math.min(100, Number(value) || 0))}%"></span></span>`;
  const join = parts => parts.filter(Boolean).join(" · ");
  const empty = text => `<p class="empty">${text}</p>`;

  const scope = {current: "当前变体", other: "其他变体", unknown: "归属未知"};
  const product = state.product || {};
  $("title").textContent = product.name || "商品评论";
  document.title = `沃尔玛 VOC · ${product.name || state.item_id}`;
  $("item").textContent = `Item ${state.item_id}`;
  const dateRange = metrics.date_start === metrics.date_end ? metrics.date_start :
    `${metrics.date_start} 至 ${metrics.date_end}`;
  $("sample").textContent = join([`${count(reviews.length)} 条评论`, scope[state.variant_scope], dateRange]);
  const sampleBadge = state.filtered_sample ? "导出筛选样本" :
    state.source === "import" ? "导入样本" : state.completion !== "all_pages" ? "部分采集" : "";
  $("sample-badge").textContent = sampleBadge;
  $("sample-badge").hidden = !sampleBadge;
  $("average").textContent = metrics.average == null ? "—" : metrics.average.toFixed(2);
  $("score-base").textContent = `${count(metrics.rated)} 条有效评分`;
  $("as-of").textContent = `统计日期 ${metrics.as_of}`;

  const cards = [
    ["好评率", pct(metrics.good_rate), `${count(metrics.good)} 条 · 4–5 星`, "positive"],
    ["差评率", pct(metrics.bad_rate), `${count(metrics.bad)} 条 · 1–2 星`, "negative"],
    ["近 30 天", `${count(metrics.recent_count)} 条`,
      metrics.recent_bad_rate == null ? "按评论日期" : `差评率 ${pct(metrics.recent_bad_rate)}`, ""]
  ];
  $("metrics").innerHTML = cards.map(([label, value, note, tone]) =>
    `<div class="metric ${tone}"><span>${label}</span><strong>${value}</strong><span>${note}</span></div>`).join("");
  $("stars").innerHTML = metrics.rated ? analysis.stars.map(star => `
    <button type="button" class="star-row ${star.star <= 2 ? "low" : star.star === 3 ? "mid" : ""}"
      data-star="${star.star}" aria-label="${star.star} 星，${count(star.count)} 条" ${star.count ? "" : "disabled"}>
      <span>${star.star} 星</span>${track(star.percent)}<strong>${count(star.count)}</strong>
    </button>`).join("") : empty("暂无有效评分");

  function renderTrend() {
    const range = $("trend-range").value;
    const months = analysis.trend;
    let selection = months;
    if (range !== "all" && months.length) {
      const [year, month] = months.at(-1).month.split("-").map(Number);
      const cutoff = new Date(Date.UTC(year, month - Number(range), 1)).toISOString().slice(0, 7);
      selection = months.filter(row => row.month >= cutoff);
    }
    if (!selection.length) {
      $("trend").innerHTML = empty("暂无带日期的有效评分");
      return;
    }
    const max = Math.max(...selection.map(row => row.count));
    $("trend").innerHTML = `<table><thead><tr><th scope="col">月份</th><th scope="col">评论数</th><th scope="col">均分</th><th scope="col">差评率</th></tr></thead>
      <tbody>${selection.slice().reverse().map(row => `<tr>
        <td>${esc(row.month)}</td><td class="volume"><div>${track(row.count * 100 / max)}<strong>${count(row.count)}</strong></div></td>
        <td>${count(row.average)}</td><td>${pct(row.bad_rate)}</td></tr>`).join("")}</tbody></table>`;
  }
  $("trend-range").disabled = !analysis.trend.length;
  $("trend-range").addEventListener("change", renderTrend);
  renderTrend();

  const sampleNotes = [
    metrics.verified_known && `验证购买 ${pct(metrics.verified_rate)}（${count(metrics.verified_known)} 条状态已知）`,
    metrics.media_known && `含图或视频 ${pct(metrics.media_rate)}（${count(metrics.media_known)} 条状态已知）`,
    state.total_text != null && `网站文字评论 ${count(state.total_text)} 条`,
    state.total_rating != null && `网站全部评分 ${count(state.total_rating)} 条`,
    state.shared_variant_reviews && "Walmart 多变体共用评论",
    metrics.missing_dates && `${count(metrics.missing_dates)} 条日期未知，未纳入月度趋势`,
    reviews.length && metrics.rated < 30 && "有效评分少于 30 条",
    metrics.recent_count > 0 && metrics.recent_count < 10 && "近 30 天有效评分少于 10 条",
    !state.filtered_sample && state.completion === "all_pages" && state.total_text > 0 &&
      state.total_text !== reviews.length && "去重后的评论数与网站文字评论数有差异"
  ].filter(Boolean);
  $("method").hidden = !sampleNotes.length;
  $("method-content").innerHTML = `<ul>${sampleNotes.map(note => `<li>${esc(note)}</li>`).join("")}</ul>`;

  const reasonGroups = [
    ["negative", "差评原因", "bad", "negative"],
    ["positive", "好评原因", "good", "positive"],
    ["high_star_complaints", "高星中的抱怨", "good", "negative"]
  ];
  const reasonList = (items, key) => `<div class="reason-list">${items.map(reason => `
    <button type="button" class="reason-row" data-group="${key}" data-tag="${esc(reason.label)}">
      <span>${esc(reason.label)}</span><strong>${count(reason.count)} 条 · ${pct(reason.percent)}</strong>
    </button>`).join("")}</div>`;
  $("reasons").innerHTML = reasonGroups.map(([key, label]) => {
    const group = analysis[key];
    const note = key === "high_star_complaints" ?
      `${count(group.count)} / ${count(group.denominator)} 条好评提到问题` :
      `基于 ${count(group.denominator)} 条${key === "negative" ? "差评" : "好评"}`;
    const example = group.items[0]?.examples[0];
    const leading = group.items.slice(0, 4), remaining = group.items.slice(4);
    return `<section class="panel reason ${key}"><h2>${label}</h2><p class="denominator">${note}</p>
      ${leading.length ? reasonList(leading, key) : empty("暂无明确反馈")}
      ${example?.text ? `<blockquote>${esc(example.text)}</blockquote>
        <button type="button" class="text-button evidence-link" data-review="${esc(example.review_id)}">查看原文</button>` : ""}
      ${remaining.length ? `<details class="more-reasons"><summary>其余 ${count(remaining.length)} 项</summary>
        ${reasonList(remaining, key)}</details>` : ""}
    </section>`;
  }).join("");

  const dimensions = analysis.dimensions.filter(group => group.items.length);
  $("topics").hidden = !dimensions.length;
  $("dimensions").innerHTML = dimensions.map(group => `<section><h3>${esc(group.dimension)}</h3><ul>
    ${group.items.map(item => `<li>${esc(item.label)} · ${count(item.count)} 条</li>`).join("")}</ul></section>`).join("");

  function renderWords() {
    const list = analysis.words[$("word-scope").value];
    const largest = list[0]?.count || 1;
    $("word-download").disabled = !list.length;
    $("words").innerHTML = list.length ? list.map(word => {
      const size = 13 + 15 * Math.sqrt(word.count / largest);
      return `<button type="button" class="word" data-word="${esc(word.word)}" style="font-size:${size.toFixed(2)}px"
        title="${count(word.count)} 次">${esc(word.word)}</button>`;
    }).join("") : empty("暂无词频");
  }
  $("word-section").hidden = !Object.values(analysis.words).some(list => list.length);
  $("word-scope").addEventListener("change", renderWords);
  $("word-download").addEventListener("click", () => {
    const bounds = $("words").getBoundingClientRect();
    const pad = 18, scale = Math.max(1, window.devicePixelRatio || 1);
    const canvas = document.createElement("canvas");
    canvas.width = Math.ceil((bounds.width + pad * 2) * scale);
    canvas.height = Math.ceil((bounds.height + pad * 2) * scale);
    const ctx = canvas.getContext("2d");
    ctx.scale(scale, scale);
    ctx.fillStyle = "#fff";
    ctx.fillRect(0, 0, canvas.width / scale, canvas.height / scale);
    for (const button of $("words").querySelectorAll(".word")) {
      const box = button.getBoundingClientRect();
      const style = getComputedStyle(button);
      const x = box.x - bounds.x + pad;
      const y = box.y - bounds.y + pad;
      ctx.fillStyle = style.backgroundColor;
      ctx.beginPath();
      ctx.roundRect(x, y, box.width, box.height, 7);
      ctx.fill();
      ctx.fillStyle = style.color;
      ctx.font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(button.textContent, x + box.width / 2, y + box.height / 2, box.width - 12);
    }
    const link = document.createElement("a");
    link.download = `walmart-${state.item_id}-${$("word-scope").value}.png`;
    link.href = canvas.toDataURL("image/png");
    link.click();
  });
  renderWords();

  const filters = {
    search: $("review-search"), star: $("rating-filter"), verified: $("verified-filter"),
    from: $("date-from"), to: $("date-to")
  };
  const ratings = {bad: [1, 2], good: [4, 5], 1: [1], 2: [2], 3: [3], 4: [4], 5: [5]};
  const verification = {yes: true, no: false, unknown: null};
  const verifiedLabel = {true: "已验证购买", false: "无验证徽章"};
  const tagTone = tag => tag.sentiment === "positive" || tag.sentiment === "negative" ? tag.sentiment : "";
  const tags = review => review.analysis?.tags || [];
  const sortedReviews = reviews.slice().sort((a, b) => (b.date || "").localeCompare(a.date || ""));
  const pageSize = 20;
  let page = 1, selectedReason = null, selectedWord = null;

  function clearFilters() {
    for (const field of Object.values(filters)) field.value = "";
    selectedReason = null;
    selectedWord = null;
    page = 1;
  }

  function renderReviews() {
    const {search, star, verified, from, to} = filters;
    const query = search.value.trim().toLowerCase();
    const results = sortedReviews.filter(review =>
      (!star.value || ratings[star.value].includes(review.rating)) &&
      (!verified.value || review.verified === verification[verified.value]) &&
      (!from.value || review.date && review.date >= from.value) &&
      (!to.value || review.date && review.date <= to.value) &&
      (!selectedReason || tags(review).some(tag => tag.dimension !== "人群与场景" &&
        tag.label === selectedReason.tag && tag.sentiment === selectedReason.sentiment)) &&
      (!selectedWord || review.text.toLowerCase().includes(selectedWord)) &&
      (!query || [review.title, review.text, review.author, review.item_id, ...tags(review).map(tag => tag.label)]
        .join(" ").toLowerCase().includes(query))
    );
    const totalPages = Math.max(1, Math.ceil(results.length / pageSize));
    page = Math.min(page, totalPages);
    const offset = (page - 1) * pageSize;
    $("filtered-count").textContent = join([
      `${count(results.length)} / ${count(reviews.length)} 条`, selectedReason?.tag
    ]);
    $("clear-filters").hidden = !selectedReason && !selectedWord && !Object.values(filters).some(field => field.value);
    $("review-rows").innerHTML = results.length ? results.slice(offset, offset + pageSize).map(review => `
      <article class="review-entry">
        <div><span class="rating">${review.rating ? `${review.rating} ★` : "—"}</span>
          ${review.date ? `<small class="muted">${esc(review.date)}</small>` : ""}</div>
        <div class="review-body">
          ${review.title ? `<p class="review-title">${esc(review.title)}</p>` : ""}
          <p class="excerpt">${esc(review.text || "仅评分")}</p>
          ${tags(review).length ? `<div class="tags">${tags(review).slice(0, 3).map(tag =>
            `<span class="tag ${tagTone(tag)}">${esc(tag.label)}</span>`).join("")}</div>` : ""}
        </div>
        <div class="review-author">${esc(review.author || "匿名")}${review.verified === true ? "<small>已验证购买</small>" : ""}
          ${review.has_media ? "<small>含图或视频</small>" : ""}</div>
        <button type="button" class="text-button" data-review="${esc(review.id)}">查看原文</button>
      </article>`).join("") : empty(reviews.length ? "没有匹配的评论" : "此报告没有评论");
    $("pagination").hidden = totalPages <= 1;
    $("table-page").textContent = `${page} / ${totalPages}`;
    $("prev-page").disabled = page === 1;
    $("next-page").disabled = page === totalPages;
  }

  const dialog = $("review-dialog");
  function openReview(id) {
    const review = reviews.find(row => row.id === id);
    if (!review) return;
    const context = join([review.author || "匿名", review.date, verifiedLabel[review.verified] || "验证状态未知",
      review.has_media && "含图或视频", review.item_id ? "Item " + review.item_id : "归属未知"]);
    const variant = Array.isArray(review.variant) ? join(review.variant) : review.variant;
    $("review-detail").innerHTML = `
      ${review.rating ? `<div class="rating">${review.rating} ★</div>` : ""}
      <h2 id="detail-title">${esc(review.title || "评论原文")}</h2>
      <p class="muted">${esc(context)}</p>
      ${variant ? `<p class="muted">${esc(variant)}</p>` : ""}
      <p class="full-text">${esc(review.text || "仅评分")}</p>
      ${tags(review).length ? `<h3>标签与证据</h3>${tags(review).map(tag => `<div>
        <span class="tag ${tagTone(tag)}">${esc(join([tag.dimension, tag.label]))}</span>
        ${tag.evidence ? `<blockquote>${esc(tag.evidence)}</blockquote>` : ""}
      </div>`).join("")}` : ""}
    `;
    dialog.showModal();
  }

  for (const [key, field] of Object.entries(filters)) {
    field.addEventListener(key === "search" ? "input" : "change", () => {
      if (key === "search" || key === "star") selectedWord = null;
      if (key === "star") selectedReason = null;
      page = 1;
      renderReviews();
    });
  }
  $("clear-filters").addEventListener("click", () => { clearFilters(); renderReviews(); });
  for (const [id, step] of [["prev-page", -1], ["next-page", 1]]) {
    $(id).addEventListener("click", () => {
      page += step;
      renderReviews();
      $("review-rows").scrollIntoView({block: "start"});
    });
  }
  $("close-dialog").addEventListener("click", () => dialog.close());
  document.addEventListener("click", event => {
    const button = event.target.closest("button[data-review], button[data-star], button[data-group], button[data-word]");
    if (!button) return;
    const {review, star, tag, group, word} = button.dataset;
    if (review !== undefined) {
      openReview(review);
      return;
    }
    clearFilters();
    if (star) filters.star.value = star;
    if (group) {
      const [, , rating, sentiment] = reasonGroups.find(([key]) => key === group);
      filters.star.value = rating;
      selectedReason = {tag, sentiment};
    }
    if (word) {
      const scope = $("word-scope").value;
      filters.star.value = scope === "negative" ? "bad" : scope === "positive" ? "good" : "";
      filters.search.value = word;
      selectedWord = word;
    }
    renderReviews();
    $("reviews").scrollIntoView({block: "start"});
  });
  renderReviews();

  const price = product.price != null && product.price !== "" ? join([product.currency, product.price]) : "";
  const facts = [
    ["品牌", product.brand], ["卖家", product.seller], ["采集时价格", price],
    ["库存", {IN_STOCK: "有库存", OUT_OF_STOCK: "缺货"}[product.stock] || product.stock],
    ["网站评分", product.site_average], ["商品页评分数", product.site_rating_count]
  ].filter(([, value]) => value != null && value !== "");
  const factList = entries => `<dl class="facts">${entries.map(([key, value]) =>
    `<dt>${esc(key)}</dt><dd>${esc(value)}</dd>`).join("")}</dl>`;
  const points = product.selling_points || [];
  const highlights = product.highlights || [];
  const specs = product.specifications || [];
  $("product").hidden = !(facts.length || points.length || highlights.length || specs.length || product.description);
  $("product-nav").hidden = $("product").hidden;
  $("product-details").innerHTML = [
    facts.length ? factList(facts) : "",
    product.description ? `<p>${esc(product.description)}</p>` : "",
    points.length ? `<h3>卖点</h3><ul class="product-list">${points.map(point => `<li>${esc(point)}</li>`).join("")}</ul>` : "",
    highlights.length ? `<h3>商品亮点</h3>${factList(highlights.map(part => [part.name, part.value]))}` : "",
    specs.length ? `<h3>规格</h3>${factList(specs.map(spec => [spec.name, spec.value]))}` : ""
  ].join("");
})();
