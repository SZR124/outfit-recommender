// Progressive enhancement: native form submission and details remain usable.
(() => {
  const shell=document.querySelector('.comic-wardrobe'),manual=document.querySelector('#manual');
  if(!shell||!manual)return;
  const summary=manual.querySelector('summary'),shade=document.querySelector('#wardrobeDrawerShade'),trigger=shell.querySelector('[data-open-wardrobe]'),select=document.querySelector('#categorySelect'),image=document.querySelector('#wardrobePreview'),label=document.querySelector('#wardrobePreviewLabel');
  if(!summary||!shade||!trigger||!select)return;
  shell.classList.add('is-comic-ready');document.body.classList.add('comic-wardrobe-active');
  trigger.setAttribute('aria-controls','manual');trigger.setAttribute('aria-expanded','false');
  function update(){
    const open=manual.open;shade.hidden=!open&&!activeEdit;trigger.setAttribute('aria-expanded',String(open));
    summary.textContent=open?'关闭 · 添加衣物':'添加衣物';
    if(open){manual.setAttribute('role','dialog');manual.setAttribute('aria-modal','true');manual.setAttribute('aria-label','添加衣物');requestAnimationFrame(()=>select.focus({preventScroll:true}));}
    else{manual.removeAttribute('role');manual.removeAttribute('aria-modal');manual.removeAttribute('aria-label');if(!activeEdit)trigger.focus({preventScroll:true});}
  }
  let activeEdit=null;
  function closeEdit(){if(activeEdit)activeEdit.details.open=false;}
  if(shell.classList.contains('ink-wardrobe-proof'))document.addEventListener('keydown',e=>{if(e.key==='Escape'&&activeEdit){e.preventDefault();closeEdit();}});
  trigger.onclick=()=>{closeEdit();manual.open=true};
  shade.onclick=()=>{if(activeEdit)closeEdit();else manual.open=false};
  manual.addEventListener('toggle',update);
  manual.addEventListener('keydown',e=>{
    if(!manual.open)return;
    if(e.key==='Escape'){e.preventDefault();manual.open=false;return;}
    if(e.key==='Tab'){
      const focus=[...manual.querySelectorAll('summary,button,input,select,textarea,a[href]')].filter(x=>!x.disabled&&x.getClientRects().length&&x.tabIndex>=0);
      if(!focus.length)return;
      if(e.shiftKey&&document.activeElement===focus[0]){e.preventDefault();focus.at(-1).focus()}
      else if(!e.shiftKey&&document.activeElement===focus.at(-1)){e.preventDefault();focus[0].focus()}
    }
  });
  select.addEventListener('change',()=>{
    const option=select.selectedOptions[0],name=option?.textContent.trim();
    if(!select.value){image.src='/static/img/travel/empty-hanger.webp';label.textContent='挑选一件衣物';return}
    image.src=option.dataset.inkArt||'/static/img/travel/hanging/'+encodeURIComponent(name.replaceAll('/','-'))+'.webp?v=folio1';label.textContent=name;
  });

  // Each card owns its original form nodes. Portaling a form avoids clipping
  // inside the illustrated shelf without duplicating or changing POST routes.
  shell.querySelectorAll('details.nick-edit').forEach(details=>{
    const summary=details.querySelector('summary'),panel=details.querySelector('.nick-panel');
    if(!summary||!panel)return;
    const close=document.createElement('button');close.type='button';close.className='comic-edit-close';close.textContent='关闭';
    panel.querySelector('.nick-head')?.append(close);close.onclick=()=>{details.open=false};
    function closePanel(){
      if(panel.parentElement!==details)details.append(panel);
      panel.classList.remove('is-portal');panel.removeAttribute('role');panel.removeAttribute('aria-modal');panel.removeAttribute('aria-label');
      if(activeEdit?.details===details){activeEdit=null;shade.hidden=!manual.open;summary.focus({preventScroll:true})}
    }
    details.addEventListener('toggle',()=>{
      if(!details.open){closePanel();return;}
      manual.open=false;
      if(activeEdit&&activeEdit.details!==details)activeEdit.details.open=false;
      activeEdit={details,panel};panel.classList.add('is-portal');panel.setAttribute('role','dialog');panel.setAttribute('aria-modal','true');panel.setAttribute('aria-label','编辑衣物');
      document.body.append(panel);shade.hidden=false;requestAnimationFrame(()=>close.focus({preventScroll:true}));
    });
    panel.addEventListener('keydown',e=>{
      if(e.key==='Escape'){e.preventDefault();details.open=false;return;}
      if(e.key!=='Tab')return;
      const focus=[...panel.querySelectorAll('button,input,select,textarea,a[href]')].filter(x=>!x.disabled&&x.tabIndex>=0&&x.getClientRects().length);
      if(!focus.length)return;
      if(e.shiftKey&&document.activeElement===focus[0]){e.preventDefault();focus.at(-1).focus()}
      else if(!e.shiftKey&&document.activeElement===focus.at(-1)){e.preventDefault();focus[0].focus()}
    })
  });

  const info=shell.querySelector('#pieceInfo');
  if(info){
    const query=shell.querySelector('#findItem'), filter=shell.querySelector('#filterItems');
    const overview=shell.querySelector('#overview'), actions=info.querySelector('#pieceActions');
    const inkProof=shell.classList.contains('ink-wardrobe-proof'), layerFilter=shell.querySelector('#filterLayer');
    let pinned=null,hovering=null;
    const lists=[...shell.querySelectorAll('.layer-panel .list')];
    const tabs=[...shell.querySelectorAll('.layer-tab')];
    const cards=[...shell.querySelectorAll('.comic-wardrobe-card')];
    const captions=shell.querySelector('#wardrobeCaptionStrip');
    const status=shell.querySelector('#comicShelfStatus'), arrows=[...shell.querySelectorAll('[data-shelf-delta]')];
    const activePanel=()=>{const tab=tabs.find(t=>t.getAttribute('aria-selected')==='true');const panel=tab&&document.getElementById(tab.getAttribute('aria-controls'));return panel&&!panel.hidden?panel:lists.find(l=>!l.closest('.layer-panel').hidden)?.closest('.layer-panel')};
    const activeLists=()=>lists.filter(l=>l.closest('.layer-panel')===activePanel());
    const matching=list=>list?[...list.children].filter(c=>!c.hidden):[];
    const active=()=>{const rows=activeLists();return rows.includes(selected?.parentElement)?selected.parentElement:rows.find(l=>matching(l).length)||rows[0]};
    const reduced=matchMedia('(prefers-reduced-motion: reduce)');
    let selected=null, compact=false, captionSignature='';
    shell.querySelector('.find-clothes').hidden=false;
    shell.classList.add('room');
    info.hidden=false;
    function choose(card,persist=true){
      if(persist)pinned=card;
      if(selected){
        selected.querySelector('.pick').setAttribute('aria-pressed','false');
        selected.querySelector('.item-name').append(actions.querySelector('details'));
        selected.append(actions.querySelector('.item-actions'));
      }
      selected=card;
      info.querySelector('dl').hidden=!card;
      info.querySelector('h3').textContent=card?card.dataset.name:'没有匹配衣物';
      if(!card)return;
      const d=card.dataset;
      card.querySelector('.pick').setAttribute('aria-pressed','true');
      const category=d.category+(d.ordinal?' '+d.ordinal:'');
      const fields={
        kind:inkProof&&d.name===category?d.kind:d.kind+' · '+category,
        tier:d.tier,
        props:d.props.trim()||(inkProof?'':'—'),
        feedback:d.feedback?d.feedback+' 次':'',
        status:card.classList.contains('is-off')?'已停用':'已启用'
      };
      info.querySelectorAll('dd').forEach(dd=>{
        dd.textContent=fields[dd.dataset.field];
        dd.hidden=dd.previousElementSibling.hidden=!dd.textContent;
      });
      actions.append(card.querySelector('details'),card.querySelector('.item-actions'));
      actions.querySelector('summary').textContent='编辑衣物';
      if(persist)try {sessionStorage.setItem('journal-piece',d.key)} catch {}
    }
    // Distribute the occupied rod space: every side-facing garment yields
    // a little space, unlike pushing only the adjacent sleeve over its neighbor.
    // Cards retain logical scroll cells, while their art and captions share
    // the recomputed centres. The original three painted angles remain intact.
    const isHanging=list=>inkProof&&!compact&&list?.closest('.layer-panel')?.dataset.layer==='hanging';
    function visibleRail(list){
      const port=list.getBoundingClientRect();
      return matching(list).map(card=>({card,box:card.getBoundingClientRect()})).map(({card,box})=>({card,x:(box.left+box.right)/2,width:box.width})).filter(v=>v.x>=port.left&&v.x<=port.right);
    }
    function setRailShift(card,shift){
      const value=Math.round(shift*100)/100+'px';
      if(card.style.getPropertyValue('--rail-nudge')!==value)card.style.setProperty('--rail-nudge',value);
      if(card.dataset.railSqueezed!=='true')card.dataset.railSqueezed='true';
    }
    function squeezeRail(list,selectedCard){
      if(!isHanging(list)||!selectedCard)return;
      const row=visibleRail(list),idx=row.findIndex(v=>v.card===selectedCard);
      const visible=new Set(row.map(v=>v.card));
      for(const c of matching(list))if(!visible.has(c)){c.style.removeProperty('--rail-nudge');delete c.dataset.railSqueezed;}
      if(idx<0)return;
      const stage=selectedCard.querySelector('.turn-stage');
      if(!stage)return;
      const port=list.getBoundingClientRect(),pad=4,maxWidth=port.width-2*pad;
      const front=Math.min(stage.offsetWidth,maxWidth),cell=row[idx].width;
      // A partly filled rack does not stretch its contents to the wall;
      // a full rack shares the remaining length equally between hanging sides.
      const span=Math.min(maxWidth,Math.max(row.length*cell,front+(row.length-1)*cell*.86));
      const midpoint=(row[0].x+row.at(-1).x)/2;
      const start=Math.max(port.left+pad,Math.min(port.right-pad-span,midpoint-span/2));
      const side=row.length>1?(span-front)/(row.length-1):0;
      row.forEach((v,i)=>{
        const target=row.length===1?Math.max(port.left+pad+front/2,Math.min(port.right-pad-front/2,v.x)):
          start+(i<idx?(i+.5)*side:i===idx?idx*side+front/2:(i-.5)*side+front);
        setRailShift(v.card,target-v.x);
      });
    }
    function resetRail(){
      cards.forEach(c=>{c.style.removeProperty('--rail-nudge');delete c.dataset.railSqueezed;});
    }
    function present(card){
      if(!inkProof)return;
      const list=card?.parentElement;
      cards.forEach(c=>{c.classList.remove('is-forward','space-left','space-right');});
      resetRail();
      if(!card||!isHanging(list))return;
      const items=matching(list),index=items.indexOf(card);
      card.classList.add('is-forward');
      items[index-1]?.classList.add('space-left');items[index+1]?.classList.add('space-right');
      squeezeRail(list,card);
    }
    function visualRailTarget(list,x){
      const row=visibleRail(list);
      const front=row.find(v=>v.card.classList.contains('is-forward'));
      if(front){
        const r=front.card.querySelector('.turn-stage').getBoundingClientRect();
        if(x>=r.left&&x<=r.right)return front.card;
      }
      return row.reduce((best,v)=>{
        const stage=v.card.querySelector('.turn-stage');
        if(!stage)return best;
        const r=stage.getBoundingClientRect(),distance=Math.abs((r.left+r.right)/2-x);
        return !best||distance<best.distance?{card:v.card,distance}:best;
      },null)?.card;
    }
    function handleRailHover(event,list){
      if(!isHanging(list)||event.pointerType!=='mouse'||activeEdit)return;
      const target=visualRailTarget(list,event.clientX);
      if(!target||target===hovering)return;
      hovering=target;choose(target,false);present(target);update();
    }
    function clearRailHover(list,event){
      if(!isHanging(list)||event.pointerType!=='mouse'||hovering?.parentElement!==list||activeEdit)return;
      hovering=null;present(null);
      if(pinned&&!pinned.hidden&&activeLists().includes(pinned.parentElement))choose(pinned,false);
      update();
    }
    function showHangingNames(list){
      const row=visibleRail(list),signature='rail|'+row.map(v=>v.card.dataset.key).join(',');
      captions.hidden=false;
      if(signature!==captionSignature){
        captions.replaceChildren(...row.map(v=>captionButton(v.card)));
        captionSignature=signature;
      }
      captions.dataset.railCaptions='true';
      captions.style.setProperty('--caption-share','100%');
      const left=captions.getBoundingClientRect().left;
      const centers=row.map(v=>v.x+(parseFloat(v.card.style.getPropertyValue('--rail-nudge'))||0));
      [...captions.querySelectorAll('button')].forEach((el,i)=>{
        el.style.setProperty('--caption-x',Math.round((centers[i]-left)*100)/100+'px');
        const gap=Math.min(i?centers[i]-centers[i-1]:Infinity,i<centers.length-1?centers[i+1]-centers[i]:Infinity);
        el.style.setProperty('--caption-width',(Number.isFinite(gap)?Math.max(36,Math.min(96,gap-4)):96)+'px');
      });
      updateCaptionSelection();
      return row.map(v=>v.card);
    }
    function shortName(card){return inkProof?({"薄毛衣":"毛衣","牛仔外套":"牛仔衣","棉服/薄羽绒服":"薄羽绒","厚羽绒服":"厚羽绒","保暖内衣":"保暖衣","无袖背心":"背心","针织开衫":"开衫","短袖T恤":"短袖","长袖T恤":"长袖"}[card.dataset.category]||card.dataset.category):card.dataset.name}
    function captionButton(card){
      const el=document.createElement('button');el.type='button';el.className='wardrobe-caption';el.textContent=shortName(card);
      el.title=card.dataset.name;el.setAttribute('aria-label',card.dataset.name);el.dataset.key=card.dataset.key;
      el.onclick=()=>{choose(card);present(card);reveal(card);update()};return el;
    }
    function updateCaptionSelection(){captions.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',String(selected?.dataset.key===b.dataset.key)))}
    function showNames(items,first,columns){
      if(!captions)return;
      captions.hidden=compact;delete captions.dataset.railCaptions;if(compact)return;
      captions.style.setProperty('--visible-columns',Math.max(1,columns));
      const visible=items.slice(first,first+columns),signature='single|'+visible.map(c=>c.dataset.key).join(',');
      if(signature!==captionSignature){captions.replaceChildren(...visible.map(captionButton));captionSignature=signature}
      updateCaptionSelection();
    }
    function measure(list){
      const items=matching(list),box=list.getBoundingClientRect(),cell=items[0]?.getBoundingClientRect();
      const columns=cell?.width?Math.max(1,Math.round(box.width/cell.width)):1;
      const first=cell&&cell.height&&cell.width?(compact?Math.floor((list.scrollTop+1)/cell.height)*columns:Math.floor((list.scrollLeft+1)/cell.width)):0;
      const rows=compact&&cell?.height?Math.max(1,Math.round(box.height/cell.height)):1;
      const short=items.length<=columns&&!compact;list.dataset.short=String(short);
      return {list,items,columns,first,rows,short,
        range:items.length?(first+1)+'–'+Math.min(items.length,first+columns*rows)+' / '+items.length:'0 / 0'};
    }
    // Number siblings once so filtering or scrolling never renames an item.
    // The garment and caption share the same button, focus target and scroll offset.
    if(inkProof){
      const groups=new Map();
      for(const card of shell.querySelectorAll('#panel-lower .comic-wardrobe-card')){
        const d=card.dataset;
        d.shelfName=Array.from(d.name).length<=4?d.name:shortName(card);
        const key=d.originalLayer+'|'+d.shelfName;
        if(!groups.has(key))groups.set(key,[]);
        groups.get(key).push(card);
      }
      for(const siblings of groups.values()){
        if(siblings.length<2)continue;
        // Preserve distinct short numbers from names such as “通勤鞋 02”.
        const numbers=siblings.map(c=>c.dataset.name.match(/(?:^|\D)(\d{1,3})$/)?.[1]||'');
        const unique=new Set(numbers).size===siblings.length;
        siblings.forEach((card,i)=>{card.dataset.ordinal=unique?numbers[i]:String(i+1)});
      }
    }
    function update(){
      const lists=activeLists();if(!lists.length)return;
      shell.dataset.shelfLayer=activePanel().dataset.layer;
      const measured=lists.map(measure);
      if(!compact&&shell.dataset.shelfLayer==='hanging'){
        for(const list of lists){
          const stage=list.querySelector('.turn-stage');
          if(stage)list.style.setProperty('--rail-tail',Math.ceil(stage.offsetWidth/2)+'px');
          const port=list.getBoundingClientRect();
          for(const card of matching(list)){
            const r=card.getBoundingClientRect(),centre=(r.left+r.right)/2;
            card.dataset.railHidden=String(centre<port.left||centre>port.right);
          }
        }
        const forward=shell.querySelector('.is-forward');
        if(forward)squeezeRail(forward.parentElement,forward);
      }
      if(inkProof&&shell.dataset.shelfLayer==='lower'){
        captions.hidden=true;
        const range=measured.map(m=>(m.list.dataset.shelfRow==='bottom'?'下装 ':'鞋履 ')+m.range).join(' · ');
        if(status.textContent!==range)status.textContent=range;
        arrows[0].disabled=measured.every(m=>(compact?m.list.scrollTop:m.list.scrollLeft)<2);
        arrows[1].disabled=measured.every(m=>(compact?m.list.scrollTop:m.list.scrollLeft)+2>=(compact?m.list.scrollHeight-m.list.clientHeight:m.list.scrollWidth-m.list.clientWidth));
        return;
      }
      const m=measured[0],list=m.list;
      let range=m.range;
      if(isHanging(list)){
        const shown=showHangingNames(list);
        if(shown.length)range=(m.items.indexOf(shown[0])+1)+'–'+(m.items.indexOf(shown.at(-1))+1)+' / '+m.items.length;
      }else{
        if(inkProof&&captions)captions.style.setProperty('--caption-share',m.short?100*m.items.length/m.columns+'%':'100%');
        showNames(m.items,m.first,inkProof&&m.items.length<m.columns?m.items.length:m.columns);
      }
      if(status.textContent!==range)status.textContent=range;
      const edge=compact?list.scrollTop:list.scrollLeft;
      arrows[0].disabled=edge<2;
      arrows[1].disabled=edge+2>=(compact?list.scrollHeight-list.clientHeight:list.scrollWidth-list.clientWidth);
    }
    function reveal(card){
      if(!card)return;
      card.scrollIntoView({inline:'nearest',block:'nearest',behavior:'instant'});
    }
    function refresh(restore=false){
      const rows=activeLists();if(!rows.length)return;
      const items=rows.flatMap(matching);
      let preferred;
      if(restore)try{preferred=sessionStorage.getItem('journal-piece')}catch{}
      choose(items.find(c=>c.dataset.key===preferred)||items.find(c=>c===selected)||items[0]);
      update();
      if(restore&&preferred)reveal(selected);
    }
    cards.forEach(card=>{
      const pick=document.createElement('button');
      pick.type='button';pick.className='pick';pick.setAttribute('aria-pressed','false');
      pick.title=card.dataset.name;pick.setAttribute('aria-label',card.dataset.name+(card.classList.contains('is-off')?'，已停用':''));
      const thumbnail=card.querySelector('.thumbnail');
      if(inkProof && card.dataset.turnSprite){
        const stage=document.createElement('span');stage.className='turn-stage';
        thumbnail.classList.add('turn-front');stage.append(thumbnail);
        for(const angle of ['mid','side']){
          const img=document.createElement('img');img.alt='';img.className='turn-'+angle;
          img.src='/static/img/travel/ink-proof/wardrobe/'+encodeURIComponent(card.dataset.turnSprite)+'-'+angle+'.webp?v='+encodeURIComponent(document.body.dataset.assetVersion||'2026-12-29INK9');
          stage.append(img);
        }
        pick.append(stage,card.querySelector('.nick-view'));
      }else pick.append(thumbnail,card.querySelector('.nick-view'));
      if(inkProof&&card.closest('#panel-lower')){
        const name=document.createElement('span');
        name.className='shelf-name';
        name.textContent=card.dataset.shelfName;
        if(card.dataset.ordinal){
          const number=document.createElement('small');
          number.textContent=' '+card.dataset.ordinal;
          name.append(number);
          pick.setAttribute('aria-label',pick.getAttribute('aria-label')+'，'+name.textContent);
        }
        pick.prepend(name);
      }
      card.prepend(pick);
      let touch=false;
      pick.addEventListener('pointerdown',e=>{touch=e.pointerType==='touch'});
      pick.onclick=e=>{
        const target=isHanging(card.parentElement)&&e.detail!==0?visualRailTarget(card.parentElement,e.clientX)||card:card;
        if(inkProof&&touch&&pinned===target&&target.classList.contains('is-forward')&&e.detail!==0){
          actions.querySelector('details').open=true;touch=false;return;
        }
        choose(target);present(target);update();touch=false;
      };
      if(inkProof){
        pick.addEventListener('pointerenter',e=>{
          if(e.pointerType!=='mouse'||compact||activeEdit||isHanging(card.parentElement))return;
          hovering=card;choose(card,false);present(card);update();
        });
        pick.addEventListener('pointerleave',e=>{
          if(e.pointerType!=='mouse'||hovering!==card||activeEdit||isHanging(card.parentElement))return;
          hovering=null;present(null);
          if(pinned&&!pinned.hidden&&activeLists().includes(pinned.parentElement))choose(pinned,false);
          update();
        });
        pick.addEventListener('focus',()=>{if(pick.matches(':focus-visible')){choose(card);present(card);update();}});
      }
      pick.onkeydown=e=>{
        const items=matching(card.parentElement),i=items.indexOf(card);
        const to={ArrowLeft:i-1,ArrowRight:i+1,Home:0,End:items.length-1}[e.key];
        if(to===undefined)return;
        e.preventDefault();if(!items[to])return;
        choose(items[to]);present(items[to]);items[to].querySelector('button').focus({preventScroll:true});reveal(items[to]);update();
      };
    });
    function narrow(){
      const key=query.value.trim().toLocaleLowerCase();
      for(const c of cards){
        c.hidden=!(c.dataset.name+' '+c.dataset.category).toLocaleLowerCase().includes(key)||
          (!!filter.value&&c.classList.contains('is-off')!==(filter.value==='no')) ||
          (!!layerFilter?.value&&c.parentElement.closest('.layer-panel').dataset.layer==='hanging'&&c.dataset.originalLayer!==layerFilter.value);
      }
      lists.forEach(list=>list.scrollTo(0,0));
      tabs.forEach(tab=>{const panel=document.getElementById(tab.getAttribute('aria-controls'));tab.querySelector('.n').textContent=lists.filter(l=>l.closest('.layer-panel')===panel).flatMap(matching).length});
      const first=tabs.findIndex(tab=>Number(tab.querySelector('.n').textContent)>0);
      if(first>=0&&!activeLists().some(l=>matching(l).length))tabs[first].click();
      refresh();
    }
    query.oninput=filter.onchange=narrow;if(layerFilter)layerFilter.onchange=narrow;
    overview.onclick=()=>{
      compact=!compact;shell.classList.toggle('compact',compact);
      overview.setAttribute('aria-pressed',String(compact));
      overview.textContent=compact?'挂架视图':'紧凑总览';
      reveal(selected);update();
    };
    arrows.forEach(b=>b.onclick=()=>{
      const dir=Number(b.dataset.shelfDelta);
      for(const list of activeLists())list.scrollBy({left:compact?0:dir*list.clientWidth,top:compact?dir*list.clientHeight:0,behavior:reduced.matches?'instant':'smooth'});
    });
    const observer=new MutationObserver(()=>refresh());
    lists.forEach(list=>{
      list.addEventListener('pointermove',e=>handleRailHover(e,list),{passive:true});
      list.addEventListener('pointerleave',e=>clearRailHover(list,e));
      list.addEventListener('scroll',update,{passive:true});
      list.addEventListener('scrollend',()=>{
        if(!activeLists().includes(list)||selected?.parentElement!==list||compact||activeEdit)return;
        const box=list.getBoundingClientRect(), current=selected.getBoundingClientRect();
        if(current.right<=box.left+2||current.left>=box.right-2){
          const next=matching(list)[Math.round(list.scrollLeft/current.width)];
          if(next){choose(next);update();}
        }
      });
    });
    // lookbook.js restores the active tab in a later deferred script. Observing
    // that initial switch would store its first item over the edited item.
    function restoreSelection(){
      refresh(true);
      shell.querySelectorAll('.layer-panel').forEach(panel=>{
        observer.observe(panel,{attributes:true,attributeFilter:['hidden']});
      });
    }
    addEventListener('resize',update);
    if(document.readyState==='complete')restoreSelection();
    else document.addEventListener('DOMContentLoaded',restoreSelection,{once:true});
  }

  if(image)image.onerror=()=>{if(!image.src.endsWith('empty-hanger.webp'))image.src='/static/img/travel/empty-hanger.webp'};
})();
