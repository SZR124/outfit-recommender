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
    image.src='/static/img/travel/garments/'+encodeURIComponent(name.replaceAll('/','-'))+'.webp';label.textContent=name;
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

  // Browse a single row of clothes inside the actual illustrated rail.
  // All items stay in the accessible DOM; a swipe, trackpad or labeled button
  // scrolls to the next complete set without cutting a second row in half.
  const shelfStatus=document.querySelector('#comicShelfStatus'),shelfButtons=[...shell.querySelectorAll('[data-shelf-delta]')];
  const lists=[...shell.querySelectorAll('.layer-panel .list')];
  function activeList(){return lists.find(list=>!list.closest('.layer-panel').hidden)||lists[0]}
  function shelfUpdate(){
    const list=activeList();if(!list||!shelfStatus)return;
    const cards=[...list.querySelectorAll('.comic-wardrobe-card')],bounds=list.getBoundingClientRect();
    const visible=cards.map((card,i)=>({i,rect:card.getBoundingClientRect()})).filter(({rect})=>rect.right>bounds.left+2&&rect.left<bounds.right-2);
    shelfStatus.textContent=visible.length?('第 '+(visible[0].i+1)+'–'+(visible.at(-1).i+1)+' 件 / 共 '+cards.length+' 件'):'共 '+cards.length+' 件';
    shelfButtons.forEach(btn=>btn.disabled=Number(btn.dataset.shelfDelta)<0?list.scrollLeft<2:list.scrollLeft+list.clientWidth>=list.scrollWidth-2);
  }
  lists.forEach(list=>list.addEventListener('scroll',shelfUpdate,{passive:true}));
  shelfButtons.forEach(btn=>btn.onclick=()=>{const list=activeList();if(list)list.scrollBy({left:Number(btn.dataset.shelfDelta)*list.clientWidth,behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'})});
  shell.querySelectorAll('.layer-tab').forEach(tab=>tab.addEventListener('click',()=>requestAnimationFrame(shelfUpdate)));
  addEventListener('resize',shelfUpdate);requestAnimationFrame(shelfUpdate);
  if(image)image.onerror=()=>{if(!image.src.endsWith('empty-hanger.webp'))image.src='/static/img/travel/empty-hanger.webp'};
})();
