"use strict";

// The server resolves all firing times. Calendar cells are civil dates in Beijing,
// manipulated as UTC calendar fields so the browser's time zone cannot shift a day.
const keywordSchedule = (() => {
  const weekdays = ["周一","周二","周三","周四","周五","周六","周日"];
  const modes = {off:"手动采集",daily:"每天定时",weekly:"每周定时",monthly:"每月定时",dates:"指定日期",interval:"每隔若干小时"};
  const presets = {"工作日":[1,2,3,4,5],"周末":[6,7],"全周":[1,2,3,4,5,6,7]};
  const zone = "Asia/Shanghai";
  const dateFormat = new Intl.DateTimeFormat("sv-SE",{timeZone:zone,year:"numeric",month:"2-digit",day:"2-digit"});
  const clock = new Intl.DateTimeFormat("en-GB",{timeZone:zone,hour:"2-digit",minute:"2-digit",hourCycle:"h23"});
  const pad = n=>String(n).padStart(2,"0");
  const monthDate = (y,m,d=1)=>new Date(Date.UTC(y,m-1,d));
  const dayOfWeek = iso=>weekdays[(new Date(iso+"T00:00:00Z").getUTCDay()+6)%7];
  const shortDate = (iso,year)=>iso.slice(0,4)===year?iso.slice(5).replace("-","/"):iso.replaceAll("-","/");
  const sorted = set=>Array.from(set).sort((a,b)=>typeof a==="number"?a-b:a.localeCompare(b));
  const sameDays = (set,days)=>set.size===days.length&&days.every(n=>set.has(n));
  const presetFor = set=>Object.keys(presets).find(key=>sameDays(set,presets[key]));

  function summary(key){
    const {schedule_kind:kind,schedule_value:value}=key;
    const opt=key.schedule_options||{};
    if(kind==="interval")return `每 ${value} 小时`;
    if(kind==="off")return modes.off;
    let frequency="每天";
    if(kind==="weekly"){
      const days=new Set(opt.weekdays);
      const preset=presetFor(days);
      frequency=preset==="全周"?"每天":preset||sorted(days).map(n=>weekdays[n-1]).join("、");
    }else if(kind==="monthly"){
      const days=opt.monthdays||[];
      const labels=days.filter(Boolean).map(n=>n+" 日");
      if(days.includes(0))labels.push("月末");
      frequency=labels.length>5?"每月选定 "+labels.length+" 天":
        (labels.length===1&&days[0]===0)?"每月最后一天":"每月 "+labels.join("、");
    }else if(kind==="dates"){
      const dates=opt.dates||[];
      frequency=dates.length===1?dates[0]:"指定 "+dates.length+" 天";
    }
    return frequency+" "+(opt.times||[value]).join("、");
  }

  function openBatch(keys,onApplied){
    const paused=keys.filter(k=>!k.enabled).length;
    // Never seed a bulk replacement with the first row's settings.
    open({enabled:paused<keys.length,schedule_kind:""},{keys,paused,onApplied});
  }

  function open(key,batch=null){
    const opts=key.schedule_options||{};
    const today=dateFormat.format(new Date());
    const year=today.slice(0,4);
    let week=new Set(opts.weekdays||[]);
    const monthdays=new Set(opts.monthdays||[]);
    const dates=new Set((opts.dates||[]).filter(iso=>iso>=today));
    const times=opts.times?.length?[...opts.times]:[key.schedule_kind==="daily"?key.schedule_value:"09:00"];
    let month=(sorted(dates)[0]||today).slice(0,7);
    let timer,revision=0;
    const submitLabel=batch?`应用到 ${batch.keys.length} 个关键词`:"保存计划";
    const pausedCount=batch?batch.paused:Number(!key.enabled);
    const subtitle=batch?"新计划将替换所选关键词的原计划，未选中的关键词保持不变。":key.keyword+" · 北京时间";
    modal(batch?"批量设置采集计划":"设置采集计划",subtitle,`
      <div id="schedule-editor">
        ${batch?`<details class="plan-targets">
          <summary>已选 ${batch.keys.length} 个关键词${batch.paused?`，其中 ${batch.paused} 个已暂停`:""}<span>查看名单</span></summary>
          <ul>${batch.keys.map(k=>`<li><span>${esc(k.keyword)}</span>${k.enabled?"":'<small>已暂停</small>'}</li>`).join("")}</ul>
        </details>`:""}
        <label class="field"><span>运行方式</span>
          <select class="input" id="schedule-kind">${batch?'<option value="" disabled selected>请选择运行方式</option>':""}${Object.entries(modes).map(([id,text])=>
            `<option value="${id}" ${key.schedule_kind===id?"selected":""}>${text}</option>`).join("")}
          </select>
        </label>
        <section id="schedule-weekly" hidden aria-label="每周采集日">
          <div class="plan-row"><strong>每周几采集</strong>
            <div class="plan-tools">${Object.keys(presets).map(label=>`<button type="button" data-week-preset="${label}">${label}</button>`).join("")}</div>
          </div>
          <div class="plan-grid">${weekdays.map((d,i)=>`<button type="button" data-weekday="${i+1}">${d}</button>`).join("")}</div>
        </section>
        <section id="schedule-monthly" hidden aria-label="每月采集日">
          <div class="plan-row"><strong>每月几号采集</strong><button type="button" class="plan-link" id="clear-monthdays">清空</button></div>
          <div class="plan-grid">${Array.from({length:31},(_,i)=>`<button type="button" data-monthday="${i+1}" aria-label="每月 ${i+1} 日">${i+1}</button>`).join("")}
            <button type="button" data-monthday="0">每月最后一天</button>
          </div>
          <p class="plan-hint">当月没有的日期会跳过。月末和所选日期重合时只采集一次。</p>
        </section>
        <section id="schedule-dates" hidden aria-label="指定采集日期">
          <div class="plan-row"><strong>选择日期 <span id="plan-date-count"></span></strong>
            <button type="button" class="plan-link" id="toggle-calendar" aria-controls="plan-calendar" aria-expanded="true">收起日历</button>
          </div>
          <div class="plan-date-layout">
            <div id="plan-calendar">
              <div class="calendar-head">
                <button type="button" aria-label="上个月" id="plan-prev">‹</button>
                <strong aria-live="polite" id="plan-month"></strong>
                <button type="button" id="plan-today">本月</button>
                <button type="button" aria-label="下个月" id="plan-next">›</button>
              </div>
              <div class="plan-grid calendar-week" aria-hidden="true">${weekdays.map(d=>`<span>${d.slice(1)}</span>`).join("")}</div>
              <div class="plan-grid" id="plan-days"></div>
            </div>
            <div class="plan-selections">
              <div class="plan-row"><strong>已选日期</strong><button class="plan-link" id="clear-dates" type="button">清空</button></div>
              <div id="selected-dates"></div>
              <p class="plan-hint">可跨月多选，最多 60 天。最后一次执行后自动结束。</p>
            </div>
          </div>
        </section>
        <label class="field" id="schedule-hours" hidden><span>间隔小时数 · 1 至 720</span>
          <input class="input" id="schedule-interval" type="number" min="1" max="720" value="${key.schedule_kind==="interval"?esc(key.schedule_value):"24"}">
        </label>
        <section id="schedule-time" hidden aria-label="采集时间">
          <div class="plan-row"><strong>采集时间 <span>每天最多 4 次</span></strong>
            <button class="plan-link" type="button" id="add-plan-time">＋ 添加时间</button>
          </div>
          <div id="plan-times"></div>
        </section>
        <div id="plan-preview" role="status" aria-live="polite"></div>
        ${pausedCount?`<label class="inline-check"><input type="checkbox" id="plan-resume">${batch?`同时恢复 ${pausedCount} 个已暂停的关键词`:"保存后恢复监测"}</label>`:""}
        <div class="plan-footer">
          <span id="plan-device"></span>
          <button class="btn" id="cancel-schedule" type="button">取消</button>
          <button class="btn primary" id="save-schedule" type="button">${submitLabel}</button>
        </div>
      </div>`);

    const editor=$("#schedule-editor"), dialog=$("#modal");
    const find=selector=>editor.querySelector(selector);
    const kind=find("#schedule-kind"), save=find("#save-schedule"), preview=find("#plan-preview");
    const active=()=>dialog.open&&editor.isConnected;
    const flip=(set,val)=>set.has(val)?set.delete(val):set.add(val);
    const mark=(btn,on)=>btn.setAttribute("aria-pressed",String(on));

    function updateDays(){
      for(const btn of editor.querySelectorAll("[data-weekday]"))mark(btn,week.has(Number(btn.dataset.weekday)));
      for(const btn of editor.querySelectorAll("[data-week-preset]"))mark(btn,presetFor(week)===btn.dataset.weekPreset);
      for(const btn of editor.querySelectorAll("[data-monthday]"))mark(btn,monthdays.has(Number(btn.dataset.monthday)));
      find("#clear-monthdays").disabled=!monthdays.size;
    }

    function setCalendarOpen(open){
      find("#plan-calendar").hidden=!open;
      const toggle=find("#toggle-calendar");
      toggle.setAttribute("aria-expanded",String(open));
      toggle.textContent=open?"收起日历":"展开日历";
    }

    function renderDates(){
      if(!dates.size)setCalendarOpen(true);
      find("#plan-date-count").textContent=dates.size+" / 60";
      find("#clear-dates").disabled=!dates.size;
      for(const btn of editor.querySelectorAll("[data-date]")){
        const iso=btn.dataset.date;
        mark(btn,dates.has(iso));
        btn.disabled=iso<today||(!dates.has(iso)&&dates.size>=60);
      }
      find("#selected-dates").innerHTML=sorted(dates).map(iso=>`<button type="button" data-remove-date="${iso}" aria-label="移除 ${iso}">${shortDate(iso,year)} ${dayOfWeek(iso)}<span aria-hidden="true">×</span></button>`).join("")
        || '<span class="plan-hint">点击日历中的日期添加</span>';
    }

    function drawMonth(offset=0){
      const [y,m]=month.split("-").map(Number);
      month=monthDate(y,m+offset).toISOString().slice(0,7);
      const [cy,cm]=month.split("-").map(Number);
      const leading=(monthDate(cy,cm).getUTCDay()+6)%7;
      const count=monthDate(cy,cm+1,0).getUTCDate();
      find("#plan-month").textContent=cy+" 年 "+cm+" 月";
      find("#plan-prev").disabled=month<=today.slice(0,7);
      find("#plan-next").disabled=month==="9999-12";
      find("#plan-days").innerHTML='<span></span>'.repeat(leading)+Array.from({length:count},(_,i)=>{
        const iso=month+"-"+pad(i+1);
        return `<button type="button" data-date="${iso}" aria-label="${iso} ${dayOfWeek(iso)}" ${iso===today?'aria-current="date"':""}>${i+1}</button>`;
      }).join("");
      renderDates();
    }

    function renderTimes(){
      find("#add-plan-time").disabled=times.length>=4;
      find("#plan-times").innerHTML=times.map((time,i)=>`<div>
        <input type="time" class="input" ${i===0?'id="schedule-daily"':""} data-time-index="${i}" aria-label="采集时间 ${i+1}" value="${esc(time)}" required>
        ${times.length>1?`<button type="button" data-remove-time="${i}" aria-label="移除时间 ${i+1}">×</button>`:""}
      </div>`).join("");
    }

    function payload(){
      const mode=kind.value;
      if(!mode)throw Error("请选择运行方式。");
      const data={schedule_kind:mode};
      if(mode==="off")return data;
      if(find("#plan-resume")?.checked){
        if(batch)data.resume_paused=true;
        else data.enabled=true;
      }
      if(mode==="interval"){
        const hours=find("#schedule-interval").value;
        if(!hours||+hours<1||+hours>720)throw Error("请输入 1 到 720 之间的间隔小时数。");
        data.schedule_value=hours;
        return data;
      }
      const options={times:[...times].sort()};
      if(mode==="weekly"){
        if(!week.size)throw Error("请选择每周的采集日，可同时选择多天。");
        options.weekdays=sorted(week);
      }else if(mode==="monthly"){
        if(!monthdays.size)throw Error("请选择每月的采集日或每月最后一天。");
        options.monthdays=sorted(monthdays);
      }else if(mode==="dates"){
        if(!dates.size)throw Error("请在日历中选择至少一个采集日期。");
        options.dates=sorted(dates);
      }
      if(times.some(t=>!t))throw Error("请填写完整的采集时间。");
      if(new Set(times).size!==times.length)throw Error("采集时间重复，请修改或移除重复的时刻。");
      return {...data,schedule_value:options.times[0],schedule_options:options};
    }

    function hint(text,invalid=false){
      preview.classList.toggle("plan-error",invalid);
      preview.textContent=text;
      save.disabled=invalid;
    }

    function previewPlan(){
      const current=++revision;
      clearTimeout(timer);
      preview.hidden=!kind.value;
      if(!kind.value){
        save.disabled=true;
        find("#plan-device").textContent="按北京时间执行。";
        return;
      }
      const paused=!key.enabled&&!find("#plan-resume")?.checked;
      find("#plan-device").textContent=kind.value==="off"?"":paused?"当前已暂停，恢复监测后执行。":"需开启本机定时采集，保持浏览器运行并登录。";
      if(batch&&pausedCount){
        find("#plan-device").textContent=kind.value!=="off"&&find("#plan-resume").checked?
          `保存后全部 ${batch.keys.length} 个关键词将启用监测。`:`${pausedCount} 个关键词将保持暂停。`;
      }
      if(kind.value==="off"){
        hint(batch?`将停止这 ${batch.keys.length} 个关键词的定时采集，保留已有数据。`:"仅在手动操作时采集。保存后将停止原有的定时计划。");
        return;
      }
      let plan;
      try{plan=payload();}
      catch(error){hint(error.message,true);return;}
      hint("正在计算采集时间…");
      timer=setTimeout(async()=>{
        if(!active())return;
        try{
          const {upcoming}=await api("/api/schedule/preview",plan);
          if(current!==revision||!active())return;
          const title=paused?"若现在恢复监测":plan.schedule_kind==="interval"?"若现在保存，预计采集时间":"接下来的采集时间";
          preview.innerHTML=`<div class="plan-row"><strong>${title}</strong><span>北京时间</span></div>
            <div class="plan-slots">${upcoming.map(value=>{
              const stamp=new Date(value),iso=dateFormat.format(stamp);
              return `<time datetime="${esc(value)}"><span>${shortDate(iso,year)} ${dayOfWeek(iso)}</span><b>${clock.format(stamp)}</b></time>`;
            }).join("")}</div>`;
        }catch(error){
          // A failed preview must not trap an unchanged plan. Saving revalidates it on the server.
          if(current===revision&&active()){
            hint(error.message);
            preview.classList.add("plan-error");
          }
        }
      },130);
    }

    function changeMode(){
      for(const mode of ["weekly","monthly","dates"])find("#schedule-"+mode).hidden=mode!==kind.value;
      find("#schedule-hours").hidden=kind.value!=="interval";
      find("#schedule-time").hidden=["","off","interval"].includes(kind.value);
      if(find("#plan-resume"))find("#plan-resume").parentElement.hidden=!kind.value||kind.value==="off";
      if(kind.value==="dates")drawMonth();
      updateDays();
      previewPlan();
    }

    kind.onchange=changeMode;
    find("#schedule-interval").oninput=previewPlan;
    if(find("#plan-resume"))find("#plan-resume").onchange=previewPlan;
    find("#plan-times").oninput=event=>{
      times[Number(event.target.dataset.timeIndex)]=event.target.value;
      previewPlan();
    };
    find("#toggle-calendar").onclick=()=>{
      const expand=find("#plan-calendar").hidden;
      setCalendarOpen(expand);
      if(!expand&&dates.size)dialog.scrollTop=dialog.scrollHeight;
    };
    find("#plan-prev").onclick=()=>drawMonth(-1);
    find("#plan-next").onclick=()=>drawMonth(1);
    find("#plan-today").onclick=()=>{month=today.slice(0,7);drawMonth();};
    editor.addEventListener("click",event=>{
      const btn=event.target.closest("button");
      if(!btn||btn.disabled)return;
      const data=btn.dataset;
      if(data.weekPreset)week=new Set(presets[data.weekPreset]);
      else if(data.weekday)flip(week,Number(data.weekday));
      else if(data.monthday)flip(monthdays,Number(data.monthday));
      else if(btn.id==="clear-monthdays")monthdays.clear();
      else if(data.date||data.removeDate||btn.id==="clear-dates"){
        if(data.date)flip(dates,data.date);
        else if(data.removeDate)dates.delete(data.removeDate);
        else dates.clear();
        renderDates();
        if(data.removeDate)(find("[data-remove-date]")||find("#toggle-calendar")).focus({preventScroll:true});
      }else if(btn.id==="add-plan-time"||data.removeTime!==undefined){
        if(btn.id==="add-plan-time")times.push("");
        else times.splice(Number(data.removeTime),1);
        renderTimes();
        const i=Math.min(Number(data.removeTime??times.length-1),times.length-1);
        find(`[data-time-index="${i}"]`).focus();
      }else return;
      updateDays();
      previewPlan();
    });

    find("#cancel-schedule").onclick=()=>dialog.close();
    save.onclick=async()=>{
      if(save.disabled)return;
      ++revision;
      clearTimeout(timer);
      let plan;
      try{plan=payload();}
      catch(error){hint(error.message,true);return;}
      save.disabled=true;
      save.textContent="正在保存…";
      editor.inert=true;
      let result;
      try{
        result=batch?await api("/api/keywords/schedule",{
          ...plan,keyword_ids:batch.keys.map(k=>k.id),created_at:batch.keys.map(k=>k.created_at)
        }):await api("/api/keywords/"+key.id,plan);
      }catch(error){
        editor.inert=false;
        save.textContent=submitLabel;
        hint(error.message);
        preview.classList.add("plan-error");
        preview.scrollIntoView({block:"nearest"});
        return;
      }
      browserCollector.scheduleChanged();
      const returnFocus=active();
      if(returnFocus)dialog.close();
      if(batch){
        batch.onApplied();
        const extra=result.paused?`，其中 ${result.paused} 个仍暂停`:result.resumed?`，已恢复 ${result.resumed} 个关键词`:"";
        toast(`已更新 ${result.updated} 个关键词的采集计划${extra}`);
      }else toast(!key.enabled&&!plan.enabled?"计划已保存，关键词仍处于暂停状态":"采集计划已保存");
      await action(async()=>{
        await refreshState();
        renderKeywordList();
        if(returnFocus&&!dialog.open)$(batch?"#keyword-select-all":`[data-schedule="${key.id}"]`)?.focus({preventScroll:true});
      });
    };
    dialog.addEventListener("close",()=>{clearTimeout(timer);++revision;},{once:true});
    dialog.scrollTop=0;
    renderTimes();
    changeMode();
    kind.focus({preventScroll:true});
  }

  return {open,openBatch,summary};
})();
