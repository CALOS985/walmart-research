"use strict";
let csrfToken="";
globalThis.serverReady=fetch("/api/auth/me",{credentials:"same-origin"}).then(async response=>{
  globalThis.accountPrivacy?.guardResponse(response);
  if(!response.ok){globalThis.accountPrivacy.expired();throw Error("请重新登录");}
  const data=await response.json();csrfToken=data.csrf;globalThis.serverUser=data.user;return data.user;
});
globalThis.browserPrefs={async get(keys){await serverReady;const out={};for(const key of Array.isArray(keys)?keys:[keys]){try{out[key]=JSON.parse(sessionStorage.getItem(serverUser.id+":"+key));}catch{}}return out;},async set(data){await serverReady;for(const [key,value] of Object.entries(data))sessionStorage.setItem(serverUser.id+":"+key,JSON.stringify(value));}};
globalThis.extensionAPI=async(path,payload)=>{
  await serverReady;
  if(globalThis.serverSignedOut)throw Error("登录状态已改变，请重新登录。");
  const collectsKeywords = payload!==undefined&&(["/api/search","/api/collect"].includes(path)||
    path==="/api/collect/batch"&&["resume","retry"].includes(payload?.action));
  const fillsInventory = payload!==undefined&&path==="/api/inventory/refresh";
  if(collectsKeywords||fillsInventory)await globalThis.browserCollector?.requireForQuery(fillsInventory?"inventory":"keywords");
  if(path==="/api/keywords/import")payload={words:await keywordFile(payload)};
  if(path==="/api/pages/import")payload={pages:await pageFiles(payload.files),collected_at:payload.collected_at};
  const body=payload===undefined?undefined:JSON.stringify(payload);
  if(body&&new TextEncoder().encode(body).length>20000000)throw Error("提交超过 20 MB，请分批导入。");
  const signal=path.startsWith("/api/browser/")?AbortSignal.timeout(15000):undefined;
  const response=await fetch(path,{method:body===undefined?"GET":"POST",credentials:"same-origin",cache:"no-store",headers:body?{"Content-Type":"application/json","X-CSRF-Token":csrfToken}:{},body,signal});
  globalThis.accountPrivacy?.guardResponse(response);
  if(path==="/api/agent/stream"&&response.ok){
    if(globalThis.serverSignedOut)throw Error("登录状态已改变，请重新登录。");
    if(!response.body||!response.headers.get("content-type")?.includes("application/x-ndjson"))
      throw Error("当前连接无法接收流式回答，请刷新对话后检查。");
    return response.body;
  }
  const result=response.headers.get("content-type")?.includes("application/json")?await response.json():await response.text();
  if(globalThis.serverSignedOut)throw Error("登录状态已改变，请重新登录。");
  if(!response.ok){if(response.status===401||response.status===403&&!path.startsWith("/api/admin/")){globalThis.accountPrivacy.expired();}throw Object.assign(Error(result.detail||"请求失败，请稍后重试"),{status:response.status});}
  if(["/api/auth/logout","/api/auth/password"].includes(path))globalThis.accountPrivacy?.notify();
  if(collectsKeywords||fillsInventory)globalThis.browserCollector?.wake();
  return result;
};
globalThis.extensionDownload=(name,data,type)=>{const blob=new Blob([typeof data==="string"?data:JSON.stringify(data,null,2)],{type}),url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);};
function bytes(value){const raw=atob(value),data=new Uint8Array(raw.length);for(let i=0;i<raw.length;i++)data[i]=raw.charCodeAt(i);return data;}
function text(data){try{return new TextDecoder("utf-8",{fatal:true}).decode(data);}catch{return new TextDecoder("gb18030").decode(data);}}
function csvRows(source,delimiter=","){const rows=[];let row=[],cell="",quoted=false;for(let i=0;i<source.length;i++){const c=source[i];if(c==='"'){if(quoted&&source[i+1]==='"'){cell+='"';i++;}else quoted=!quoted;}else if(!quoted&&c===delimiter){row.push(cell);cell="";}else if(!quoted&&/[\r\n]/.test(c)){if(c==="\r"&&source[i+1]==="\n")i++;row.push(cell);rows.push(row);row=[];cell="";}else cell+=c;}if(cell||row.length){row.push(cell);rows.push(row);}if(quoted)throw Error("CSV 引号未闭合。");return rows;}
async function unzip(data,htmlOnly=false){return new Promise((resolve,reject)=>{const files=[],pending=[];let count=0,total=0,done=false;const zip=new fflate.Unzip(file=>{if(htmlOnly&&!/\.html?$/i.test(file.name))return;if(++count>100||(file.originalSize||0)>40000000){reject(Error("压缩包文件过多或超过 40 MB。"));done=true;return;}const chunks=[];pending.push(new Promise((yes,no)=>{file.ondata=(error,chunk,final)=>{if(done)return;if(error){done=true;no(error);reject(error);return;}total+=chunk.length;if(total>40000000){done=true;file.terminate();const e=Error("压缩包解压内容超过 40 MB。");no(e);reject(e);return;}chunks.push(chunk);if(final){const out=new Uint8Array(chunks.reduce((n,c)=>n+c.length,0));let offset=0;for(const c of chunks){out.set(c,offset);offset+=c.length;}files.push({name:file.name,data:out});yes();}};file.start();}));});zip.register(fflate.UnzipInflate);try{zip.push(data,true);Promise.all(pending).then(()=>{if(!done)resolve(files);},reject);}catch(error){reject(error);}});}
async function keywordFile(payload){const data=bytes(payload.content);if(data.length>10000000)throw Error("关键词表格不能超过 10 MB。");const ext=payload.filename.split(".").pop().toLowerCase();let rows;if(ext==="xlsx"){await unzip(data);const workbook=XLSX.read(data,{type:"array",sheetRows:1002});rows=XLSX.utils.sheet_to_json(workbook.Sheets[workbook.SheetNames[0]],{header:1,raw:true,blankrows:false});}else if(["csv","tsv","txt"].includes(ext))rows=csvRows(text(data).replace(/^\ufeff/,""),ext==="tsv"?"\t":",");else throw Error("支持 XLSX、CSV、TSV、TXT；XLS 请另存为 XLSX。");if(!rows.length)throw Error("表格为空。");const headers=["keyword","keywords","关键词","搜索关键词","关键词名称"],first=rows[0].map(v=>String(v??"").trim().toLowerCase()),found=first.findIndex(v=>headers.includes(v)),column=Math.max(0,found);return rows.slice(found>=0?1:0).map(r=>String(r[column]??"").trim()).filter(Boolean);}
async function pageFiles(uploads){if(!Array.isArray(uploads)||uploads.length>20)throw Error("一次最多导入 20 个文件。");const pages=[];let total=0;for(const upload of uploads){const data=bytes(upload.content);total+=data.length;if(total>65000000)throw Error("文件合计不能超过 65 MB。");const files=/\.zip$/i.test(upload.filename)?await unzip(data,true):[{name:upload.filename,data}];for(const file of files){if(!/\.html?$/i.test(file.name))continue;const doc=new DOMParser().parseFromString(text(file.data),"text/html");if(!doc.querySelector("script#__NEXT_DATA__"))continue;const hint=doc.querySelector('meta[property="og:url"]')?.content||doc.querySelector('link[rel="canonical"]')?.getAttribute("href");let root;try{root=JSON.parse(doc.querySelector("script#__NEXT_DATA__").textContent);}catch{continue;}const props=root.props?.pageProps||{},initial=props.initialData?.data||props.initialData||{},vars=props.initialSearchQueryVariables||{},q=root.query||{};let host="www.walmart.com";try{const h=new URL(hint).hostname;if(["www.walmart.com","business.walmart.com"].includes(h))host=h;}catch{}
      let address;if(initial.searchResult||initial.search?.searchResult){const pag=(initial.searchResult||initial.search.searchResult).paginationV2?.pageProperties||{};address=`https://${host}/search?`+new URLSearchParams({q:vars.query||pag.query||q.q||"",sort:vars.sort||pag.sort||q.sort||"best_match",page:vars.page||pag.page||q.page||1});}else{
        const isReviews=String(root.page||"").startsWith("/reviews")||/^Customer reviews/i.test(doc.title)||Array.isArray(initial.reviews?.customerReviews),product=initial.product||{};
        let canonical=null;try{const link=new URL(hint);if(["www.walmart.com","business.walmart.com"].includes(link.hostname))canonical=link;}catch{}
        const iid=[product.usItemId,product.itemId,q.id,q.itemId,q.productId,canonical?.pathname.match(/^\/(?:ip|reviews\/product)\/(?:[^/]+\/)?(\d+)\/?$/)?.[1]].map(v=>String(v??"")).find(v=>/^\d{1,20}$/.test(v));
        if(!iid){if(isReviews)throw Error("保存的评论页缺少商品编号或原始网址，请从当前浏览器页面保存，或保留网页 canonical 地址后再导入。");continue;}
        const page=(initial.reviews?.pagination?.pages||[]).find(p=>p.active)?.num||q.page||canonical?.searchParams.get("page")||1;
        address=`https://${host}/${isReviews?"reviews/product":"ip"}/${iid}?page=${page}`;
      }pages.push(await WalmartPage.parse(doc,address));}}
  return pages;}
document.addEventListener("click",event=>{const anchor=event.target.closest('a[href^="/api/"]');if(!anchor||anchor.hasAttribute("data-native-download"))return;event.preventDefault();(async()=>{if(anchor.getAttribute("href")==="/api/template"){extensionDownload("keywords.csv","\ufeffkeyword\nsofa\nsectional sofa\n","text/csv;charset=utf-8");return;}const data=await extensionAPI(anchor.getAttribute("href"));extensionDownload("walmart-research.csv",data,"text/csv;charset=utf-8");})().catch(error=>{if(globalThis.toast)toast(error.message,true);else alert(error.message);});});
