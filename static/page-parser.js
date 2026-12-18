(() => {
  const VERSION="1.1.9";
  if(globalThis.WalmartPage?.version===VERSION)return;
  const HOSTS=["business.walmart.com","www.walmart.com"];
  const number=v=>{if(v==null||v==="")return null;const n=Number(String(v).replace(/[^\d.\-]/g,""));return Number.isFinite(n)&&n>=0?n:null;};
  function orderLimit(value) {
    const limit = typeof value === "string" && /^\d+$/.test(value) ? Number(value) : value;
    return Number.isInteger(limit) && limit >= 0 && limit <= 2147483647 ? limit : null;
  }
  const item=v=>{v=String(v||"");if(!/^\d{1,20}$/.test(v))throw Error("网页返回了无效 Item ID。");return v;};
  const hash=async text=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(text)))).map(n=>n.toString(16).padStart(2,"0")).join("");
  function row(p,host){const pi=p.priceInfo||{},rating=p.rating||{};let price=number(pi.currentPrice?.price)??number(p.price);if(price==null)for(const line of pi.priceDetails?.priceLines||[])if(["DISCOUNTED_PRICE","CURRENT_PRICE","PRICE"].includes(line.lineType)){const v=(line.values||[]).find(v=>v.key==="PRICE");if(v){price=number(v.value);break;}}price??=number(pi.linePrice||pi.itemPrice);const iid=item(p.usItemId);let image=p.imageInfo?.thumbnailUrl||p.image||p.imageInfo?.allImages?.[0]?.url||null;if(typeof image!=="string")image=null;return {item_id:iid,name:String(p.name||iid).slice(0,5000),image,url:`https://${host}/ip/${iid}`,brand:p.brand||null,price,rating:number(p.averageRating??rating.averageRating),rating_count:number(p.numberOfReviews??rating.numberOfReviews),review_count:null,order_limit:orderLimit(p.orderLimit),sponsored:Boolean(p.isSponsoredFlag||p.isSponsored),metric_source:"search",price_source:"search"};}
  function dateISO(value){
    const s=String(value||"").trim();let match=s.match(/^(\d{4})-(\d{2})-(\d{2})(?:$|[T\s])/),y,m,d;
    if(match)[y,m,d]=match.slice(1).map(Number);
    else if(match=s.match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/))[m,d,y]=match.slice(1).map(Number);
    else if(match=s.match(/^(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+(\d{1,2}),?\s+(\d{4})$/i)){m=["jan","feb","mar","apr","may","jun","jul","aug","sep","oct","nov","dec"].indexOf(match[1].slice(0,3).toLowerCase())+1;d=Number(match[2]);y=Number(match[3]);}
    else return null;
    const date=new Date(Date.UTC(y,m-1,d));return y>=1900&&y<=2100&&date.getUTCFullYear()===y&&date.getUTCMonth()===m-1&&date.getUTCDate()===d?`${y}-${String(m).padStart(2,"0")}-${String(d).padStart(2,"0")}`:null;
  }
  const cleanWord=value=>typeof value==="string"?value.normalize("NFKC").replace(/\s+/g," ").trim():"";
  const sameWord=(a,b)=>cleanWord(a).toLocaleLowerCase()===cleanWord(b).toLocaleLowerCase();
  const firstWord=(...values)=>values.map(cleanWord).find(Boolean)||"";
  function observedPostalCode(doc) {
    const header=doc.querySelector("header")?.textContent||"";
    const match=header.slice(0,5000).match(/[A-Za-z .'-]+,\s*(\d{5})\b/)||
      (doc.body?.textContent||"").match(/Ships to.{0,80}?\b(\d{5})\b/);
    return match?.[1]||null;
  }
  function productPostalCode(doc,product) {
    const addresses=doc.querySelectorAll('[data-testid="ip-fulfillment-container-div"] [data-seo-id="fulfillment-info"], button[aria-label*="Change shipping address" i]');
    const shipping=new Set([...addresses].flatMap(el=>[el.getAttribute("aria-label"),el.textContent])
      .map(value=>value?.match(/\b(\d{5})(?:-\d{4})?\b/)?.[1]).filter(Boolean));
    if(shipping.size>1)throw Error("商品页显示了多个配送邮编，请刷新商品页后重试。");
    const visible=shipping.values().next().value;
    const embedded=String(product.postalAddress?.postalCode||"").trim().match(/^(\d{5})(?:-\d{4})?$/)?.[1];
    if(visible&&embedded&&visible!==embedded){
      throw Error(`商品页显示配送邮编 ${visible}，商品数据仍是 ${embedded}。请刷新商品页后重试。`);
    }
    return visible||embedded||observedPostalCode(doc);
  }
  const pageNumber=value=>/^\d+$/.test(String(value??""))&&Number(value)>0?Number(value):null;
  function liveSearch(doc,url){
    const headings=[...doc.querySelectorAll('h1,h2,[data-testid="result-header"],[data-testid="search-results-header"]')];
    let keyword="";
    for(const heading of headings){const text=cleanWord(heading.textContent),match=text.match(/(?:results?|search results?)\s+for\s+["“”]([^"“”]+)["“”]/i);if(match){keyword=cleanWord(match[1]);break;}}
    const active=[...doc.querySelectorAll('[aria-current="page"]')].map(el=>pageNumber(el.textContent.trim())||pageNumber(el.getAttribute("aria-label")?.match(/\bpage\s+(\d+)\b/i)?.[1])).filter(Boolean);
    if(new Set(active).size>1)throw Error("页面分页仍在更新，请等待商品刷新后重试。");
    const sortControls=[...doc.querySelectorAll('select[name="sort"],select[aria-label*="Sort"],button[aria-label*="Sort"],[data-testid="sort-by-dropdown"],button')];
    let sort=null;
    for(const el of sortControls){const text=cleanWord([el.getAttribute("aria-label"),el.textContent].join(" "));if(el.tagName!=="SELECT"&&!/sort\s*(?:by|:)/i.test(text))continue;const value=el.tagName==="SELECT"?el.value:text;if(/best[_\s-]*seller/i.test(value))sort="best_seller";else if(/best[_\s-]*match|relevance|recommended/i.test(value))sort="best_match";if(sort)break;}
    const links=[...doc.querySelectorAll('a[href]')].flatMap(el=>{try{const link=new URL(el.getAttribute("href"),url);return link.pathname==="/search"&&link.origin===url.origin&&sameWord(link.searchParams.get("q"),url.searchParams.get("q"))?[pageNumber(link.searchParams.get("page"))]:[];}catch{return [];}}).filter(Boolean);
    return {keyword,page:active[0]||null,sort,max_page:Math.max(0,...links)};
  }
  function searchContext(doc,url,props,root,search){
    const vars=props.initialSearchQueryVariables||{},pag=search?.paginationV2?.pageProperties||{},query=root.query||{};
    const requested={keyword:(url.searchParams.get("q")||"").trim(),page:pageNumber(url.searchParams.get("page")||1),sort:url.searchParams.get("sort")||"best_match"};
    if(!requested.keyword||!requested.page||!["best_seller","best_match"].includes(requested.sort))throw Error("无法确认地址中的搜索关键词、页码或排序。");
    // Result pagination describes the returned data; initial variables can remain from the first navigation.
    const embedded={keyword:firstWord(pag.query,pag.q,vars.query,query.q),page:pageNumber(pag.page)||pageNumber(vars.page)||pageNumber(query.page)||1,sort:firstWord(pag.sort,vars.sort,query.sort)||"best_match"};
    const live=liveSearch(doc,url);
    if(live.keyword&&!sameWord(live.keyword,requested.keyword))throw Error(`页面仍显示“${live.keyword}”，当前地址搜索“${requested.keyword}”。请等待搜索结果刷新后重试。`);
    if(live.page&&live.page!==requested.page)throw Error(`页面仍显示第 ${live.page} 页，当前地址为第 ${requested.page} 页。请等待商品刷新后重试。`);
    if(live.sort&&live.sort!==requested.sort)throw Error("页面排序尚未与地址同步，请等待排序刷新后重试。");
    const stale=Boolean(embedded.keyword&&!sameWord(embedded.keyword,requested.keyword)||embedded.page!==requested.page||embedded.sort!==requested.sort);
    if(stale&&(!live.keyword||embedded.page!==requested.page&&!live.page||embedded.sort!==requested.sort&&!live.sort))throw Error(`搜索页面尚未同步：当前地址为“${requested.keyword}”第 ${requested.page} 页，页面原始信息为“${embedded.keyword||"未知"}”第 ${embedded.page} 页。请等待结果刷新后重试。`);
    return {...requested,stale,live};
  }
  const primarySelector='[data-testid="item-stack"],[data-testid="search-results-grid"],[data-automation-id="search-result-grid"]';
  const brandMarker=/(?:^|[-_\s])(?:sba|sponsored[-_\s]*brands?|brand[-_\s]*(?:shop|box|banner|showcase|ads?))(?:$|[-_\s])/i;
  const moduleMarker=element=>["id","data-testid","data-automation-id","data-module-type","aria-label"].map(name=>element.getAttribute(name)||"").join(" ").replace(/([a-z])([A-Z])/g,"$1-$2");
  function searchScope(doc){
    const heading=[...doc.querySelectorAll('h1,h2,[data-testid="result-header"],[data-testid="search-results-header"]')].find(el=>/(?:results?|search results?)\s+for\s+["“”]/i.test(cleanWord(el.textContent)));
    const brands=new Set();
    for(const label of doc.querySelectorAll('p,span,small,div,section,aside,[aria-label]')){
      const text=label.getAttribute("aria-label")||cleanWord(label.textContent);
      if(text.length>200||label.querySelector('[data-item-id]'))continue;
      if(!/^sponsored\s+by\b/i.test(text)||label.closest('[data-item-id]'))continue;
      // Associate the label with its nearest product-containing module, never the whole page.
      let module=label;
      while(module&&!module.querySelector('[data-item-id]'))module=module.parentElement;
      if(module&&!module.matches('main,body,html')&&(!heading||!module.contains(heading)))brands.add(module);
    }
    const primary=[...doc.querySelectorAll(primarySelector)].filter(root=>(!heading||root.contains(heading)||(heading.compareDocumentPosition(root)&4))&&![...brands].some(module=>module.contains(root)));
    return {heading,primary,brands};
  }
  function outsideResults(card,scope){
    if(card.closest('[aria-roledescription="carousel"],[data-testid*="carousel"],[data-testid="secondary-stack"]'))return true;
    for(let parent=card.parentElement;parent;parent=parent.parentElement){
      if(scope.brands.has(parent)||brandMarker.test(moduleMarker(parent)))return true;
      if(parent.matches('main,body,html'))break;
    }
    if(scope.heading&&!(scope.heading.compareDocumentPosition(card)&4))return true;
    return scope.primary.length>0&&!scope.primary.some(root=>root.contains(card));
  }
  function displayedPrice(element){
    const price=element.cloneNode(true);
    price.querySelectorAll('s,del,[data-testid="previous-price"],[data-testid="was-price"]').forEach(node=>node.remove());
    const money=value=>{const text=String(value||"").trim(),match=text.match(/\$\s*([\d,]+(?:\.\d{1,2})?)(?![\d.])/);return match?number(match[1]):/^[\d,]+(?:\.\d{1,2})?$/.test(text)?number(text):null;};
    for(const node of [price,...price.querySelectorAll('[itemprop="price"][content],[aria-label]')]){
      for(const value of [node.getAttribute("content"),node.getAttribute("aria-label")]){
        const amount=money(value);if(amount!==null)return amount;
      }
    }
    // Walmart can render dollars and cents in separate elements without a decimal text node.
    const walker=element.ownerDocument.createTreeWalker(price,4),parts=[];
    while(walker.nextNode()){const part=walker.currentNode.textContent.trim();if(part)parts.push(part);}
    for(let index=0;index<parts.length-1;index++){
      const dollars=parts[index].match(/(?:^|\$\s*)(\d[\d,]*)$/),cents=parts[index+1].match(/^(\d{2})$/);
      if(dollars&&cents&&(parts.slice(0,index+1).join(" ").includes("$")||/^\d[\d,]*$/.test(parts[index])))return number(dollars[1])+Number(cents[1])/100;
    }
    return money(price.textContent);
  }
  function searchCards(doc,host,catalog,stackIds,stale){
    const scope=searchScope(doc);
    const rows=[];
    for(const card of doc.querySelectorAll('[data-item-id]')){
      if(card.parentElement?.closest('[data-item-id]')||outsideResults(card,scope))continue;
      const anchor=[...card.querySelectorAll('a[href]')].find(a=>/\/ip\/(?:[^/?]+\/)?\d+(?:[/?]|$)/.test(a.getAttribute("href"))),extra=anchor?.getAttribute("data-dca-extras")||"",stack=extra.match(/itemStacks\[(\d+)\]/);
      const iid=[card.getAttribute("data-dca-id"),anchor?.getAttribute("href")?.match(/\/ip\/(?:[^/?]+\/)?(\d+)(?:[/?]|$)/)?.[1],card.getAttribute("data-item-id")].find(v=>/^\d{1,20}$/.test(v||""));
      if(!iid||!anchor||stack&&!stackIds.has(Number(stack[1])))continue;
      if(!stale&&!catalog.has(iid))continue;
      const old=!stale?catalog.get(iid):null,title=card.querySelector('[data-automation-id="product-title"],[data-testid="product-title"],[data-testid="productTitle"]');
      const name=cleanWord(title?.textContent)||old?.name||cleanWord(anchor.getAttribute("aria-label"))||cleanWord(card.querySelector("img")?.getAttribute("alt"))||cleanWord(anchor.textContent)||iid;
      const parsed=old?row(old,host):{item_id:iid,name,image:null,url:`https://${host}/ip/${iid}`,brand:null,price:null,rating:null,rating_count:null,review_count:null,sponsored:false,metric_source:"search",price_source:"search"};
      parsed.name=name;parsed.image=card.querySelector("img")?.getAttribute("src")||parsed.image;
      const price=card.querySelector('[itemprop="price"],[data-testid="current-price"],[data-automation-id="product-price"],[data-testid="price-wrap"]');
      if(price){const value=displayedPrice(price);if(value!==null)parsed.price=value;}
      const rating=card.querySelector('[aria-label*="out of 5"]')?.getAttribute("aria-label")?.match(/([\d.]+)\s*(?:out of 5)/i);if(rating)parsed.rating=number(rating[1]);
      const count=card.querySelector('[data-testid="reviews-count"],[data-automation-id="product-review-count"]');if(count)parsed.rating_count=number(count.textContent);
      parsed.sponsored||=/\bSponsored\b/i.test(card.textContent)||[...card.querySelectorAll('span,p,[data-testid*="sponsored"]')].some(label=>/^Sponsored$/i.test(cleanWord(label.textContent)));rows.push(parsed);
    }
    return rows;
  }
  const publicId=value=>/^\d{1,20}$/.test(String(value??""))?String(value):null;
  const addressItem=url=>url.pathname.match(/^\/(?:ip|reviews\/product)\/(?:[^/]+\/)?(\d+)\/?$/)?.[1]||null;
  function sameSiteItem(href,url){
    if(!href)return null;
    try{const link=new URL(href,url);return link.origin===url.origin?addressItem(link):null;}
    catch{return null;}
  }
  function reviewIdentity(doc,url,root,data){
    const expected=addressItem(url);if(!expected)throw Error("当前不是支持的商品或评论页。");
    const raw=data.product||{},query=root.query||{},reviews=data.reviews||{},kind=url.pathname.startsWith("/reviews/product/")?"reviews":"product";
    const declared=[raw.usItemId,raw.itemId,reviews.usItemId,reviews.itemId].map(publicId).filter(Boolean);
    const routed=[query.id,query.itemId,query.usItemId,query.productId].map(publicId).filter(Boolean);
    const productIds=[raw.canonicalUrl,raw.productPageUrl].map(href=>sameSiteItem(href,url)).filter(Boolean);
    const identities=[...declared,...routed,...productIds];
    const mismatch="网页 Item ID 与地址不同，未保存其他商品的评论。";
    if(identities.some(id=>id!==expected))throw Error(mismatch);
    const seoIds=[doc.querySelector('link[rel="canonical"]')?.getAttribute("href"),doc.querySelector('meta[property="og:url"]')?.content]
      .map(href=>sameSiteItem(href,url)).filter(Boolean);
    const reviewRoute=kind==="reviews"&&String(root.page||"").startsWith("/reviews/product/")&&Array.isArray(reviews.customerReviews);
    const sharedVariants=seoIds.some(id=>id!==expected);
    // Walmart can canonicalize a review page to a sibling variant for indexing.
    // A different SEO ID is safe only when the route and the product data both identify this item.
    const productMatches=productIds.includes(expected)||[raw.usItemId,raw.itemId].some(id=>publicId(id)===expected);
    if(sharedVariants&&!(reviewRoute&&routed.includes(expected)&&productMatches))throw Error(mismatch);
    // Review responses may contain only an internal product UUID, not a public usItemId.
    const identified=identities.includes(expected)||seoIds.includes(expected)||[raw.id,raw.productId].some(i=>publicId(i)===expected)||reviewRoute;
    if(!identified)throw Error("页面缺少可核对的商品标识，请等待页面加载完成后重试。");
    return {expected,raw,reviews,kind,sharedVariants};
  }
  async function visibleReviewDates(doc){
    const dates=[];
    for(const content of doc.querySelectorAll('[data-testid="enhanced-review-content"]')){
      let card=content.parentElement,found=null;
      for(let i=0;i<6&&card;i++,card=card.parentElement){
        if(card.querySelectorAll('[data-testid="enhanced-review-content"]').length>1)break;
        for(const el of card.querySelectorAll('time,[itemprop="datePublished"],[data-testid="review-date"],[data-automation-id="review-date"],span,p,div')){
          if(content.contains(el))continue;
          if(el.childElementCount&&!el.matches('time,[itemprop="datePublished"],[data-testid="review-date"],[data-automation-id="review-date"]'))continue;
          const date=dateISO(el.getAttribute("datetime")||el.getAttribute("content")||el.textContent);if(date){found=date;break;}
        }
        if(found)break;
      }
      if(!found||!card)continue;
      const explicit=card.getAttribute("data-review-id")||card.querySelector('[data-review-id]')?.getAttribute("data-review-id");
      dates.push({key:explicit||await hash(JSON.stringify([found,card.textContent.replace(/\s+/g," ").trim()])),date:found});
    }
    return dates;
  }
  async function reviewPage(doc,url,root,data,host){
    const {expected,raw,reviews,kind}=reviewIdentity(doc,url,root,data),product=row({...raw,usItemId:expected},host);
    if(!raw.name)product.name="";product.metric_source="product";product.price_source="product";
    if (kind !== "product") delete product.order_limit;
    product.review_count=number(reviews.reviewsWithTextCount);if(reviews.totalReviewCount!=null)product.rating_count=number(reviews.totalReviewCount);
    if(product.rating==null)product.rating=number(reviews.averageOverallRating);
    let dates=await Promise.all((Array.isArray(reviews.customerReviews)?reviews.customerReviews:[]).filter(r=>dateISO(r.reviewSubmissionTime)).map(async r=>({key:String(r.reviewId||await hash(JSON.stringify(r))),date:dateISO(r.reviewSubmissionTime)})));
    const visible=await visibleReviewDates(doc);if(visible.length)dates=visible;
    const pagination=reviews.pagination||{},indexed=Array.isArray(pagination.pages)?pagination.pages:[],active=doc.querySelector('[aria-current="page"]');
    const current=pageNumber(active?.textContent?.trim())||pageNumber(active?.getAttribute("aria-label")?.match(/\bpage\s+(\d+)\b/i)?.[1]);
    const requested=pageNumber(url.searchParams.get("page")||1),embedded=pageNumber(indexed.find(p=>p.active)?.num)||pageNumber(root.query?.page);
    const page=current||embedded||requested;if(!page||kind==="reviews"&&page!==requested)throw Error("评论页码与请求不同。");
    const nums=[];
    const addLink=href=>{if(!href)return;try{const link=new URL(href,url);if(link.origin===url.origin&&link.pathname===`/reviews/product/${expected}`){const n=pageNumber(link.searchParams.get("page")||1);if(n)nums.push(n);}}catch{}};
    for(const a of doc.querySelectorAll('a[href]'))addLink(a.getAttribute("href"));
    for(const entry of [pagination.next,pagination.last])addLink(typeof entry==="string"?entry:entry?.url);
    for(const n of doc.querySelectorAll('nav button,[aria-label*="pagination" i] button,[data-testid*="pagination"] button')){const value=pageNumber(n.textContent.trim());if(value)nums.push(value);}
    const known=[...nums,...indexed.map(p=>pageNumber(p.num)),pageNumber(pagination.totalPages),pageNumber(pagination.maxPage)].filter(Boolean),max_page=Math.max(page,...known);
    if(kind==="reviews"&&!Object.keys(pagination).length&&!known.length&&!String(root.page||"").startsWith("/reviews"))throw Error("评论请求返回商品页，无法确认完整评论。");
    if(kind==="reviews"&&product.review_count&&(!dates.length||max_page===1&&product.review_count>dates.length))throw Error("文字评论日期或分页不完整，不能认定最早评论。");
    const zip_code=kind==="product"?productPostalCode(doc,raw):observedPostalCode(doc);
    return {kind,site_host:host,zip_code,row:product,dates,page,max_page,complete:kind==="reviews"&&max_page===1&&product.review_count!=null&&product.review_count<=dates.length,pages:kind==="reviews"?1:0};
  }
  function vocPage(doc,url,root,data,mode){
    const {raw,reviews,kind,sharedVariants}=reviewIdentity(doc,url,root,data);
    if(mode!==`voc-${kind}`)throw Error("当前页面类型与 VOC 任务不同。");
    const pick=(object,keys)=>Object.fromEntries(keys.filter(key=>object?.[key]!=null).map(key=>[key,object[key]]));
    const product=pick(raw,["usItemId","name","brand","shortDescription","priceInfo","availabilityStatus","averageRating","numberOfReviews","imageInfo","sellerDisplayName","sellerName"]);
    const idml=pick(data.idml,["shortDescription","longDescription","productHighlights","specifications"]);
    if(kind==="product")return {product,idml};
    if(!Array.isArray(reviews.customerReviews))throw Error("页面尚未返回结构化评论。");
    const pages=Array.isArray(reviews.pagination?.pages)?reviews.pagination.pages:[];
    const requested=pageNumber(url.searchParams.get("page")||1);
    const active=doc.querySelector('[aria-current="page"]');
    const observed=pageNumber(active?.textContent?.trim())||pageNumber(pages.find(p=>p.active)?.num)||pageNumber(root.query?.page)||requested;
    if(!requested||observed!==requested)throw Error("评论页码与请求不同。");
    const fields=["pagination","reviewsWithTextCount","totalReviewCount","averageOverallRating","activeSort",
      "ratingValueOneCount","ratingValueTwoCount","ratingValueThreeCount","ratingValueFourCount","ratingValueFiveCount"];
    const customerReviews=reviews.customerReviews.filter(review=>review&&typeof review==="object").map(review=>pick(review,
      ["reviewId","reviewTitle","reviewText","rating","reviewSubmissionTime","userNickname","badges","media","photos","positiveFeedback","features","itemId","verified","has_media"]));
    return {product,idml,observed_page:observed,shared_variant_reviews:sharedVariants,reviews:{...pick(reviews,fields),customerReviews}};
  }
  async function parse(doc,address,mode=""){const url=new URL(address);if(url.protocol!=="https:"||!HOSTS.includes(url.hostname))throw Error("只支持 Walmart 商业站及消费者站。");const script=doc.querySelector("script#__NEXT_DATA__");if(/^\/blocked(?:\/|$)/i.test(url.pathname)||doc.getElementById("px-captcha")||/robot or human|access denied/i.test(doc.title)||(!script&&/verify you are|press.{0,30}hold|captcha/i.test((doc.body?.innerText||doc.body?.textContent||"").slice(0,8000))))throw Error("Walmart 要求验证。请在原标签页完成网站操作，页面正常后会自动继续。");if(!script)throw Error("页面尚未返回商品数据；等待页面加载后重新读取。");let root,props,data;try{root=JSON.parse(script.textContent);props=root.props.pageProps;const initial=props.initialData;data=initial.data||initial;}catch{throw Error("网页嵌入数据结构已变化。");}
    if(mode==="voc-product"||mode==="voc-reviews")return vocPage(doc,url,root,data,mode);
    const host=url.hostname,search=data.searchResult||data.search?.searchResult;
    if(url.pathname==="/search"){
      if(!search||!Array.isArray(search.itemStacks))throw Error("搜索页缺少主结果数据，不能视为零结果。");
      const context=searchContext(doc,url,props,root,search),{keyword,page,sort,stale,live}=context;
      const catalog=new Map(),primary=[],stackIds=new Set();
      for(const [index,stack] of search.itemStacks.entries()){
        const marker=[stack.type,stack.subType,stack.meta?.type,stack.meta?.subType].filter(Boolean).join(" ");
        if((stack.layoutEnum||stack.meta?.layoutEnum)!=="GRID"||stack.meta?.subType==="SECONDARY_STACK"||brandMarker.test(marker))continue;
        stackIds.add(index);
        for(const product of stack.items||[])if(product&&/^\d{1,20}$/.test(String(product.usItemId||""))){catalog.set(String(product.usItemId),product);primary.push(product);}
      }
      let rows=searchCards(doc,host,catalog,stackIds,stale);
      if(stale&&!rows.length)throw Error("已切换搜索条件，但尚未读到当前商品卡片。请等待结果加载完成后重试。");
      if(!rows.length&&doc.querySelector('[data-item-id]'))throw Error("尚未读到主结果区商品；品牌广告和推荐板块不计入排名，请等待主结果加载完成后重试。");
      if(!rows.length)rows=primary.map(p=>row(p,host));
      if(!rows.length&&Number(search.aggregatedCount)>0)throw Error("页面声明有商品，但无法识别主结果，未保存排名。");
      if(rows.length>300)throw Error("单页产品数量异常。");
      const knownMax=Math.max(live.max_page,stale?0:Number(search.paginationV2?.maxPage)||0),max_page=Math.max(page,knownMax||(rows.length?3:1));
      rows.forEach((r,index)=>Object.assign(r,{page,position:index+1}));
      return {kind:"search",site_host:host,keyword,page,sort,max_page,zip_code:observedPostalCode(doc),rows,fingerprint:await hash(JSON.stringify(rows.map(r=>r.item_id)))};
    }
    return reviewPage(doc,url,root,data,host);
  }
  globalThis.WalmartPage={parse,hash,version:VERSION};
})();
