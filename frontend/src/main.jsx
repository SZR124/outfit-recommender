import React,{useState,useLayoutEffect,useRef} from 'react';
import {createRoot} from 'react-dom/client';
import {MapPin,Plane,CloudSun,Sun,CloudRain,CloudSnow,Cloud,Footprints,Bike,House,Mountain,ChevronRight,Check,UserRound} from 'lucide-react';
import './main.css';
import {packingLayout} from './packing.mjs';
const qs=(s,r=document)=>r.querySelector(s);
const all=(s,r=document)=>[...r.querySelectorAll(s)];
const read=(e)=>e?.textContent.trim()||'';
const assets='/static/img/travel/';
function links(selector){return all(selector).map(a=>({href:a.getAttribute('href'),value:a.dataset.value,label:read(a),current:a.hasAttribute('aria-current')}))}
function sourceData(){
 const sky=qs('.sky'), fb=qs('#fb'), root=qs('#travel-root');
 if(!sky||!fb||!root)return null;
 const looks=all('#outfitRest .look').map((look,i)=>{
  const rows=all('.pieces li',look), images=[...qs('template',look).content.children];
  return {title:look.dataset.title,label:read(qs('.alt-switch label:nth-child('+(i+1)+') span')),description:qs('.alt-switch label:nth-child('+(i+1)+')')?.getAttribute('title')||'',items:images.map((im,k)=>{
   let name=read(qs('b',rows[k]));let cat=im.dataset.category||decodeURIComponent(im.getAttribute('src').split('/').pop().replace(/\.(svg|webp)$/,''));return {name,category:cat,layer:im.dataset.garment,itemId:im.dataset.id,src:im.getAttribute('src'),fallback:im.dataset.fallback,detail:read(qs('small',rows[k])),clo:read(qs('span',rows[k]))}
  }),total:read(qs('.total',look)),remark:read(qs('.note',look))};
 });
 if(!looks.length)return null;
 return {sky:sky.dataset.sky,date:sky.dataset.travelDate,city:read(qs('.loc-name')),temp:read(qs('.hero-metrics strong')),weather:read(qs('.hero-metrics b')),metrics:read(qs('.hero-metrics>div')),days:links('.daynav a'),activities:links('.activity nav a'),looks,guest:root.dataset.isGuest==='true',count:root.dataset.wardrobeCount,root,legacy:fb,loc:qs('.loc-wrap'),status:qs('#locStatus'),response:qs('.response'),raw:qs('.raw'),guestNode:qs('.guest'),tips:all('.selection .tip,.selection .note-warn')};
}
const weatherIcons={sun:Sun,cloud:CloudSun,rain:CloudRain,snow:CloudSnow};
const activityIcons={walking:Footprints,cycling:Bike,sitting:House,standing:Mountain};
const activityNames={walking:'步行通勤',cycling:'骑行',sitting:'室内',standing:'轻度活动'};
const categories=new Set(['无袖背心','短袖T恤','长袖T恤','衬衫','保暖内衣','薄毛衣','针织开衫','卫衣','抓绒衣','厚毛衣','薄夹克','牛仔外套','风衣','冲锋衣','棉服/薄羽绒服','大衣','厚羽绒服','短裤','薄长裤','运动裤','牛仔裤','加绒裤','凉鞋','运动鞋','靴子','雪地靴']);
// All standard garments use the dedicated drawn category, never a photo or
// a different clothing category. Custom or missing categories have an honest blank.
function Garment({item,className='',style={}}) {
 const packed=className==='packed';
 const stem=encodeURIComponent(item.category.replaceAll('/','-'));
 const upright=categories.has(item.category)?assets+'garments/'+stem+'.webp':null;
 const illustrated=packed&&upright?assets+'folded/'+stem+'.webp':upright;
 const [src,setSrc]=useState(illustrated);
 React.useEffect(()=>setSrc(illustrated),[illustrated]);
 if(!src)return <span style={style} className={'travel-garment no-art '+className} role="img" aria-label={item.category+'暂无插画'}><span>暂无插画<br/>{item.category}</span></span>;
 return <img aria-hidden="true" alt="" className={'travel-garment '+className} src={src} style={style} onError={()=>setSrc(src!==upright?upright:null)}/>;
}
// Compute a real comparison, never repeat the entire outfit. Pair replaced
// units within their layer; if the id is unavailable (guest fixtures), use the
// exact category, layer and displayed name. Preserve additions/removals.
function garmentIdentity(item){
 const id=item.itemId;
 return id&&id!=='None'&&id!=='null'?item.layer+':'+id:item.layer+':'+item.category+':'+item.name;
}
function outfitDifference(base,alternate){
 const layers=[...new Set([...base.items,...alternate.items].map(x=>x.layer))];
 const changes=[];
 for(const layer of layers){
  const prev=base.items.filter(x=>x.layer===layer);
  const next=alternate.items.filter(x=>x.layer===layer);
  const removed=prev.filter(x=>!next.some(y=>garmentIdentity(x)===garmentIdentity(y)));
  const added=next.filter(x=>!prev.some(y=>garmentIdentity(x)===garmentIdentity(y)));
  while(removed.length&&added.length)changes.push({kind:'swap',before:removed.shift(),after:added.shift()});
  removed.forEach(item=>changes.push({kind:'remove',before:item}));
  added.forEach(item=>changes.push({kind:'add',after:item}));
 }
 return changes;
}
function changeText(change){
 if(change.kind==='remove')return '移除 '+change.before.name;
 if(change.kind==='add')return '新增 '+change.after.name;
 return '换成 '+(change.before.name===change.after.name?'另一件'+change.after.name:change.after.name);
}
function OptionCard({current,look,index,base,choose}){
 const changes=current?[]:outfitDifference(base,look);
 const visuals=changes.filter(d=>d.after).slice(0,2);
 return <button type="button" className={'travel-option-card'+(current?' is-current':'')} aria-pressed={current} onClick={()=>choose(index)} aria-label={current?'当前搭配 '+look.title:'备选方案 '+String(index+1)+' '+(changes.map(changeText).join('，')||'衣物无变化')}>
  <span className="travel-choice" aria-hidden="true">{current&&<Check size={13}/>}</span>
  {current?<div className="travel-option-current"><strong>当前搭配</strong><span>{look.title}</span><small>{look.items.length} 件单品 · 已选方案 {String(index+1).padStart(2,'0')}</small></div>:
   <div className="travel-option-diff">
    <div className="travel-option-text"><b>备选方案 {String(index+1).padStart(2,'0')}</b>
    {changes.length?<ul className="travel-change-list">{changes.map((change,i)=><li key={i} data-kind={change.kind}><span>{changeText(change)}</span></li>)}</ul>:<p className="travel-identical">衣物无变化{look.description?' · '+look.description:''}</p>}
    </div>
    {visuals.length>0&&<div className="travel-diff-art" aria-hidden="true">{visuals.map((change,i)=><Garment key={i} item={change.after} className="difference-garment"/>)}</div>}
   </div>}
 </button>;
}
function DateLabel({date}) {
 const m=date?.match(/^(\d{4})-(\d\d)-(\d\d)/);
 if(!m)return <span>{date||'出行日期'}</span>;
 const dt=new Date(Number(m[1]),Number(m[2])-1,Number(m[3]));return <span>{dt.getMonth()+1}月{dt.getDate()}日 <em>{'周'+'日一二三四五六'[dt.getDay()]}</em></span>;
}
function Diary({data:d}){
 const [selected,setSelected]=useState(Math.max(0,all('input[name=chose_index]').findIndex(r=>r.checked)));
 const locRef=useRef(null),feedbackRef=useRef(null),principlesRef=useRef(null),principlesBody=useRef(null);
 const feedbackHeading=useRef(null),feedbackButton=useRef(null);
 const [feedbackSide,setFeedbackSide]=useState('front');
 const [feedbackState,setFeedbackState]=useState('idle');
 const [feedbackMessage,setFeedbackMessage]=useState('');
 const posting=useRef(false);
 const hasOpened=useRef(false);
 const c=d.looks[selected]||d.looks[0];
 const weatherArt=d.weather.includes('雾')?'fog':(/多云|大部晴朗/.test(d.weather)?'partly':d.sky);
 const activityOrder=['walking','cycling','sitting','standing'];
 const activities=[...d.activities].sort((a,b)=>activityOrder.indexOf(a.value)-activityOrder.indexOf(b.value));
 const clo=[...c.total.matchAll(/(\d+(?:\.\d+)?)\s*clo/g)].map(m=>Number(m[1]));
 const closeness=clo.length>=2&&clo[1]>0?Math.max(0,Math.min(5,Math.round((1-Math.abs(clo[0]-clo[1])/clo[1])*5))):null;
 useLayoutEffect(()=>{
  locRef.current.append(d.loc,d.status);
  const cityToggle=qs('.loc-toggle',d.loc);if(cityToggle){cityToggle.setAttribute('aria-label','选择城市：'+d.city);cityToggle.title='当前：'+d.city+'，点击切换城市';}
  if(d.response&&feedbackRef.current){feedbackRef.current.append(d.response);d.response.open=true;const summary=qs('summary',d.response);if(summary)summary.hidden=true;}
  if(d.raw&&principlesBody.current){principlesBody.current.append(d.raw);d.raw.open=true;const summary=qs('summary',d.raw);if(summary)summary.hidden=true;}
  document.body.classList.add('travel-ready');
  if(document.fonts){document.fonts.load('24px LeeeafHei','穿搭日刊出发日记本日搭配').then(faces=>{if(faces.length&&document.fonts.check('24px LeeeafHei','穿搭日刊'))document.body.classList.add('travel-ink-font')}).catch(()=>{});}
  const restore=()=>setSelected(Math.max(0,all('input[name=chose_index]').findIndex(r=>r.checked)));
  window.addEventListener('pageshow',restore);
  return ()=>window.removeEventListener('pageshow',restore);
 },[]);
 function choose(i){if(i<0||i>=d.looks.length||posting.current)return;setSelected(i);const r=all('input[name=chose_index]')[i]; if(r){r.checked=true;r.dispatchEvent(new Event('change',{bubbles:true}));}}
 React.useEffect(()=>{
  if(!d.response||!d.legacy)return;
  const form=d.legacy;
  const submit=async event=>{
   // Native validation has already run. Intercept only this actual feedback
   // form and retain its CSRF, rec_id, chosen candidate and all real inputs.
   event.preventDefault();event.stopPropagation();
   if(posting.current)return;
   const button=qs('button[type=submit]',d.response);
   const payload=new FormData(form);
   posting.current=true;setFeedbackState('submitting');setFeedbackMessage('');
   if(button){button.disabled=true;button.setAttribute('aria-busy','true');button.textContent='正在提交…';}
   try{
    const result=await fetch(form.action,{method:'POST',body:payload,credentials:'same-origin',cache:'no-store',redirect:'follow',headers:{Accept:'text/html'}});
    const html=await result.text();
    const page=new DOMParser().parseFromString(html,'text/html');
    const confirmedMessage=all('[data-flash]',page).map(read).find(message=>message.includes('反馈已记录'));
    const verified=result.ok&&result.redirected&&new URL(result.url).origin===location.origin&&confirmedMessage;
    if(!verified){
      const serverMessage=all('[data-flash]',page).map(read).find(Boolean);
      throw new Error(serverMessage||'服务器未确认反馈成功，请确认网络、登录状态后再试。');
    }
    setFeedbackMessage(confirmedMessage.replace(/^\[(?:OK|!)\]\s*/,''));
    setFeedbackState('confirmed');setFeedbackSide('front');
   }catch(error){
    setFeedbackState('error');setFeedbackMessage(error instanceof TypeError?'连接中断，尚不能确认反馈是否已记录；请核对后再试。':String(error.message||'提交未获确认，请稍后再试。'));
   }finally{
    posting.current=false;
    if(button){button.disabled=false;button.removeAttribute('aria-busy');button.textContent='提交反馈';}
   }
  };
  form.addEventListener('submit',submit);
  return ()=>form.removeEventListener('submit',submit);
 },[d.legacy,d.response]);
 React.useEffect(()=>{
  if(!hasOpened.current)return;
  const focus=feedbackSide==='back'?feedbackHeading.current:feedbackButton.current;
  focus?.focus({preventScroll:true});
 },[feedbackSide]);
 function openFeedback(){if(!d.response||posting.current)return;hasOpened.current=true;setFeedbackState('idle');setFeedbackMessage('');setFeedbackSide('back');}
 function closeFeedback(){if(posting.current)return;setFeedbackState('idle');setFeedbackMessage('');setFeedbackSide('front');}
 const slots=packingLayout(c.items);
 const selectedDiff=selected===0?[]:outfitDifference(d.looks[0],c);
 const warmth=clo.length>=2&&clo[1]>0?(clo[0]+0.12<clo[1]?'天气偏冷，现有搭配可能不够保暖。':clo[0]-0.25>clo[1]?'活动时可能偏暖，可以适当减层。':'这套搭配接近今天的保暖需求。'):null;
 function slot(i){const r=slots[i];return {left:r.x+'%',top:r.y+'%',width:r.w+'%',height:r.h+'%'}}
 return <div className="travel-diary" data-ready="true" data-weather={d.sky}>
 <div className="travel-top">
  <aside className="travel-left">
   <div className="travel-intro"><h2><span><img src={assets+'title-departure.webp'} alt="" aria-hidden="true"/><span className="travel-lettering">出发日记：</span></span></h2><p>出门之前，<br/>先把今天的穿搭收进行李。</p></div>
   <section className="travel-ticket" aria-label="天气出发凭证">
    <div className="travel-ticket-head"><b>BOARDING TICKET　/　出发凭证</b><Plane size={36} strokeWidth={1.7} aria-hidden="true"/></div>
    <div className="travel-date"><DateLabel date={d.date}/></div>
    <div className="travel-weather"><div ref={locRef} className="travel-location"></div><strong className="travel-temp" aria-label={d.temp}><span>{d.temp.replace(/°$/,"")}</span><sup aria-hidden="true">°</sup></strong><span>{d.weather}</span><img className="weather-icon" src={assets+'weather-'+weatherArt+'.webp'} alt="" aria-hidden="true"/></div>
    <div className="travel-metrics">{d.metrics.startsWith(d.weather)?d.metrics.slice(d.weather.length).trim():d.metrics}</div>
   </section>
   <div className="travel-scenery" aria-hidden="true"></div>
   <section className="travel-controls"><div><b>出行日期</b><nav aria-label="查看日期" className="travel-days">{d.days.map(a=><a key={a.value} href={a.href} data-value={a.value} aria-current={a.current?'date':undefined}>{a.label}</a>)}</nav></div>
    <div><b>出行活动</b><nav aria-label="活动强度" className="travel-activities">{activities.map(a=>{const Icon=activityIcons[a.value]||Footprints;return <a key={a.value} href={a.href} data-value={a.value} title={a.label} aria-current={a.current?'true':undefined}><Icon size={23} strokeWidth={1.8}/>{activityNames[a.value]||a.label}</a>})}</nav></div>
   </section>
  </aside>
  <section className="travel-hero" aria-label={c.title}>
   <div className="travel-case"><img alt="" className="travel-suitcase" src={assets+'suitcase.webp'}/>
   {c.items.map((item,i)=><Garment key={selected+'-'+item.category+'-'+i} item={item} className="packed" style={{...slot(i),'--pack-delay':(i*22)+'ms'}}/>)}
    <span className="travel-tag" title={d.city} aria-label={d.city}>{Array.from(d.city).length>5?Array.from(d.city).slice(0,4).join('')+'…':d.city}</span>
   </div>
   <div className="travel-selector" aria-label="行李箱搭配切换">
    <div className="travel-selector-row"><button type="button" className="travel-select-arrow" aria-label="上一套搭配" disabled={selected===0||posting.current} onClick={()=>choose(selected-1)}>‹</button>
    <div className="travel-select-track" role="group" aria-label="搭配方案">{d.looks.map((look,i)=><button type="button" className="travel-select-option" key={i} aria-pressed={selected===i} disabled={posting.current} onClick={()=>choose(i)} title={look.title} aria-label={'方案 '+(i+1)+' '+look.title}>{String(i+1).padStart(2,'0')}</button>)}</div>
    <button type="button" className="travel-select-arrow" aria-label="下一套搭配" disabled={selected===d.looks.length-1||posting.current} onClick={()=>choose(selected+1)}>›</button></div>
    <p className="travel-select-caption" aria-live="polite">{selected===0?'推荐搭配':selectedDiff.length?selectedDiff.map(changeText).join(' · '):'备选搭配'}<span>{selected+1}/{d.looks.length}</span></p>
   </div>
   <div className="travel-capt"><small>类别插画 · {d.guest?'系统预置':'你的'}衣柜 {d.count} 件</small></div>
  </section>
  <aside className="travel-notebook" data-side={feedbackSide} aria-label="本日搭配与穿着反馈">
   <div className="travel-note-face travel-note-front" aria-hidden={feedbackSide!=='front'} inert={feedbackSide!=='front'}>
   <h2><span><img src={assets+'title-outfit.webp'} alt="" aria-hidden="true"/><span className="travel-lettering">本日搭配</span></span></h2>
   <ol className="travel-checklist">{c.items.map((item,i)=><li key={item.category+'-'+i}><span className="travel-checklayer">{item.detail}</span><div><strong>{item.name}</strong></div></li>)}</ol>
   {warmth&&<p className="travel-warmth">{warmth}</p>}
   {d.response&&<button type="button" className="travel-feedback" ref={feedbackButton} onClick={openFeedback} aria-expanded={feedbackSide==='back'} aria-controls="travel-note-feedback">穿着反馈 <ChevronRight size={24}/></button>}
   {d.guest&&<p className="travel-guest"><a href="/auth/login">登录</a>后使用自己的衣柜</p>}
   {d.raw&&<button id="travel-principles-button" className="travel-principles-link" type="button" onClick={()=>principlesRef.current?.showModal()}>推荐原理</button>}
   {feedbackState==='confirmed'&&<div className="travel-stamp" role="status"><Check size={18} aria-hidden="true"/><span>反馈已记录</span><small>{feedbackMessage}</small></div>}
   </div>
   {d.response&&<div className="travel-note-face travel-note-back" id="travel-note-feedback" aria-hidden={feedbackSide!=='back'} inert={feedbackSide!=='back'} onKeyDown={e=>{if(e.key==='Escape'&&!posting.current)closeFeedback()}}>
    <div className="travel-feedback-head"><button type="button" className="travel-feedback-back" onClick={closeFeedback} disabled={feedbackState==='submitting'} aria-label="返回本日搭配">‹ 返回</button><h2 tabIndex={-1} ref={feedbackHeading}>穿着反馈</h2></div>
    <p className="travel-feedback-selection">当前方案 · {c.title}</p>
    <div className="travel-feedback-slot" ref={feedbackRef}></div>
    {feedbackState==='error'&&<p role="alert" className="travel-feedback-error">{feedbackMessage}</p>}
   </div>}
  </aside>
 </div>
 {d.raw&&<dialog ref={principlesRef} className="travel-principles-dialog" id="travel-principles-dialog" aria-labelledby="travel-principles-heading"><div className="travel-principles-heading"><h2 id="travel-principles-heading">推荐原理</h2><button type="button" onClick={()=>principlesRef.current?.close()} aria-label="关闭推荐原理">关闭</button></div><p>以下为原始推荐模型及天气数据，仅供深入了解。</p><div ref={principlesBody}></div></dialog>}
 </div>
}
const d=sourceData();if(d)createRoot(d.root).render(<Diary data={d}/>);
