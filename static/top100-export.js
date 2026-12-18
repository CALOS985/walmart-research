"use strict";
(() => {
  const FIELDS = [
    ["排名","rank",7,"number"], ["Item ID","itemId",17], ["主图","thumbnail",15], ["品牌","brand",20],
    ["标题","title",48,"wrapped"], ["价格","priceText",15,"money"], ["原价","wasPrice",13,"money"],
    ["库存参考（页面可下单量）","orderLimit",18,"number"], ["评分","rating",8,"number"], ["评分/评论数","reviews",14,"number"], ["销量标数量","salesCount",14],
    ["销量标原文","salesText",32], ["加购标数量","cartCount",14], ["加购标原文","cartText",32],
    ["抢购进度","claimText",24], ["页码","page",8,"number"], ["主图链接","image",45],
    ["商品链接","url",40], ["Sponsored","sponsored",12], ["详情状态","detail",12], ["详情提示","detailError",24],
    ["库存参考来源","orderLimitSource",14], ["榜单页邮编","listingZip",12], ["商品页邮编","detailZip",12], ["读取详情时间","detailAt",24],
    ["库存参考采集时间","orderLimitAt",24], ["库存参考邮编","orderLimitZip",13], ["价格来源","priceSource",12], ["榜单页采集时间","listingAt",24],
    ["上次有效库存参考","previousOrderLimit",18,"number"], ["库存参考变化量","orderLimitDelta",16,"number"],
    ["上次有效库存时间","previousOrderLimitAt",27], ["上次库存邮编","previousOrderLimitZip",16],
    ["库存地区对比","stockRegion",16], ["最近库存读取状态","inventoryStatus",26], ["最近库存读取时间","inventoryAttemptAt",27],
    ["库存读取提示","inventoryError",32]
  ];
  const STATUS={pending:"待补抓",ok:"已补全",failed:"待重试"};
  const storedField=(row,key)=>{
    if(key==="stockRegion")return row.previousOrderLimit==null?"":!row.orderLimitZip||!row.previousOrderLimitZip?"邮编未确认":
      row.orderLimitZip===row.previousOrderLimitZip?"同邮编":"跨邮编";
    if(key==="inventoryStatus"){
      const issue={failed:"读取失败",not_exposed:"商品页未提供"}[row.inventoryStatus];
      return issue?issue+(row.orderLimit==null?"":" · 保留旧值"):row.orderLimit==null?"待补采":"已读取";
    }
    if(key==="inventoryAttemptAt")return row.inventoryAttemptAt||row.orderLimitAt||"";
    if(key==="detail")return STATUS[row.detail]||"";
    if(key==="sponsored")return row.sponsored?"是":"否";
    if(key==="priceText")return row.priceText||(row.price==null?"":"$"+row.price.toFixed(2));
    return row[key]??"";
  };

  function download(name, data, type){
    if(globalThis.serverSignedOut)throw Error("登录已失效，请重新登录。");
    const url=URL.createObjectURL(new Blob([data],{type}));
    const anchor=document.createElement("a");
    anchor.href=url;
    anchor.download=name;
    anchor.click();
    setTimeout(()=>URL.revokeObjectURL(url),30000);
  }

  function csvCell(value){
    let cell=String(value);
    if(typeof value==="string" && /^\s*[=+\-@]/.test(cell))cell="'"+cell;
    return '"'+cell.replace(/"/g,'""')+'"';
  }
  function workbookCell(row,key,format){
    const value=storedField(row,key);
    if(value===""||key==="thumbnail")return null;
    if(format==="number"&&typeof value==="number")return {v:value,t:"n"};
    if(format==="money"&&/^\$[\d,]+(?:\.\d+)?$/.test(value)){
      return {v:Number(value.slice(1).replace(/,/g,"")),t:"n",s:2};
    }
    return {v:String(value),t:"s",...(format==="wrapped"?{s:3}:{})};
  }
  async function fetchPhoto(row,resize){
    if(!row.image)throw Error("当前商品没有主图。");
    const url=new URL(row.image);
    if(resize){
      url.searchParams.set("odnHeight","300");
      url.searchParams.set("odnWidth","300");
      url.searchParams.set("odnBg","FFFFFF");
    }else{
      for(const key of ["odnHeight","odnWidth","odnBg"])url.searchParams.delete(key);
    }
    const reply=await browserCollector.top100Image(url.href);
    return {mime:reply.mime,data:Uint8Array.from(atob(reply.base64),char=>char.charCodeAt(0))};
  }
  async function squareJpeg(photo){
    const bitmap=await createImageBitmap(new Blob([photo.data],{type:photo.mime}));
    try{
      const canvas=document.createElement("canvas");
      const size=240;
      canvas.width=canvas.height=size;
      const context=canvas.getContext("2d");
      const scale=Math.min(size/bitmap.width,size/bitmap.height);
      const width=bitmap.width*scale,height=bitmap.height*scale;
      context.fillStyle="#fff";
      context.fillRect(0,0,size,size);
      context.drawImage(bitmap,(size-width)/2,(size-height)/2,width,height);
      const blob=await new Promise(resolve=>canvas.toBlob(resolve,"image/jpeg",0.9));
      if(!blob)throw Error("图片转码失败。");
      return new Uint8Array(await blob.arrayBuffer());
    }finally{bitmap.close();}
  }

  async function photos(rows, imageZip, progress){
    const images=new Array(rows.length).fill(null);
    let index=0,done=0,bytes=0;
    await Promise.all(Array.from({length:4},async()=>{
      for(;;){
        const offset=index++;
        if(offset>=rows.length||globalThis.serverSignedOut)return;
        try{
          const photo=await fetchPhoto(rows[offset],!imageZip);
          const result=imageZip?photo:{data:await squareJpeg(photo)};
          if(bytes+result.data.length<=100_000_000){
            bytes+=result.data.length;
            images[offset]=result;
          }
        }catch{ /* Preserve the row if its image is unavailable. */ }
        progress(++done,rows.length);
      }
    }));
    return images;
  }

  async function run(format, snapshot, progress, save=download){
    const category=format==="xlsx"?(snapshot.export_name||snapshot.name):"top100";
    const name="walmart-"+category+"-"+snapshot.created_at.slice(0,19).replaceAll(":","").replace("T","-");
    const rows=snapshot.rows.slice();
    const fields=FIELDS.filter(([,key])=>key!=="thumbnail");
    if(format==="csv"){
      const lines=[fields.map(([label])=>csvCell(label)).join(",")];
      for(const row of rows)lines.push(fields.map(([,key])=>csvCell(storedField(row,key))).join(","));
      await save(name+".csv","\ufeff"+lines.join("\r\n"),"text/csv;charset=utf-8");
      return "CSV 已导出。";
    }
    if(format==="json"){
      const data=rows.map(row=>Object.fromEntries(fields.map(([label,key])=>[label,storedField(row,key)])));
      await save(name+".json",JSON.stringify(data,null,2),"application/json");
      return "JSON 已导出。";
    }
    await browserCollector.requireForQuery("top100");
    const isZip=format==="images";
    const fetched=await photos(rows,isZip,progress);
    const success=fetched.filter(Boolean).length;
    if(isZip){
      if(!success)throw Error("没有可下载的主图。");
      const extensions={"image/jpeg":"jpg","image/png":"png","image/webp":"webp","image/avif":"avif","image/gif":"gif"};
      const files={};
      fetched.forEach((photo,index)=>{
        if(!photo)return;
        const row=rows[index];
        const filename=String(row.rank).padStart(3,"0")+"_"+row.itemId+"."+(extensions[photo.mime]||"jpg");
        files[filename]=photo.data;
      });
      await save(name+"-images.zip",fflate.zipSync(files,{level:0}),"application/zip");
    }else{
      const images=fetched.flatMap((photo,row)=>photo?[{row,col:2,data:photo.data}]:[]);
      const bytes=WmXlsx.build({
        sheetName:"Top100",columns:FIELDS.map(([header,,width])=>({header,width})),
        rows:rows.map(row=>FIELDS.map(([,key,,format])=>workbookCell(row,key,format))),
        rowHeight:images.length?75:34,imageBox:90,images
      });
      await save(name+".xlsx",bytes,"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet");
    }
    return (isZip?"主图 ZIP":"Excel")+" 已导出，包含 "+success+" 张主图"+(success<rows.length?"，"+(rows.length-success)+" 张不可用。":"。");
  }

  globalThis.top100Export={run};
})();
