"use strict";
(() => {
  let config,connected=false,checking,busy=false,timer,current=null,loadingKey="",loadingAt=0;
  let assistantVersion="", canCollectTop100=false, canCollectVoc=false, failure="";
  const responseTimeFormat=new Intl.DateTimeFormat("zh-CN",{timeZone:"Asia/Shanghai",month:"numeric",day:"numeric",hour:"2-digit",minute:"2-digit"});
  let lastAssistantResponse=null;
  let refreshSchedulePanel;
  const dashboardVersion=document.querySelector('meta[name="walmart-dashboard-version"]')?.content;
  const localRunner=document.body.hasAttribute("data-local-collector");
  const topTimers=new Map();
  let topRun=null;
  let client=sessionStorage.getItem("walmart-collector-client");
  if(!client){client=crypto.randomUUID();sessionStorage.setItem("walmart-collector-client",client);}
  const keywordPoolKey="walmart-keyword-tabs:"+client;
  let keywordPool;
  let checkingKeyword=false;
  let rejectedPage="";
  const box=document.createElement("section");
  box.className="panel panel-padding browser-collector";
  box.innerHTML=`<div class="collector-controls"><strong>采集连接</strong><span class="tag">当前浏览器 · 后台标签页采集</span><button class="btn" type="button" id="collector-connect" aria-describedby="collector-message"><span class="collector-connection-icon" aria-hidden="true"></span><span class="collector-connection-label">连接插件</span></button><a class="btn" href="/api/browser/download" data-native-download download>下载采集助手</a><button class="btn" id="collector-show" hidden>显示采集标签页</button><button class="btn primary" id="collector-resume" hidden>继续采集</button></div><p id="collector-message" role="status">正在检查采集连接…</p><details><summary>首次使用：安装采集助手</summary><ol><li>点击“下载采集助手”，将 ZIP 解压到固定文件夹。</li><li>Chrome 打开 chrome://extensions，Edge 打开 edge://extensions，开启开发者模式，选择“加载已解压的扩展程序”，选中包含 manifest.json 的文件夹。</li><li>安装成功页打开后，点击「打开沃尔玛调研看板」，再点击「连接插件」。也可刷新本页后连接。</li></ol><p>关键词计划可在「关键词与定时任务」开启本机定时采集。数据逐页同步到当前账号。遇到网站验证时，显示采集标签页处理后再继续。</p></details>`;
  const versions=document.createElement("p");
  versions.className="collector-versions";
  versions.id="collector-versions";
  versions.textContent="正在读取服务器与浏览器助手版本…";
  const details=box.querySelector("details");
  const title=box.querySelector(".collector-controls strong");
  title.setAttribute("role","status");
  details.querySelector("summary").textContent="版本与安装说明";
  details.querySelector("summary").after(versions);
  const refreshButton=document.createElement("button");
  refreshButton.type="button";
  refreshButton.className="btn";
  refreshButton.hidden=true;
  refreshButton.textContent="刷新看板";
  refreshButton.onclick=()=>location.reload();
  box.querySelector(".collector-controls").append(refreshButton);
  document.getElementById("verification-banner").before(box);
  const el=id=>box.querySelector("#"+id);
  const status=(text,idle=false)=>{
    const message=el("collector-message");
    message.textContent=text;
    // Only collapse the routine success text. Keep progress, compatibility and error messages visible.
    message.hidden=idle && canCollectVoc && canCollectTop100 && !localRunner;
  };
  function send(type,data={}){
    return new Promise((resolve,reject)=>{
      if(!config||!globalThis.chrome?.runtime?.sendMessage)return reject(Error("请先安装采集助手，再点击连接插件。"));
      let settled=false;
      const timeout=setTimeout(()=>{if(!settled){settled=true;reject(Error("插件响应超时，请检查扩展是否启用，再点「连接插件」。"));}},type==="PING"?6000:20000);
      try{chrome.runtime.sendMessage(config.extension_id,{type,client_id:client,...data},response=>{
        if(settled)return;settled=true;clearTimeout(timeout);
        const error=chrome.runtime.lastError;
        if(error||!response?.ok)return reject(Error(response?.error||"采集助手未连接，请安装或重新加载后刷新看板。"));
        resolve(response.data);
      });}catch(error){settled=true;clearTimeout(timeout);reject(error);}
    });
  }
  function supports(installed,minimum){
    const version=v=>/^\d{1,5}(\.\d{1,5}){1,3}$/.test(v||"")?v.split(".").map(Number):null;
    const actual=version(installed), required=version(minimum);
    if(!actual||!required||actual[0]!==required[0])return false;
    for(let i=1;i<Math.max(actual.length,required.length);i++){
      const diff=(actual[i]||0)-(required[i]||0);
      if(diff)return diff>0;
    }
    return true;
  }
  function displayVersions(){
    const server=config?.server_version?"v"+config.server_version:"未确认";
    const assistant=assistantVersion?"v"+assistantVersion:"未检测到";
    versions.textContent=`服务器 ${server} · 浏览器助手 ${assistant}`;
    if(lastAssistantResponse)versions.textContent+=` · 最近连接 ${responseTimeFormat.format(lastAssistantResponse)}（北京时间）`;
    if(refreshButton.hidden&&dashboardVersion&&config?.server_version===dashboardVersion)return;
    if(dashboardVersion)versions.textContent+=` · 当前页面 v${dashboardVersion}`;
  }
  function idleMessage(){
    return `采集助手 v${assistantVersion} 已连接。`+(canCollectVoc
      ?"可采集关键词、TOP100 榜单和商品评论，结果同步到当前账号。"
      :canCollectTop100
      ?"可采集关键词和 TOP100 榜单，结果同步到当前账号。"
      :`可采集关键词。TOP100 需要助手 v${config.minimum_versions.top100} 或兼容版本。`);
  }
  function localCommand(type,data={}){
    return send(type,{account_id:serverUser.id,...data});
  }
  async function ensureSchedule(){
    if(!connected&&!await connect())throw Error(failure||"请先连接采集助手。");
    if(!supports(assistantVersion,config.minimum_versions?.schedule)){
      throw Error(`本机定时采集需要采集助手 v${config.minimum_versions?.schedule||"2.3.5"} 或兼容版本。`);
    }
  }
  function mountSchedule(panel){
    const toggle=panel.querySelector("#local-collection-toggle");
    const open=panel.querySelector("#local-collection-open");
    const summary=panel.querySelector("#local-collection-state");
    let enabled=false;
    function display(device){
      enabled=device.enabled;
      toggle.textContent=enabled?"关闭本机定时采集":"在此浏览器开启";
      toggle.disabled=false;
      open.hidden=!device.running;
      summary.textContent=!enabled?"当前浏览器未开启。":device.waiting?"当前任务等待手动处理。":
        device.running?"正在本机运行。":"已开启，等待计划时间。";
    }
    async function check(){
      toggle.disabled=true;
      try{await ensureSchedule();display(await localCommand("LOCAL_GET"));}
      catch(error){summary.textContent=error.message;}
    }
    toggle.onclick=async()=>{
      toggle.disabled=true;
      try{
        const device=await localCommand("LOCAL_SET",{enabled:!enabled});
        try{await extensionAPI("/api/browser/local-session",{enabled:device.enabled});}
        catch(error){await localCommand("LOCAL_SET",{enabled}).catch(()=>{});throw error;}
        display(device);
      }
      catch(error){summary.textContent=error.message;toggle.disabled=false;}
    };
    open.onclick=async()=>{
      try{display(await localCommand("LOCAL_OPEN"));}
      catch(error){summary.textContent=error.message;open.hidden=true;}
    };
    refreshSchedulePanel=()=>{if(panel.isConnected&&!toggle.disabled)check();};
    check();
  }
  function connect(){
    if(checking)return checking;
    const button=el("collector-connect");
    const icon=button.querySelector(".collector-connection-icon");
    const label=button.querySelector(".collector-connection-label");
    button.disabled=true;
    button.dataset.connection="checking";
    title.textContent="正在连接采集助手";
    button.setAttribute("aria-busy","true");
    icon.textContent="";
    label.textContent="检查连接中…";
    status("正在检测服务器和浏览器助手…");
    checking=(async()=>{
      let problem="";
      try{
        await serverReady;
        config=await extensionAPI("/api/browser/config");
        const matched=Boolean(config.server_version&&config.minimum_versions?.keywords&&
          (!dashboardVersion||dashboardVersion===config.server_version));
        refreshButton.hidden=matched;
        box.querySelector("a[download]").setAttribute("aria-disabled",String(!matched));
        assistantVersion="";
        try{
          const result=await send("PING");
          if(typeof result?.version==="string"){
            assistantVersion=result.version;
            lastAssistantResponse=new Date();
          }
        }catch(error){problem=error.message;}
        displayVersions();
        if(!matched){
          throw Error("当前页面与服务器采集配置的版本不一致。请先刷新看板；如果仍出现此提示，请检查宝塔是否已升级并代理到新版服务。");
        }
        if(problem)throw Error(problem);
        const keywordsMin=config.minimum_versions.keywords;
        if(!supports(assistantVersion,keywordsMin)){
          throw Error(`检测到助手 v${assistantVersion||"未知"}。当前服务器建议使用采集助手 v${config.version}。`);
        }
        canCollectTop100=supports(assistantVersion,config.minimum_versions.top100);
        canCollectVoc=supports(assistantVersion,config.minimum_versions.voc);
        if(localRunner)await localCommand("LOCAL_RUNNER_READY");
        connected=true;
        failure="";
        status(idleMessage(),true);
        schedule(100);
        return true;
      }catch(error){
        connected=false;
        canCollectTop100=false;
        canCollectVoc=false;
        failure=error.message;
        status(failure);
        return false;
      }finally{
        button.dataset.connection=connected?"connected":"disconnected";
        title.textContent=connected?"采集助手已连接":"采集助手未连接";
        icon.textContent=connected?"✓":"×";
        label.textContent="连接插件";
        button.removeAttribute("aria-busy");
        button.disabled=false;
        checking=null;
        window.dispatchEvent(new Event("collector-version-change"));
      }
    })();
    return checking;
  }
  function schedule(ms=2000){clearTimeout(timer);if(!globalThis.serverSignedOut)timer=setTimeout(tick,ms);}
  async function post(path,data={}){return extensionAPI("/api/browser/"+path,{client_id:client,...data});}
  function supportsKeywordParallel(){return supports(assistantVersion,config.minimum_versions.keyword_parallel);}
  function showJob(job){
    current=job.run_id?job:null;
    el("collector-show").hidden=!current||job.tool==="top100"&&!job.focus;
    el("collector-resume").hidden=job.action!=="paused";
    let progress=job.progress||"等待新的插件任务";
    if(job.source==="inventory"&&["read","wait"].includes(job.action)){
      const pages=job.parallel_reads?.length||1;
      progress+=pages>1?` · 并行读取 ${pages} 个商品页`:" · 单页读取";
      if(!supportsKeywordParallel())progress+=`，并行采集需要助手 v${config.minimum_versions.keyword_parallel} 或更新版本`;
    }
    status(progress);
    if(localRunner)localCommand("LOCAL_RUNNER_WAITING",{waiting:job.action==="paused"}).catch(()=>{});
  }
  async function closeTop100(){
    if(!topRun)return;
    const id=topRun;
    topRun=null;
    topTimers.clear();
    try{await send("TOP100_CLOSE",{run_id:id});}catch{}
  }
  async function readTop100(job){
    if(topRun&&topRun!==job.run_id)await closeTop100();
    if(topRun!==job.run_id)window.dispatchEvent(new CustomEvent("top100-change",{detail:job.run_id}));
    topRun=job.run_id;
    if(job.action==="finished"){
      await closeTop100();
      window.dispatchEvent(new CustomEvent("top100-change",{detail:job.run_id}));
      return;
    }
    if(job.action!=="batch")return;
    const active=new Set(job.reads.map(read=>read.seq));
    for(const seq of topTimers.keys())if(!active.has(seq))topTimers.delete(seq);
    const results=(await Promise.all(job.reads.map(async read=>{
      const started=topTimers.get(read.seq)??Date.now();
      topTimers.set(read.seq,started);
      let result;
      try{result=await send("READ",read);}catch(error){result={status:"loading",message:error.message};}
      if(result.status==="ready"||result.status==="blocked")return {seq:read.seq,...result};
      if(Date.now()-started>65000)return {seq:read.seq,status:"error",message:result.message||"页面加载超时。"};
      return null;
    }))).filter(Boolean);
    if(!results.length)return;
    const next=await post("top100-results",{run_id:job.run_id,results});
    showJob(next);
    window.dispatchEvent(new CustomEvent("top100-change",{detail:job.run_id}));
    if(next.action==="finished")await closeTop100();
  }
  async function readVoc(job){
    if(job.action!=="read")return;
    const key=job.run_id+":"+job.seq;
    if(key!==loadingKey){loadingKey=key;loadingAt=Date.now();}
    let result;
    try{result=await send("READ",job);}catch(error){result={status:"loading",message:error.message};}
    if(!["ready","blocked"].includes(result.status)&&Date.now()-loadingAt<=65000)return;
    const request={run_id:job.run_id,seq:job.seq};
    try{
      showJob(await post("voc-result",{...request,...result,status:result.status==="loading"?"error":result.status}));
    }catch(error){
      showJob(await post("voc-result",{...request,status:"error",message:error.message}));
    }
    loadingKey="";
    window.dispatchEvent(new Event("voc-change"));
  }
  function savedKeywordPool(){
    try{return JSON.parse(sessionStorage.getItem(keywordPoolKey));}catch{return null;}
  }
  async function closeKeywordPool(){
    const active=keywordPool;
    const id=(active||savedKeywordPool())?.id;
    if(!id)return;
    keywordPool=null;
    sessionStorage.removeItem(keywordPoolKey);
    if(active)await Promise.allSettled(active.pending);
    try{await send("KEYWORD_CLOSE",{run_id:id});}catch{}
  }
  function assignKeywordTabs(job){
    const saved=keywordPool||savedKeywordPool();
    const prior=saved?.id===job.run_id?saved.entries:[];
    const keep=prior.filter(entry=>job.parallel_reads.some(read=>read.key===entry.key));
    const free=[1,2,3].filter(slot=>!keep.some(entry=>entry.slot===slot));
    const entries=job.parallel_reads.map(read=>{
      const entry=keep.find(entry=>entry.key===read.key);
      return entry?Object.assign(entry,read):{...read,slot:free.shift()};
    });
    keywordPool={id:job.run_id,entries,pending:keywordPool?.pending||new Set()};
    sessionStorage.setItem(keywordPoolKey,JSON.stringify({id:job.run_id,entries:entries.map(({key,slot})=>({key,slot}))}));
    return entries;
  }
  function keywordCommand(job,entry){
    return {mode:"keyword-parallel",run_id:job.run_id,seq:job.seq,url:entry.url,slot:entry.slot,read_key:entry.key,
      delay_seconds:job.delay_seconds};
  }
  function pageWaitMs(job){
    return Math.max(65000, (Number(job.delay_seconds)||2)*1000+55000);
  }
  async function recheckKeyword(job,manual=false){
    const supported=supports(assistantVersion,config.minimum_versions.keyword_recheck);
    if(checkingKeyword||(!supported&&!manual))return;
    checkingKeyword=true;
    try{
      const target=job.parallel_reads?keywordCommand(job,assignKeywordTabs(job)[0]):job;
      const result=await send(supported?"CHECK":"READ",target);
      if(current?.run_id!==job.run_id||current.seq!==job.seq||current.action!=="paused")return;
      if(result.status==="ready"){
        const page=result.data;
        const key=JSON.stringify([job.run_id,job.seq,result.url,page.kind,page.keyword,page.sort,
          page.zip_code,page.page,page.row?.item_id,page.fingerprint]);
        if(!manual&&key===rejectedPage)return;
        const next=await post("page",{run_id:job.run_id,seq:job.seq,url:result.url,page:result.data,resume:true});
        rejectedPage=next.action==="paused"?key:"";
        showJob(next);
        loadingKey="";
        resetKeywordReads();
        if(next.action==="finished"&&job.parallel_reads)await closeKeywordPool();
        if(manual)schedule(100);
      }else if(result.status==="blocked"&&result.message&&result.message!==job.progress){
        showJob(await post("pause",{run_id:job.run_id,message:result.message}));
      }else if(manual){
        status(result.message||"当前页还在加载，请显示采集标签页查看。");
      }
    }catch(error){
      if(manual)status(error.name==="TimeoutError"?"服务器响应超时，请稍后重新检查。":error.message);
    }finally{checkingKeyword=false;}
  }
  function pollKeywordTab(job,entry){
    if(entry.pending||entry.result)return;
    entry.pending=true;
    entry.loadingAt??=Date.now();
    const pending=keywordPool.pending;
    const read=send("READ",keywordCommand(job,entry)).then(result=>{
      if(result.status==="ready"||result.status==="blocked")entry.result=result;
      else if(Date.now()-entry.loadingAt>pageWaitMs(job))entry.result={status:"error",message:result.message||"当前 Walmart 页面读取超时，请显示采集标签页检查。"};
    }).catch(error=>{
      if(Date.now()-entry.loadingAt>pageWaitMs(job))entry.result={status:"error",message:error.message};
    }).finally(()=>{entry.pending=false;pending.delete(read);});
    pending.add(read);
  }
  async function readKeywordWindow(job){
    const entries=assignKeywordTabs(job);
    if(job.action!=="read")return false;
    const head=entries[0],result=head.result;
    if(result){
      const next=result.status==="ready"
        ?await post("page",{run_id:job.run_id,seq:job.seq,url:result.url,page:result.data})
        :await post("pause",{run_id:job.run_id,message:result.message||"商品或搜索页读取超时，请检查采集标签页。"});
      showJob(next);
      if(next.action==="finished")await closeKeywordPool();
      else if(next.action==="paused")resetKeywordReads();
      return next.action==="read";
    }
    for(const entry of entries){
      if(entry.result&&entry.result.status!=="ready")break;
      pollKeywordTab(job,entry);
    }
    return false;
  }
  function resetKeywordReads(){
    if(keywordPool)keywordPool.entries=keywordPool.entries.map(({url,key,slot})=>({url,key,slot}));
  }
  async function tick(){
    if(busy||checking||!connected||!config||globalThis.serverSignedOut)return;
    busy=true;let delay=2000;
    try{
      const parallel=supportsKeywordParallel();
      const job=await post("next",{keyword_parallel:parallel,...(localRunner?{scheduled_only:true}:{
        top100:canCollectTop100,voc:canCollectVoc,inventory:globalThis.browserCollector.supportsInventory()
      })});
      if((keywordPool||savedKeywordPool())?.id!==job.run_id||!job.parallel_reads)await closeKeywordPool();
      if(job.tool==="top100"){
        showJob(job);
        await readTop100(job);
        if(job.action==="paused")delay=10000;
        return;
      }
      if(topRun&&job.source!=="inventory")await closeTop100();
      if(job.tool==="voc"){
        showJob(job);
        await readVoc(job);
        if(job.action==="paused")delay=10000;
        return;
      }
      if(job.action==="idle"){
        current=null;el("collector-show").hidden=true;el("collector-resume").hidden=true;status(idleMessage(),true);delay=10000;
        if(localRunner)await localCommand("LOCAL_RUNNER_IDLE").catch(()=>{});
      }
      else if(job.action==="busy"){showJob(job);delay=10000;}
      else{
        showJob(job);
        if(job.action==="paused"){
          delay=5000;
          await recheckKeyword(job);
          return;
        }
        if(job.parallel_reads){
          const advanced=await readKeywordWindow(job);
          delay=advanced?100:1000;
          return;
        }
        if(job.action==="read"){
          const key=job.run_id+":"+job.seq;
          if(key!==loadingKey){loadingKey=key;loadingAt=Date.now();}
          const page=await send("READ",job).catch(error=>({status:"loading",message:error.message}));
          if(page.status==="ready"){
            showJob(await post("page",{run_id:job.run_id,seq:job.seq,url:page.url,page:page.data}));
            loadingKey="";
          }else if(page.status==="blocked"||Date.now()-loadingAt>pageWaitMs(job)){
            showJob(await post("pause",{run_id:job.run_id,message:page.status==="blocked"?page.message:
              "当前 Walmart 页面读取超时。"+(page.message||"请显示采集标签页，检查加载或验证状态。")}));
          }
        }
      }
    }catch(error){
      status(error.name==="TimeoutError"?"采集接口响应超时，正在重新连接。":error.message);
      delay=10000;
    }finally{busy=false;schedule(delay);}
  }
  el("collector-connect").onclick=()=>connect();
  window.addEventListener("focus",()=>refreshSchedulePanel?.());
  connect();
  box.querySelector('a[data-native-download]').onclick=async event=>{
    event.preventDefault();
    if(event.currentTarget.getAttribute("aria-disabled")==="true"){
      status("请先刷新看板并确认服务器版本，再下载采集助手。");
      return;
    }
    try{
      const response=await fetch("/api/browser/download",{credentials:"same-origin",cache:"no-store"});
      if(!response.ok)throw Error("下载失败，请确认账号仍已登录并刷新看板。");
      const url=URL.createObjectURL(await response.blob()),a=document.createElement("a");
      a.href=url;a.download="walmart-server-collector.zip";a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);
    }catch(error){status(error.message);}
  };
  el("collector-show").onclick=async()=>{try{
    const focus=current?.parallel_reads?keywordCommand(current,assignKeywordTabs(current)[0]):
      current?.tool==="top100"?current.focus:current||{};
    await send("SHOW",focus);
  }catch(error){status(error.message);}};
  el("collector-resume").onclick=async()=>{try{if(current){
    if(current.tool==="voc"){
      await extensionAPI("/api/voc/jobs/"+encodeURIComponent(current.run_id),{action:"resume"});
      loadingKey="";schedule(100);
      window.dispatchEvent(new Event("voc-change"));
      return;
    }
    if(current.tool==="top100"){
      const job=await post("top100-resume",{run_id:current.run_id});
      showJob(job);topTimers.clear();schedule(100);
      window.dispatchEvent(new CustomEvent("top100-change",{detail:job.run_id}));
    }else await recheckKeyword(current,true);
  }}catch(error){status(error.message);}};
  globalThis.browserCollector={
    mountSchedule,
    assistantStatus(required){return {version:assistantVersion, checking:Boolean(checking), current:supports(assistantVersion,required)};},
    supportsInventory(){return supports(assistantVersion,config?.minimum_versions?.inventory||"2.3.12");},
    scheduleChanged(){if(connected&&supports(assistantVersion,config.minimum_versions?.schedule))localCommand("LOCAL_SYNC").catch(()=>{});},
    async requireForQuery(feature="keywords"){
      if(!await connect())throw Error(failure||"请先连接采集助手。");
      if(feature==="top100"&&!canCollectTop100){
        throw Error(`TOP100 需要采集助手 v${config.minimum_versions.top100} 或兼容版本，当前为 v${assistantVersion}。`);
      }
      if(feature==="voc"&&!canCollectVoc){
        throw Error(`VOC 评论采集需要助手 v${config.minimum_versions.voc||"2.3.8"} 或兼容版本，当前为 v${assistantVersion}。也可导入评论文件。`);
      }
      if(feature==="inventory"&&!this.supportsInventory()){
        throw Error(`补采库存参考需要采集助手 v${config?.minimum_versions?.inventory||"2.3.12"} 或更新版本。`);
      }
    },
    wake(){schedule(100);},
    async top100Image(url){
      await serverReady;
      if(!connected||!canCollectTop100)throw Error("请连接支持 TOP100 的采集助手。");
      return send("TOP100_IMAGE",{url});
    }
  };
})();
