"use strict";
const PORTAL="https://wmtnb.com", HOSTS=new Set(["business.walmart.com","www.walmart.com"]);
importScripts("local-schedule.js");
const reading=new Set(), IMAGE_HOSTS=new Set(["i5.walmart.com","i5.walmartimages.com"]);
let navigating=false;
const TOP_LIST=/^\/(?:shop\/deals(?:\/[A-Za-z0-9_-]+)*|shop\/top-100-baby|browse(?:\/[A-Za-z0-9_/-]+)?|search)\/?$/;
function permitted(value, mode){
  const u=new URL(value);
  if(u.protocol!=="https:"||!HOSTS.has(u.hostname)||u.port||u.username||u.password)throw Error("仅支持 Walmart 页面。");
  if(mode==="top100-list"){
    if(u.hostname!=="www.walmart.com"||!TOP_LIST.test(u.pathname))throw Error("仅支持 Walmart 消费者站榜单地址。");
    return u.href;
  }
  if(!(/^\/search\/?$/.test(u.pathname)||/^\/(ip|reviews\/product)\/\d{1,20}\/?$/.test(u.pathname)))throw Error("采集页面地址无效。");
  return u.href;
}
function collectorKey(sender,message){
  const slot=message.slot??0;
  if(!Number.isInteger(slot)||slot<0||slot>3)throw Error("采集标签页编号无效。");
  const keyword=message.mode==="keyword-parallel";
  if(Boolean(slot)!==(keyword||["top100-list","top100-detail"].includes(message.mode)))throw Error("采集模式无效。");
  return "collector:"+sender.tab.id+":"+message.client_id+(slot?":"+(keyword?"keyword":"")+slot:"");
}
const requestId=message=>message.run_id+":"+(message.mode==="keyword-parallel"?message.read_key:message.seq);
async function read(message,sender,checkOnly=false){
  const url=permitted(message.url,message.mode),key=collectorKey(sender,message);
  let entry=(await chrome.storage.session.get(key))[key]||{},tab;
  try{if(entry.tab_id)tab=await chrome.tabs.get(entry.tab_id);}catch{}
  if(!tab){
    if(checkOnly)return {status:"loading",message:"请点击「显示采集标签页」，打开原任务的 Walmart 页面。"};
    // Establish and persist the tab before its first navigation, so reload/reconnect
    // cannot lose the tab mapping while Walmart is loading.
    tab=await chrome.tabs.create({url:"about:blank",active:false,...(Number.isInteger(sender.tab.windowId)?{windowId:sender.tab.windowId}:{})});
    entry={tab_id:tab.id,run_id:message.run_id};
    await chrome.storage.session.set({[key]:entry});
    return {status:"loading",waiting:true};
  }
  const requestKey=requestId(message);
  if(entry.request!==requestKey){
    if(checkOnly)return {status:"loading",message:"请显示并检查当前任务的采集标签页。"};
    if(navigating)return {status:"loading",waiting:true,message:"等待其他采集页跳转"};
    navigating=true;
    try{
      const last=(await chrome.storage.session.get("last-navigation"))["last-navigation"]||0;
      if(Date.now()-last<Math.max(2,Number(message.delay_seconds)||2)*1000)return {status:"loading",waiting:true,message:"等待请求间隔"};
      await chrome.storage.session.set({"last-navigation":Date.now()});
      await chrome.tabs.update(tab.id,{url});
      entry.request=requestKey;
      entry.run_id=message.run_id;
      await chrome.storage.session.set({[key]:entry});
      return {status:"loading"};
    }finally{navigating=false;}
  }
  if(tab.pendingUrl&&tab.pendingUrl!==tab.url)return {status:"loading"};
  if(!tab.url||tab.url==="about:blank")return {status:"loading"};
  try{
    const top100=message.mode?.startsWith("top100-");
    await chrome.scripting.executeScript({target:{tabId:tab.id},injectImmediately:true,files:[top100?"top100-parser.js":"page-parser.js"]});
    const results=await chrome.scripting.executeScript({target:{tabId:tab.id},injectImmediately:true,args:[message.mode||""],func:async mode=>{
      const url=location.href;
      if(document.readyState==="loading")return {status:"loading"};
      try{
        const data=mode.startsWith("top100-")?WalmartTop100.parse(document,url,mode):await WalmartPage.parse(document,url,mode);
        if(location.href!==url)return {status:"loading",message:"页面正在切换"};
        return {status:"ready",data,url};
      }catch(e){
        const message=String(e?.message||e).slice(0,500);
        const blocked=/验证|人机|robot|captcha|press.{0,20}hold|access denied|verify.{0,25}human/i.test(message);
        return {status:blocked?"blocked":"loading",message};
      }
    }});
    return results[0]?.result||{status:"loading"};
  }catch(e){return {status:"loading",message:String(e?.message||e).slice(0,300)};}
}
async function readImage(value){
  const url=new URL(value);
  if(url.protocol!=="https:"||!IMAGE_HOSTS.has(url.hostname)||url.port||url.username||url.password||url.href.length>2000)throw Error("仅支持 Walmart 商品主图。");
  const response=await fetch(url.href,{credentials:"omit",redirect:"error",signal:AbortSignal.timeout(15000)});
  const mime=response.headers.get("content-type")?.split(";")[0];
  if(!response.ok||!/^image\/(?:jpeg|png|webp|avif|gif)$/i.test(mime||"")||!response.body)throw Error("主图无法下载。");
  const reader=response.body.getReader(),chunks=[];
  let size=0;
  for(;;){
    const {done,value}=await reader.read();
    if(done)break;
    size+=value.byteLength;
    if(size>5_000_000){await reader.cancel();throw Error("主图超过 5 MB。");}
    const parts=[];
    for(let offset=0;offset<value.length;offset+=16384)parts.push(String.fromCharCode(...value.subarray(offset,offset+16384)));
    chunks.push(parts.join(""));
  }
  return {mime,base64:btoa(chunks.join(""))};
}
async function closePool(sender,message,mode){
  const keepSlot=mode==="keyword-parallel"?message.keep_slot:null;
  const keys=[1,2,3].filter(slot=>slot!==keepSlot).map(slot=>collectorKey(sender,{...message,slot,mode}));
  const entries=await chrome.storage.session.get(keys);
  for(const key of keys){
    if(!entries[key]||entries[key].run_id!==message.run_id)continue;
    try{await chrome.tabs.remove(entries[key].tab_id);}catch{}
    await chrome.storage.session.remove(key);
  }
  return {closed:true};
}
async function dispatch(message,sender){
  if(!sender.tab?.id||new URL(sender.url).origin!==PORTAL)throw Error("请从下载此助手的调研工作台操作。");
  if(message.type==="PING")return {version:chrome.runtime.getManifest().version};
  if(!/^[a-zA-Z0-9_-]{16,80}$/.test(message.client_id||""))throw Error("看板连接无效，请刷新网页。");
  if(typeof message.type==="string"&&message.type.startsWith("LOCAL_"))return localSchedule.dispatch(message,sender);
  if(message.type==="TOP100_IMAGE")return readImage(message.url);
  if(message.type==="TOP100_CLOSE")return closePool(sender,message,"top100-list");
  if(message.type==="KEYWORD_CLOSE")return closePool(sender,message,"keyword-parallel");
  if(message.mode==="keyword-parallel"&&!/^(search|product|reviews):\d{1,4}:\d{1,4}$/.test(message.read_key||"")){
    throw Error("采集页标识无效。");
  }
  const key=collectorKey(sender,message);
  if(message.type==="SHOW"){
    let entry=(await chrome.storage.session.get(key))[key]||{},tab;
    try{if(entry.tab_id)tab=await chrome.tabs.get(entry.tab_id);}catch{}
    const url=message.url?permitted(message.url,message.mode):null,requestKey=requestId(message);
    if(!tab){
      if(!url)throw Error("还没有采集标签页，请先搜索关键词。");
      tab=await chrome.tabs.create({url,active:true});entry={tab_id:tab.id,request:requestKey,run_id:message.run_id};
    }else{
      tab=await chrome.tabs.update(entry.tab_id,{active:true,...(url&&entry.request!==requestKey?{url}:{})});
      if(url){entry.request=requestKey;entry.run_id=message.run_id;}
    }
    await chrome.storage.session.set({[key]:entry});
    await chrome.windows.update(tab.windowId,{focused:true});return {shown:true};
  }
  if(!["READ","CHECK"].includes(message.type)||typeof message.run_id!=="string"||!Number.isInteger(message.seq))throw Error("采集命令无效。");
  if(reading.has(key))return {status:"loading"};
  reading.add(key);
  try{return await read(message,sender,message.type==="CHECK");}finally{reading.delete(key);}
}
chrome.runtime.onMessageExternal.addListener((message,sender,respond)=>{
  dispatch(message,sender).then(data=>respond({ok:true,data}),error=>respond({ok:false,error:String(error?.message||error)}));
  return true;
});
chrome.runtime.onInstalled.addListener(({reason,previousVersion})=>{
  const version=chrome.runtime.getManifest().version;
  if(reason!=="install"&&(reason!=="update"||previousVersion===version))return;
  const key="last-install-notice-version";
  (async()=>{
    if((await chrome.storage.local.get(key))[key]===version)return;
    const page=chrome.runtime.getURL("installed.html");
    await chrome.tabs.create({url:reason==="update"?page+"?updated=1":page,active:true});
    await chrome.storage.local.set({[key]:version});
  })().catch(error=>console.warn("无法打开采集助手安装确认页",error));
});
chrome.action.onClicked.addListener(async()=>{
  if(!await localSchedule.openWaiting().catch(()=>false))await chrome.tabs.create({url:PORTAL+"/"});
});
chrome.tabs.onRemoved.addListener(async tabId=>{
  const scheduled=await localSchedule.removed(tabId);
  const entries=await chrome.storage.session.get(null),keys=Object.keys(entries).filter(k=>k.startsWith("collector:"+tabId+":"));
  if(keys.length){
    await chrome.storage.session.remove(keys);
    for(const key of keys){
      if(!scheduled&&key.split(":").length!==4)continue;
      try{await chrome.tabs.remove(entries[key].tab_id);}catch{}
    }
  }
});
