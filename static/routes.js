"use strict";

// Only public path segments belong in the URL. Keyword choices, account data
// and search drafts stay in the dashboard, never in a return URL or history.state.
globalThis.dashboardRoutes = (() => {
  const views = new Set(["overview","reports","briefing","voc-compare","agent","product","compare","opportunities","top100","voc","ads","wfs","keywords","jobs","settings","help"]);
  const idPattern = /^[0-9]{1,20}$/;
  function read(path=location.pathname){
    if(path==="/"||path==="/dashboard.html")return {view:"overview",item:""};
    const [,view,item,...extra]=path.split("/");
    if(!path.startsWith("/")||!views.has(view)||extra.length)return null;
    if(item!==undefined&&(view!=="product"||!idPattern.test(item)))return null;
    return {view,item:item||""};
  }
  function path(view,item=""){
    if(!views.has(view)||item&&(view!=="product"||!idPattern.test(item)))throw Error("无效的看板地址");
    return "/"+view+(item?"/"+item:"");
  }
  function loginTarget(value){
    if(typeof value!=="string")return "/overview";
    if(["/admin","/admin/logs","/sorftime/"].includes(value))return value;
    const target=read(value);
    return target?path(target.view,target.item):"/overview";
  }
  function loginURL(){
    const current=location.pathname;
    return loginTarget(current)===current?"/login?next="+encodeURIComponent(current):"/login";
  }
  function visit(next){
    if(location.pathname!==next)history.pushState(null,"",next);
  }
  function link(anchor,navigate){
    // Keep modified clicks, context menus and middle-click native.
    anchor.onclick=event=>{
      if(event.defaultPrevented||event.button!==0||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey||
         anchor.target||anchor.hasAttribute("download")||anchor.origin!==location.origin)return;
      event.preventDefault();
      // Re-selecting the current sidebar entry must not discard unsaved form edits.
      if(anchor.pathname!==location.pathname)navigate(anchor.pathname);
    };
  }
  function highlight(anchor,active){
    anchor.classList.toggle("active",active);
    if(active)anchor.setAttribute("aria-current","page");
    else anchor.removeAttribute("aria-current");
  }
  return {read,path,loginTarget,loginURL,visit,link,highlight};
})();
