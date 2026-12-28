import React,{useState,useLayoutEffect,useRef} from 'react';
import {createRoot} from 'react-dom/client';
import {Check,ChevronDown} from 'lucide-react';
import './main.css';

import {packingLayout,SCENE_WIDTH,SCENE_HEIGHT,VOLUME_ART} from './packing.mjs';
import {INK_ART_RATIO} from './ink-art.mjs';
const qs=(s,r=document)=>r.querySelector(s);
const all=(s,r=document)=>[...r.querySelectorAll(s)];
const read=(e)=>e?.textContent.trim()||'';
const assets='/static/img/travel/';
// Approved art is default, with a local-only visual proof switch and a config rollback.
const localVisualProof=new URLSearchParams(location.search).get('ink_preview')==='1' && ['localhost','127.0.0.1'].includes(location.hostname);
const inkPreview=document.body.dataset.inkArt==='1'||localVisualProof;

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


const activityNames={walking:'步行通勤',cycling:'骑行',sitting:'室内',standing:'轻度活动'};
const categories=new Set(['无袖背心','短袖T恤','长袖T恤','衬衫','保暖内衣','薄毛衣','针织开衫','卫衣','抓绒衣','厚毛衣','薄夹克','牛仔外套','风衣','冲锋衣','棉服/薄羽绒服','大衣','厚羽绒服','短裤','薄长裤','运动裤','牛仔裤','加绒裤','凉鞋','运动鞋','靴子','雪地靴']);
// All standard garments use the dedicated drawn category, never a photo or
// a different clothing category. Custom or missing categories have an honest blank.
function Garment({item,className='',style={},footprint=null}) {
 const packed=className.includes('packed')&&item.layer!=='footwear';
 const stem=encodeURIComponent(item.category.replaceAll('/','-'));
 const upright=categories.has(item.category)?assets+'hanging/'+stem+'.webp?v=folio1':null;
 const illustrated=inkPreview&&INK_ART_RATIO[item.category]?assets+'ink-proof/folded/'+stem+'.webp':packed&&upright&&VOLUME_ART[item.category]?assets+'volume/'+stem+'.webp?v=folio1':upright;
 const [src,setSrc]=useState(illustrated);
 React.useEffect(()=>setSrc(illustrated),[illustrated]);
 if(!src)return <span style={style} className={'travel-garment no-art '+className} role="img" aria-label={item.category+'暂无插画'}><span>暂无插画<br/>{item.category}</span></span>;
 return <img aria-hidden="true" alt="" className={'travel-garment '+className} data-footprint={footprint?JSON.stringify(footprint):undefined} src={src} style={style} onError={()=>setSrc(src!==upright?upright:null)}/>;
}
function DateLabel({date}) {
 const m=date?.match(/^(\d{4})-(\d\d)-(\d\d)/);
 if(!m)return <span>{date||'出行日期'}</span>;
 const dt=new Date(Number(m[1]),Number(m[2])-1,Number(m[3]));return <span>{date} <em>{'周'+'日一二三四五六'[dt.getDay()]}</em></span>;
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
 const day = d.days.find(a=>a.current);
 const activity=activitiesLabel(d.activities.find(a=>a.current));
 function activitiesLabel(a){return activityNames[a?.value]||a?.label||'选择'}
 const activityOrder=['walking','cycling','sitting','standing'];
 const activities=[...d.activities].sort((a,b)=>activityOrder.indexOf(a.value)-activityOrder.indexOf(b.value));
 const clo=[...c.total.matchAll(/(\d+(?:\.\d+)?)\s*clo/g)].map(m=>Number(m[1]));
 const closeness=clo.length>=2&&clo[1]>0?Math.max(0,Math.min(5,Math.round((1-Math.abs(clo[0]-clo[1])/clo[1])*5))):null;
 useLayoutEffect(()=>{
  locRef.current.append(d.loc,d.status);
  const cityToggle=qs('.loc-toggle',d.loc);if(cityToggle){cityToggle.setAttribute('aria-label','选择城市：'+d.city);cityToggle.title='当前：'+d.city+'，点击切换城市';}
  if(d.response&&feedbackRef.current){feedbackRef.current.append(d.response);d.response.open=true;const summary=qs('summary',d.response);if(summary)summary.hidden=true;}
  if(d.raw&&principlesBody.current){principlesBody.current.append(d.raw);d.raw.open=true;const summary=qs('summary',d.raw);if(summary)summary.hidden=true;}
  document.body.classList.add('travel-ready','editorial-composition');
  if(document.fonts){document.fonts.load('24px LeeeafHei','穿搭日刊出发日记本日搭配').then(faces=>{if(faces.length&&document.fonts.check('24px LeeeafHei','穿搭日刊'))document.body.classList.add('travel-ink-font')}).catch(()=>{});}
  const close=e=>all('.editorial-journey details[open]').forEach(a=>{if(e.key==='Escape'||e.type==='click'&&!a.contains(e.target))a.open=false});
  document.addEventListener('click',close);document.addEventListener('keydown',close);
  const restore=()=>setSelected(Math.max(0,all('input[name=chose_index]').findIndex(r=>r.checked)));
  window.addEventListener('pageshow',restore);
  return ()=>{window.removeEventListener('pageshow',restore);document.removeEventListener('click',close);document.removeEventListener('keydown',close)};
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
 const slots=packingLayout(c.items,inkPreview);
 const warmth=clo.length>=2&&clo[1]>0?(clo[0]+0.12<clo[1]?'天气偏冷，现有搭配可能不够保暖。':clo[0]-0.25>clo[1]?'活动时可能偏暖，可以适当减层。':'这套搭配接近当天的保暖需求。'):null;
 function slot(i){const r=slots[i];return {left:r.x/SCENE_WIDTH*100+'%',top:r.y/SCENE_HEIGHT*100+'%',width:r.w/SCENE_WIDTH*100+'%',height:r.h/SCENE_HEIGHT*100+'%',transform:'matrix('+r.transform.join(',')+',0,0)',zIndex:r.z,'--packed-left':r.x/SCENE_WIDTH*100+'%','--packed-top':r.y/SCENE_HEIGHT*100+'%','--packed-width':r.w/SCENE_WIDTH*100+'%','--packed-height':r.h/SCENE_HEIGHT*100+'%'}}
 const groups = [
  ['上装',c.items.filter(i=>['inner','mid'].includes(i.layer)).reverse()],
  ['外层',c.items.filter(i=>i.layer==='outer')],
  ['下装',c.items.filter(i=>i.layer==='bottom')],
  ['鞋履',c.items.filter(i=>i.layer==='footwear')],
  ['其他',c.items.filter(i=>!['inner','mid','outer','bottom','footwear'].includes(i.layer))]
 ].filter(([,items])=>items.length);
 // Anchor each leader on its packed garment. The ink is a transparent scan.
 const tips={
  '衬衫':'轻便好叠穿，\n方便室内外换装。','薄毛衣':'细针织保暖，\n适合叠穿。','厚毛衣':'蓬松保暖，\n留些活动余量。','薄长裤':'轻巧舒适，\n走动更自在。','牛仔裤':'结实耐穿，\n适合日常出行。','加绒裤':'内侧加绒，\n双腿更暖和。','运动鞋':'轻盈缓震，\n适合长时间行走。','雪地靴':'包裹脚踝，\n足下多一层暖意。','靴子':'护住脚踝，\n挡住凉风。'
 };
 const notes=['轻便贴身，\n穿在最里层。','叠穿保暖，\n方便随时增减。','罩在最外面，\n进屋可脱下。','搭配上装，\n留足活动空间。','从脚下开始，\n轻松出门。'];
 function annotation(item,i){
  const r=slots[i];
  if(r.stack===0&&slots.some(a=>a.column===r.column&&a.stack>0))return null;

  const role=r.shoe?3:item.layer==='bottom'?2:r.column;
  const [x,y,ax,ay,ink]=[[4.5,49,14,51,'forward'],[inkPreview?61:50.4,inkPreview?10.7:14,inkPreview?60.4:49.9,inkPreview?15.5:19,inkPreview?'down':'steep'],[74,21,74,26,'down'],[57,81,66,86,'up']][role];
  const tx=(r.x+r.w*[.28,.44,.42,.23][role])/SCENE_WIDTH*100;
  const ty=(r.y+r.h*[.36,.22,.38,.84][role])/SCENE_HEIGHT*100;
  return <React.Fragment key={i}>
    <div className="editorial-callout" style={{left:x+'%',top:y+'%'}}>
      {item.category}
      <small>{tips[item.category]||notes[['inner','mid','outer','bottom','footwear'].indexOf(item.layer)]}</small>
    </div>
    <img className="editorial-leader" src={assets+'folio/'+ink+'.webp'} alt="" style={{left:Math.min(ax,tx)+'%',top:Math.min(ay,ty)+'%',width:Math.abs(tx-ax)+'%',height:Math.abs(ty-ay)+'%'}}/>
  </React.Fragment>
 }
 return <div className="travel-diary editorial-diary" data-ready="true" data-weather={d.sky} data-ink={inkPreview?"true":"false"}>
 {localVisualProof&&<p className="ink-proof-label">本地验证 · 全部26种衣物与天气已使用新画风</p>}
 <div className="travel-top editorial-spread">
  <header className="travel-intro editorial-heading">
   <h2><span className="editorial-title"><img src={assets+'folio/lettering.webp'} alt="今日出发。为你的旅行，准备一套刚刚好的穿搭。"/></span></h2>
  </header>
  <section className="editorial-weather travel-ticket" aria-label="今日天气与行程">
    <div className="travel-date"><DateLabel date={d.date}/></div>
    <div className="travel-weather">
     <div ref={locRef} className="travel-location" data-long={d.city.length>2}></div>
     <strong className="travel-temp" aria-label={d.temp}>{d.temp.replace(/°$/,"")}°C</strong>
     <img className="weather-icon" src={assets+(inkPreview?'ink-proof/weather/':'folio/weather-')+weatherArt+'.webp'} alt={d.weather} title={d.metrics}/>
    </div>
    <div className="editorial-journey">
      <details name="journey"><summary>行程：<span>{day?.label||'选择日期'}</span></summary>
      <nav aria-label="查看日期" className="travel-days">{d.days.map(a=><a key={a.value} href={a.href} data-value={a.value} aria-current={a.current?'date':undefined}>{a.label}</a>)}</nav></details>
      <img src={assets+'folio/divider.webp'} alt="" width="5" height="29"/>
      <details name="journey" className="editorial-activity"><summary>活动：<span>{activity}</span><ChevronDown size="0.75em" aria-hidden="true"/></summary><nav aria-label="活动强度" className="travel-activities">{activities.map(a=><a key={a.value} href={a.href} data-value={a.value} title={a.label} aria-current={a.current?'true':undefined}>{activitiesLabel(a)}</a>)}</nav></details>
    </div>
  </section>
  <figure className="travel-hero editorial-art" aria-label={c.title}>
   <div className="travel-case editorial-artboard">
    <img src={assets+(inkPreview?'ink-proof/':'folio/')+'case.webp'} alt="" className="editorial-case-picture" aria-hidden="true"/>
    {c.items.map((item,i)=><Garment key={selected+'-'+i} item={item} className={'packed'+(slots[i].shoe?' shoes':'')} style={slot(i)} footprint={slots[i].corners}/>)}
    <img src={assets+(inkPreview?'ink-proof/':'folio/')+'rim.webp'} alt="" aria-hidden="true" className="editorial-case-lip"/>
    <div className="editorial-callouts" aria-hidden="true">{c.items.map(annotation)}</div>
   </div>
   <div className="travel-selector editorial-index" role="group" aria-label="搭配方案">
     {d.looks.map((look,i)=><button type="button" className="travel-select-option" key={i} aria-pressed={selected===i} disabled={posting.current} onClick={()=>choose(i)} title={look.title} aria-label={'方案 '+(i+1)+' '+look.title}>{String(i+1).padStart(2,'0')}</button>)}
   </div>
   <figcaption className="sr-only">衣物类别示意 · {d.guest?'系统预置':'你的衣柜 '+d.count+' 件'}</figcaption>
  </figure>
  <aside className="travel-notebook editorial-notes" data-side={feedbackSide} aria-label="本日搭配与穿着反馈">
   <div className="travel-note-face travel-note-front" aria-hidden={feedbackSide!=='front'} inert={feedbackSide!=='front'}>
   <h2>{day?.value==='tomorrow'?'明日':day?.value==='yesterday'?'昨日':'今日'}推荐穿搭</h2>
   <ol className="travel-checklist" aria-live="polite">{groups.map(([label,items])=><li key={label}>
     <small>{label}：</small><strong>{items.map(a=>a.name).join(' + ')}{items.length>1&&label==='上装'?'（叠穿）':''}</strong>
   </li>)}<li><small>适用：</small>{day?.label} · {activity} · {d.temp}C</li></ol>
   <div className="comfort" title={closeness===null?c.total:'温暖舒适度 '+closeness+' / 5 · '+c.total}>
    {d.city}，{d.weather}。{d.metrics.replace(d.weather,'').trim().replace(/\s*体感/,'，体感')}。{warmth}
   </div>
   <div className="editorial-actions">
   {d.raw&&<button id="travel-principles-button" className="travel-principles-link" type="button" onClick={()=>principlesRef.current?.showModal()}>推荐原理</button>}
   {d.response&&<button type="button" id="editorial-feedback-button" className="travel-feedback" ref={feedbackButton} onClick={openFeedback} aria-expanded={feedbackSide==='back'} aria-controls="travel-note-feedback">穿着反馈 <img src={assets+"ink-ui/icon-arrow.webp"} alt=""/></button>}
   </div>
   {d.guest&&<p className="travel-guest"><a href="/auth/login">登录</a>后使用自己的衣柜</p>}
   {feedbackState==='confirmed'&&<div className="travel-stamp" role="status"><Check size={18} aria-hidden="true"/><span>反馈已记录</span><small>{feedbackMessage}</small></div>}
   </div>
   {d.response&&<div className="travel-note-face travel-note-back" id="travel-note-feedback" aria-hidden={feedbackSide!=='back'} inert={feedbackSide!=='back'} onKeyDown={e=>{if(e.key==='Escape'&&!posting.current)closeFeedback()}}>
    <div className="travel-feedback-head"><button type="button" className="travel-feedback-back" onClick={closeFeedback} disabled={feedbackState==='submitting'} aria-label="返回本日搭配">返回</button><h2 tabIndex={-1} ref={feedbackHeading}>穿着反馈</h2></div>
    <p className="travel-feedback-selection">当前方案 · {c.title}</p>
    <div className="travel-feedback-slot" ref={feedbackRef}></div>
    {feedbackState==='error'&&<p role="alert" className="travel-feedback-error">{feedbackMessage}</p>}
   </div>}
  </aside>
 </div>
 {d.raw&&<dialog ref={principlesRef} className="travel-principles-dialog" id="travel-principles-dialog" aria-labelledby="travel-principles-heading"><div className="travel-principles-heading"><h2 id="travel-principles-heading">推荐原理</h2><button type="button" onClick={()=>principlesRef.current?.close()} aria-label="关闭推荐原理">关闭</button></div><p>{c.remark||"推荐依据与气象数据"}</p>{d.tips.map((tip,i)=><p className="tip" key={i}>{read(tip)}</p>)}<div ref={principlesBody}></div></dialog>}
 </div>
}
const d=sourceData();if(d)createRoot(d.root).render(<Diary data={d}/>);
