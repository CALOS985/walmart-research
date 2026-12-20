"use strict";

// Work with Beijing date strings; UTC arithmetic avoids the viewer's time zone and DST.
const historyRange = (() => {
  const dayMs = 86400000;
  const firstDay = "0001-01-02";
  const iso = date => date.toISOString().slice(0,10);
  const addDays = (value,n) => iso(new Date(Date.parse(value)+n*dayMs));
  const mondayIndex = value => (new Date(value).getUTCDay()+6)%7;
  const monthOf = value => value.slice(0,7);
  const pad = n => String(n).padStart(2,"0");
  const today = () => captureDate(new Date());
  const valid = value => /^\d{4}-\d{2}-\d{2}$/.test(value) && value>=firstDay &&
    Number.isFinite(Date.parse(value)) && iso(new Date(value))===value;

  function parse(value){
    const match = /^custom:(\d{4}-\d\d-\d\d):(\d{4}-\d\d-\d\d)$/.exec(value);
    if(!match) return null;
    const [,start,end] = match;
    return valid(start) && valid(end) && start<=end && end<=today() ? {start,end} : null;
  }

  function label(range){
    const {start,end} = range;
    if(start===end) return start;
    return start+deskText(" 至 "," to ")+(start.slice(0,4)===end.slice(0,4)?end.slice(5):end);
  }

  function button(value){
    const range = parse(value);
    return `<button type="button" id="custom-period" class="${range?"active":""}" aria-label="${deskText("自定义时间","Custom range")}"
        aria-haspopup="dialog" aria-expanded="false" aria-pressed="${!!range}" title="${range?label(range)+deskText("（北京时间）"," (Beijing time)"):deskText("按起止日期筛选","Filter by dates")}">
      <svg aria-hidden="true" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round">
        <rect x="3" y="5" width="18" height="16" rx="3"/><path d="M7 3v4m10-4v4M3 10h18M8 15h2m4 0h2"/>
      </svg>${deskText("自定义时间","Custom range")}${range?`<span>${label(range)}</span>`:""}
      <svg aria-hidden="true" width="11" height="11" viewBox="0 0 12 12"><path d="m2 4 4 4 4-4" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>
    </button>`;
  }

  function open(trigger,value,apply){
    const last = today(), current = parse(value);
    let month = monthOf(current?.end || last);
    const panel = document.createElement("section");
    panel.id = "history-calendar";
    panel.setAttribute("role","dialog");
    panel.setAttribute("aria-label",deskText("自定义时间","Custom range"));
    panel.innerHTML = `
      <header><strong>${deskText("自定义时间","Custom range")}</strong><span>${deskText("北京时间 · 含起止日","Beijing time · Inclusive")}</span></header>
      <div class="range-fields">
        <label>${deskText("开始日期","Start date")}<input type="date" id="range-start" min="${firstDay}" max="${last}" value="${current?.start||""}"></label>
        <label>${deskText("结束日期","End date")}<input type="date" id="range-end" min="${firstDay}" max="${last}" value="${current?.end||""}"></label>
      </div>
      <div class="range-shortcuts">
        <button type="button" data-shortcut="today">${deskText("今天","Today")}</button>
        <button type="button" data-shortcut="yesterday">${deskText("昨天","Yesterday")}</button>
        <button type="button" data-shortcut="week">${deskText("本周","This week")}</button>
        <button type="button" data-shortcut="month">${deskText("本月","This month")}</button>
        <button type="button" data-shortcut="prior">${deskText("上月","Last month")}</button>
      </div>
      <div class="range-navigation">
        <button type="button" id="range-prev" aria-label="${deskText("上个月","Previous month")}">‹</button>
        <select id="range-year" aria-label="${deskText("年份","Year")}"></select>
        <select id="range-month" aria-label="${deskText("月份","Month")}"></select>
        <button type="button" id="range-next" aria-label="${deskText("下个月","Next month")}">›</button>
      </div>
      <div class="range-week" aria-hidden="true">${(deskEn?["Mo","Tu","We","Th","Fr","Sa","Su"]:[..."一二三四五六日"]).map(d=>`<span>${d}</span>`).join("")}</div>
      <div class="range-days" role="group" aria-label="${deskText("选择日期","Select dates")}"></div>
      <footer>
        <span id="range-status" role="status"></span>
        <button type="button" class="btn small" id="range-cancel">${deskText("取消","Cancel")}</button>
        <button type="button" class="btn small primary" id="range-apply">${deskText("应用","Apply")}</button>
      </footer>`;
    trigger.closest(".range").after(panel);
    trigger.setAttribute("aria-expanded","true");
    trigger.setAttribute("aria-controls",panel.id);
    const find = selector => panel.querySelector(selector);
    const start = find("#range-start"), end = find("#range-end"), save = find("#range-apply");
    const yearBox = find("#range-year"), monthBox = find("#range-month"), days = find(".range-days");
    const status = find("#range-status"), events = new AbortController();

    function close(returnFocus=false){
      events.abort();
      panel.remove();
      trigger.setAttribute("aria-expanded","false");
      trigger.removeAttribute("aria-controls");
      if(returnFocus) trigger.focus({preventScroll:true});
    }
    function position(ensureSpace=false){
      let rect = trigger.getBoundingClientRect();
      if(!trigger.isConnected || rect.bottom<0 || rect.top>innerHeight) return close();
      const width = document.documentElement.clientWidth;
      const h = panel.offsetHeight;
      // Leave the trigger accessible on short screens, including six-week months.
      const overflow=rect.bottom+h+14-innerHeight;
      if(ensureSpace===true && overflow>0 && rect.top<h+14 && rect.top>overflow+8){
        window.scrollBy({top:Math.ceil(overflow),behavior:"instant"});
        rect = trigger.getBoundingClientRect();
      }
      const top = rect.bottom+h+14>innerHeight && rect.top>=h+14 ? rect.top-h-6 : rect.bottom+6;
      panel.style.top = Math.max(8,Math.min(top,innerHeight-h-8))+"px";
      const left = width<=480?(width-panel.offsetWidth)/2:Math.min(rect.right,width-8)-panel.offsetWidth;
      panel.style.left = Math.max(8,left)+"px";
    }
    function outside(event){
      if(!panel.contains(event.target) && !trigger.contains(event.target)) close();
    }
    const options = {signal:events.signal,capture:true};
    for(const type of ["pointerdown","focusin","click"]) document.addEventListener(type,outside,options);
    document.addEventListener("keydown",event=>{
      if(event.key==="Escape" && !event.isComposing){
        event.preventDefault();
        close(true);
      }
    },options);
    window.addEventListener("resize",position,options);
    window.addEventListener("scroll",position,{signal:events.signal,passive:true});
    find("#range-cancel").onclick = ()=>close(true);
    trigger.addEventListener("click",()=>close(true),{signal:events.signal});

    function mark(hover=""){
      let a = start.value, b = end.value;
      if(hover && a && !b) [a,b]=[a,hover].sort();
      for(const cell of days.children){
        const key = cell.dataset.rangeDate;
        cell.classList.toggle("range-inside",key>a && key<b && !!a);
        cell.classList.toggle("range-edge",key===a || key===b);
        cell.setAttribute("aria-pressed",String(key===start.value || key===end.value));
      }
    }

    function draw(focusDay){
      const a = start.value, b = end.value;
      const error = start.validity.badInput || end.validity.badInput ? deskText("请填写完整日期","Enter full dates") :
        a>last || b>last ? deskText("日期不能晚于今天","No future dates") :
        (a && !valid(a)) || (b && !valid(b)) ? deskText("日期无效","Invalid date") : a && b && a>b ? deskText("结束日期早于开始日期","End precedes start") : "";
      save.disabled = !!error || !a || !b;
      status.classList.toggle("range-invalid",!!error);
      status.textContent = error || (!a?deskText("请选择开始日期","Select a start date"):!b?deskText("请选择结束日期，可选同一天","Select an end date"):deskEn?`Days selected · ${(Date.parse(b)-Date.parse(a))/dayMs+1}`:`已选 ${(Date.parse(b)-Date.parse(a))/dayMs+1} 天`);
      const year = Number(month.slice(0,4)), maxYear = Number(last.slice(0,4));
      // The date fields can also navigate directly to older years.
      const years = Array.from({length:31},(_,i)=>maxYear-i);
      if(year<years.at(-1)) years.push(year);
      yearBox.innerHTML = years.map(y=>{
        return `<option value="${String(y).padStart(4,"0")}" ${year===y?"selected":""}>${y}${deskText(" 年","")}</option>`;
      }).join("");
      monthBox.innerHTML = Array.from({length:12},(_,i)=>{
        const m = pad(i+1);
        return `<option value="${m}" ${m===month.slice(5)?"selected":""} ${month.slice(0,5)+m>monthOf(last)?"disabled":""}>${deskEn?["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"][i]:i+1+" 月"}</option>`;
      }).join("");
      find("#range-prev").disabled = month===monthOf(firstDay);
      find("#range-next").disabled = month===monthOf(last);
      const first = month+"-01", offset = mondayIndex(first);
      const tabDate = [focusDay,b,a,last,first,firstDay].find(d=>d && monthOf(d)===month && d<=last && d>=firstDay);
      const monthEnd = new Date(first);
      monthEnd.setUTCMonth(monthEnd.getUTCMonth()+1,0);
      let html="";
      for(let i=1;i<=monthEnd.getUTCDate();i++){
        const key = month+"-"+pad(i);
        html+=`<button type="button" data-range-date="${key}" aria-label="${key}"
          ${key===last?'aria-current="date"':""} ${key>last||key<firstDay?"disabled":""}
          tabindex="${key===tabDate?0:-1}" ${i===1?`style="grid-column:${offset+1}"`:""}>${i}</button>`;
      }
      days.innerHTML=html;
      mark();
      position(true);
      if(focusDay) find('.range-days [tabindex="0"]')?.focus({preventScroll:true});
    }

    function showMonth(next,focusDay){
      month = next>monthOf(last)?monthOf(last):next;
      draw(focusDay);
    }
    find("#range-prev").onclick = ()=>showMonth(monthOf(addDays(month+"-01",-1)));
    find("#range-next").onclick = ()=>showMonth(monthOf(addDays(month+"-01",31)));
    yearBox.onchange = monthBox.onchange = ()=>showMonth(yearBox.value+"-"+monthBox.value);
    for(const input of [start,end]) input.oninput = ()=>{
      if(valid(input.value) && input.value<=last) month=monthOf(input.value);
      draw();
    };
    days.onclick = event=>{
      const key = event.target.dataset.rangeDate;
      if(!key) return;
      if(!start.value || end.value){
        start.value = key;
        end.value = "";
      }else [start.value,end.value]=[start.value,key].sort();
      draw(key);
    };
    days.onpointerover = event=>{
      if(start.value && !end.value) mark(event.target.dataset.rangeDate);
    };
    days.onpointerleave = ()=>mark();
    days.onkeydown = event=>{
      const key=event.target.dataset.rangeDate;
      const step={ArrowLeft:-1,ArrowRight:1,ArrowUp:-7,ArrowDown:7}[event.key];
      if(!key || !step) return;
      event.preventDefault();
      const next = addDays(key,step);
      if(next>=firstDay && next<=last) showMonth(monthOf(next),next);
    };
    find(".range-shortcuts").onclick = event=>{
      const name = event.target.dataset.shortcut;
      if(!name) return;
      const first = monthOf(last)+"-01";
      const previous = addDays(first,-1);
      const presets = {
        today:[last,last],yesterday:[addDays(last,-1),addDays(last,-1)],
        week:[addDays(last,-mondayIndex(last)),last],month:[first,last],prior:[monthOf(previous)+"-01",previous]
      };
      [start.value,end.value]=presets[name];
      showMonth(monthOf(end.value));
    };
    save.onclick = ()=>{
      if(save.disabled) return;
      close(true);
      apply(`custom:${start.value}:${end.value}`);
    };
    draw();
    find('.range-days [tabindex="0"]')?.focus({preventScroll:true});
  }

  function bind(value,apply){
    const trigger = document.querySelector("#custom-period");
    trigger.onclick = ()=>{
      if(trigger.getAttribute("aria-expanded")==="false") open(trigger,value,apply);
    };
  }
  return {button,bind,parse,label};
})();
