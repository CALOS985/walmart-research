(() => {
  "use strict";

  const flat = rate => ({fee: price => price * rate / 100, label: `${rate}%`});
  const band = (limit, low, high) => ({
    fee: price => price * (price <= limit ? low : high) / 100,
    label: `售价 ≤ $${limit} 按 ${low}%，超过按 ${high}%`
  });
  const split = (limit, low, high) => ({
    fee: price => (Math.min(price, limit) * low + Math.max(0, price - limit) * high) / 100,
    label: `前 $${limit} 按 ${low}%，超出部分按 ${high}%`
  });
  const categories = new Map([
    ["Apparel & Accessories", {fee: p => p * (p <= 15 ? .05 : p <= 20 ? .10 : .15),
      label: "售价 ≤ $15 按 5%，$15–20 按 10%，超过 $20 按 15%"}],
    ["Automotive & Powersports", flat(12)],
    ["Automotive Electronics", flat(12)],
    ["Baby", band(10, 8, 15)],
    ["Base Power Tools", flat(12)],
    ["Beauty", band(10, 8, 15)],
    ["Books", flat(15)],
    ["Camera & Photo", flat(8)],
    ["Cell Phones", flat(8)],
    ["Collectibles", flat(8)],
    ["Compact Appliances", split(300, 12, 8)],
    ["Consumer Electronics", flat(8)],
    ["Decor", flat(15)],
    ["Electronics Accessories", split(100, 15, 8)],
    ["Gourmet Food", flat(15)],
    ["Grocery", band(15, 8, 15)],
    ["Health & Personal Care", band(10, 8, 15)],
    ["Home & Garden", flat(15)],
    ["Indoor & Outdoor Furniture", split(200, 15, 10)],
    ["Industrial & Scientific", flat(12)],
    ["Jewelry", split(250, 20, 5)],
    ["Kitchen", flat(15)],
    ["Luggage & Travel Accessories", flat(15)],
    ["Major Appliances", flat(8)],
    ["Music", flat(15)],
    ["Musical Instruments", flat(12)],
    ["Office Products", flat(15)],
    ["Outdoor Power Tools", band(500, 15, 8)],
    ["Outdoors", flat(15)],
    ["Outdoor Optics & Trail Monitors", flat(8)],
    ["Personal Computers", flat(6)],
    ["Pet Supplies", flat(15)],
    ["Plumbing Heating Cooling & Ventilation", flat(10)],
    ["Printer Cartridges", flat(12)],
    ["Shoes, Handbags & Sunglasses", flat(15)],
    ["Software & Computer Video Games", flat(15)],
    ["Sporting Goods", flat(15)],
    ["Tires & Wheels", flat(10)],
    ["Tools & Home Improvement", flat(15)],
    ["Toys & Games", flat(15)],
    ["Video & DVD", flat(15)],
    ["Video Game Consoles", flat(8)],
    ["Video Games", flat(15)],
    ["Watches", split(1500, 15, 3)],
    ["Everything Else", flat(15)]
  ]);
  const categoryKey = name => name.toLowerCase().trim().replace(/\s+/g, " ");
  const byCategory = new Map([...categories.keys()].map(name => [categoryKey(name), name]));
  for (const [official, template] of [
    ["Baby Products", "Baby"], ["Beauty, Health and Personal Care", "Beauty"],
    ["Home, Kitchen, Decor & Garden", "Home & Garden"], ["Industrial & Scientific Supplies", "Industrial & Scientific"],
    ["Jewelry and Precious Metals", "Jewelry"], ["Appliances - Compact", "Compact Appliances"],
    ["Appliances - Major", "Major Appliances"], ["Outdoors Products and Sports", "Outdoors"],
    ["Plumbing, Heating, Cooling & Ventilation", "Plumbing Heating Cooling & Ventilation"],
    ["Shoes, Handbags, Backpacks & Sunglasses", "Shoes, Handbags & Sunglasses"]
  ]) byCategory.set(categoryKey(official), template);
  const categoryName = name => byCategory.get(categoryKey(name.replace(/[–—]/g, "-"))) || "";

  const KG_PER_LB = 0.45359237;
  const CM_PER_IN = 2.54;
  const money = value => Math.round((value + Number.EPSILON) * 100) / 100;
  const ceilPound = weight => Math.max(1, Math.ceil(weight - 1e-10));
  const storageRates = [
    ["常规 / 旺季前 30 天", .75],
    ["旺季超过 30 天", 2.25],
    ["库龄 366–450 天", 2.25],
    ["库龄超过 450 天", 7.50]
  ];

  const standardBrackets = [[1, 3.45, 1], [2, 4.95, 2], [3, 5.45, 3],
    [20, 5.75, 4], [30, 15.55, 21], [50, 14.55, 31], [Infinity, 17.55, 51]];
  function calculate(input) {
    const {unit, price, category = ""} = input;
    if (unit !== "in/lb" && unit !== "cm/kg") return {error: "请选择 in/lb 或 cm/kg。"};
    let {weight, length, width, height} = input;
    if (![weight, length, width, height].every(value => Number.isFinite(value) && value > 0)) {
      return {error: "包装的长、宽、高和重量均须大于 0。"};
    }
    if (price != null && (!Number.isFinite(price) || price <= 0 || price > 1e9)) {
      return {error: "零售价须大于 0 且不超过 10 亿美元，或留空。"};
    }
    if (unit === "cm/kg") {
      // Round conversion noise before comparing exact fee boundaries.
      weight = Number((weight / KG_PER_LB).toPrecision(14));
      [length, width, height] = [length, width, height].map(value => Number((value / CM_PER_IN).toPrecision(14)));
    }
    const [longest, median, shortest] = [length, width, height].sort((a, b) => b - a);
    if (weight > 500 || longest > 120) return {error: "超出 WFS 范围。重量上限 500 lb，最长边上限 120 in。"};
    if (median >= 105 || shortest >= 93) return {error: "超出大件运输尺寸。次长边须小于 105 in，最短边须小于 93 in。"};

    const lengthGirth = longest + 2 * (median + shortest);
    const volume = length * width * height;
    const dimWeight = volume / 139;
    const cubicFeet = volume / 1728;
    const bulky = weight > 150 || longest > 108 || lengthGirth > 165;
    const oversize = bulky ? 0 : (longest > 96 || lengthGirth > 130) ? 2 :
      (longest > 48 || median > 30 || lengthGirth > 105) ? 1 : 0;
    const tier = bulky ? "大件" : oversize ? `超尺寸 ${oversize}` : "标准件";
    const surcharges = [];
    let baseFee, shippingWeight;
    if (bulky) {
      shippingWeight = ceilPound(weight);
      baseFee = 155 + Math.max(0, shippingWeight - 90) * .80;
    } else {
      const billable = weight < 1 ? weight : Math.max(weight, dimWeight);
      shippingWeight = ceilPound(Math.max(billable, oversize === 2 ? 90 : 0) + .25);
      const [, startFee, startWeight] = standardBrackets.find(([max]) => shippingWeight <= max);
      baseFee = startFee + .40 * (shippingWeight - startWeight);
      if (input.apparel) surcharges.push(["服饰", .50]);
      if (input.hazmat) surcharges.push(["危险品", .50]);
      if (price != null && price < 10) surcharges.push(["低价商品", 1]);
      if (oversize) surcharges.push([tier, oversize === 2 ? 20 : 3]);
    }
    const prep = [];
    if (input.polybag) prep.push(["套袋", .60]);
    if (input.label) prep.push(["贴标", .45]);
    const sum = fees => money(fees.reduce((total, [, amount]) => total + amount, 0));
    const surchargeTotal = sum(surcharges);
    const fulfillmentFee = money(baseFee + surchargeTotal);
    const prepFee = sum(prep);
    const referral = categories.get(categoryName(category));
    const referralFee = price != null && referral ? money(referral.fee(price)) : null;
    const total = money(fulfillmentFee + prepFee + (referralFee ?? 0));
    const notes = [];
    if (price == null) notes.push(bulky ? "未填售价，未估佣金。" : "未填售价，未估佣金及低价附加费。");
    if (price != null && !category) notes.push("未选类目，未估佣金。");
    if (category && !referral) notes.push(`未识别类目“${category}”，未估佣金。`);
    return {
      tier, bulky, oversize, weight, length, width, height, longest, lengthGirth, dimWeight, cubicFeet, shippingWeight,
      baseFee: money(baseFee), surcharges, surchargeTotal, fulfillmentFee, prep, prepFee, referralFee,
      referralRate: referral?.label, total, net: referralFee == null ? null : money(price - total),
      storage: storageRates.map(([label, rate]) => ({label, rate, fee: money(rate * cubicFeet)})), notes
    };
  }

  globalThis.wfsFees = {calculate, categories, standardBrackets, storageRates, KG_PER_LB, CM_PER_IN};
})();
