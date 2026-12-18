"use strict";
(() => {
  const clean = value => typeof value === "string" ? value.replace(/\s+/g, " ").trim() : "";
  const finite = value => typeof value === "number" && Number.isFinite(value) ? value : null;
  const id = value => /^[0-9]{1,20}$/.test(String(value ?? "")) ? String(value) : "";
  const inProductPath = value => clean(value).match(/\/ip\/(?:[^/?#]+\/)?([0-9]{1,20})(?:[/?#]|$)/)?.[1] || "";
  const amount = value => finite(value) === null ? "" : "$" + value.toFixed(2);
  const array = value => Array.isArray(value) ? value : [];
  const count = text => text.match(/\d[\d.,]*\s?[KM]?\+?/i)?.[0].trim() || "";

  function badges(source, doc) {
    const entries = [];
    for (const flag of array(source?.flags)) entries.push([flag?.key, flag?.text]);
    for (const group of [...array(source?.groups), ...array(source?.groupsV2)]) {
      for (const member of array(group?.members)) {
        const texts = array(member?.badgeContent || member?.content)
          .filter(part => part?.type === "TEXT").map(part => clean(part.value)).join(" ");
        entries.push([member?.key || member?.memId, texts || member?.text || member?.slaText]);
      }
    }
    // Look only at explicit badge elements on a product page. Full-page text can include other products.
    if (doc) {
      for (const badge of doc.querySelectorAll('main [data-testid*="social-proof"],main [data-automation-id*="badge"]')) {
        if (badge.closest('[data-item-id],[aria-roledescription="carousel"],[data-testid*="carousel"]')) continue;
        const text = clean(badge.textContent);
        if (text.length < 180) entries.push(["", text]);
      }
    }
    const result = {salesText:"",salesCount:"",cartText:"",cartCount:"",claimText:""};
    for (const [key, value] of entries) {
      const text = clean(value);
      const number = count(text);
      if (!number) continue;
      if (/\bcarts?\b/i.test(text) || /CART/i.test(key || "")) {
        if (!result.cartText) Object.assign(result, {cartText:text,cartCount:number});
      } else if (/\b(bought|sold|purchased)\b/i.test(text) || /PURCHASE/i.test(key || "")) {
        if (!result.salesText) Object.assign(result, {salesText:text,salesCount:number});
      } else if (!result.claimText && /claimed|deal is gone/i.test(text)) {
        result.claimText = text;
      }
    }
    return result;
  }

  function row(product, iid, doc) {
    const prices = product.priceInfo || {};
    const current = prices.currentPrice || {};
    const price = finite(current.price) ?? finite(product.price) ?? finite(prices.minPrice);
    const priceText = clean(current.priceString || prices.linePrice || prices.itemPrice ||
      prices.linePriceDisplay).replace(/^(now|from)\s+/i, "") || amount(price);
    const old = prices.wasPrice;
    const rawLimit = product.orderLimit;
    const limit = typeof rawLimit === "string" && /^\d+$/.test(rawLimit) ? Number(rawLimit) : rawLimit;
    return {
      itemId:iid, title:clean(product.name), brand:clean(product.brand?.name || product.brand),
      image:clean(product.imageInfo?.thumbnailUrl || product.imageInfo?.allImages?.[0]?.url || product.image),
      price, priceText, wasPrice:clean(old?.priceString || old) || amount(finite(old?.price ?? old)),
      orderLimit:Number.isInteger(limit) && limit >= 0 && limit <= 2147483647 ? limit : null,
      rating:finite(product.averageRating ?? product.rating?.averageRating),
      reviews:finite(product.numberOfReviews ?? product.rating?.numberOfReviews),
      sponsored:product.isSponsoredFlag === true || product.isSponsored === true,
      ...badges(product.badges, doc)
    };
  }

  function locateListing(data) {
    const direct = data?.searchResult || data?.search?.searchResult;
    if (Array.isArray(direct?.itemStacks)) return direct;
    const queue = [{value:data, depth:0}];
    for (let i=0; i<queue.length && i<2000; i++) {
      const {value, depth} = queue[i];
      if (!value || typeof value !== "object") continue;
      if (Array.isArray(value.itemStacks) && (value.paginationV2 || value.itemStacks.some(s => Array.isArray(s?.items)))) return value;
      if (depth < 9) {
        for (const child of Object.values(value)) if (child && typeof child === "object") queue.push({value:child,depth:depth+1});
      }
    }
    throw Error("页面中未找到榜单商品列表。");
  }

  function listing(doc, data, url) {
    const result = locateListing(data);
    const pageNumber = value => /^\d+$/.test(String(value ?? "")) && Number(value) > 0 ? Number(value) : null;
    const page = pageNumber(url.searchParams.get("page") || 1);
    const pagination = result.paginationV2 || result.pagination || {};
    const declared = pageNumber(pagination.pageProperties?.page ?? pagination.currentPage);
    if (!page || declared && declared !== page) throw Error("页面商品尚未切换到请求的页码。");
    let maxPage = Math.max(page, pageNumber(pagination.maxPage ?? pagination.totalPages) || 1);
    for (const link of doc.querySelectorAll('a[href*="page="]')) {
      try {
        const next = new URL(link.getAttribute("href"), url);
        if (next.origin === url.origin && next.pathname.replace(/\/$/, "") === url.pathname.replace(/\/$/, "")) {
          maxPage = Math.max(maxPage, pageNumber(next.searchParams.get("page")) || 1);
        }
      } catch {}
    }
    const items = [];
    const sortKey = value => {
      const key = clean(value).toLowerCase().replace(/^sort\s*(?:by\s*)?[:|]?\s*/, "").replace(/[\s-]+/g, "_");
      if (key === "relevance" || key === "recommended") return "best_match";
      return /^(?:best_seller|best_match|price_low|price_high|rating_high|newest)$/.test(key) ? key : null;
    };
    let actualSort = null;
    for (const control of doc.querySelectorAll('select[name="sort"],select[aria-label*="Sort"],[data-testid="sort-by-dropdown"],button')) {
      const text = clean(control.textContent);
      const label = clean(control.getAttribute("aria-label"));
      if (control.tagName === "BUTTON" && !control.matches('[data-testid="sort-by-dropdown"]') &&
          !/^sort\b/i.test(text) && !/^sort\b/i.test(label)) continue;
      actualSort = sortKey(control.value || text) || sortKey(label);
      if (actualSort) break;
    }
    actualSort ||= sortKey(pagination.pageProperties?.sort ?? result.sort);
    for (const stack of result.itemStacks) {
      if (!stack) continue;
      const placement = [stack.layoutEnum,stack.type,stack.subType,stack.meta?.layoutEnum,stack.meta?.type,stack.meta?.subType,
        stack.title,stack.meta?.title,stack.meta?.sponsoredLabel]
        .join(" ").replace(/([a-z])([A-Z])/g,"$1-$2");
      if (/carousel|secondary[-_ ]*stack|sponsored[-_ ]*(?:brands?|by\b)|brand[-_ ]*(?:shop|box|banner|showcase|ads?)/i.test(placement)) continue;
      for (const product of array(stack.items)) {
        if (!product) continue;
        const iid = inProductPath(product.canonicalUrl) || id(product.usItemId);
        if (iid && clean(product.name)) items.push(row(product, iid));
      }
    }
    if (!items.length && Number(result.aggregatedCount) > 0) throw Error("榜单包含商品，但当前页面没有可识别的主结果。");
    return {page,maxPage,items,actualSort,actualZip:observedPostalCode(doc)};
  }

  function observedPostalCode(doc) {
    const header = doc.querySelector("header")?.textContent || "";
    const postal = header.slice(0, 5000).match(/[A-Za-z .'-]+,\s*(\d{5})\b/) ||
      (doc.body?.textContent || "").match(/Ships to.{0,80}?\b(\d{5})\b/);
    return postal?.[1] || null;
  }

  function parse(doc, address, mode) {
    const url = new URL(address);
    if (url.origin !== "https://www.walmart.com") throw Error("仅支持 Walmart 消费者站。");
    if (url.pathname.startsWith("/blocked") || doc.getElementById("px-captcha") ||
        /robot or human|access denied|are you a human/i.test(doc.title)) {
      throw Error("Walmart 要求验证。");
    }
    const embedded = doc.getElementById("__NEXT_DATA__");
    if (!embedded) {
      if (/verify.{0,24}human|press.{0,20}hold|captcha/i.test((doc.body?.innerText || "").slice(0,5000))) {
        throw Error("Walmart 要求验证。");
      }
      throw Error("页面尚未返回榜单数据。");
    }
    const root = JSON.parse(embedded.textContent);
    const initial = root.props?.pageProps?.initialData;
    const data = initial?.data || initial;
    if (mode === "top100-list") return listing(doc, data, url);
    const product = data?.product || initial?.product;
    const expected = inProductPath(url.pathname);
    const actual = id(product?.usItemId) || inProductPath(product?.canonicalUrl) || id(root.query?.usItemId) || id(root.query?.id);
    if (!product || !expected || actual !== expected) throw Error("详情页 Item ID 无法确认。");
    return {...row(product, expected, doc), actualZip:observedPostalCode(doc)};
  }

  globalThis.WalmartTop100 = {parse};
})();
