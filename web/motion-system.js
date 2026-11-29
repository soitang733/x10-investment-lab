'use strict';
(() => {
  const canMove=()=>!document.body.classList.contains('x10-motion-off')&&typeof Element.prototype.animate==='function';
  const animate=(element,keyframes,options)=>{if(!element||!canMove())return;try{const player=element.animate(keyframes,{duration:240,easing:'cubic-bezier(.22,1,.36,1)',fill:'none',...options});player.id='x10-motion';}catch{}};
  function revealView(view){if(!canMove())return;const section=document.getElementById(view);if(!section||section.hidden)return;[...section.children].filter(element=>!element.hidden).slice(0,8).forEach((element,index)=>animate(element,[{opacity:.68,transform:'translateY(5px)'},{opacity:1,transform:'translateY(0)'}],{duration:190,delay:Math.min(index*18,72)}));}
  function ripple(event){if(!canMove()||event.button!==0)return;const button=event.target.closest('button,.button,[role="button"]');if(!button||button.disabled||button.getAttribute('aria-disabled')==='true'||button.closest('.segment'))return;const rect=button.getBoundingClientRect(),size=Math.max(rect.width,rect.height)*2.15,dot=document.createElement('span');dot.className='x10-ripple';dot.style.width=dot.style.height=`${size}px`;dot.style.left=`${event.clientX-rect.left}px`;dot.style.top=`${event.clientY-rect.top}px`;button.append(dot);dot.addEventListener('animationend',()=>dot.remove(),{once:true});}
  const valueSelectors=['.metric strong','.hero-quote strong','.stock-price','.breadth-numbers b','.index-tile strong','#connection','#badge'],previous=new WeakMap();
  function pulseValues(root=document){root.querySelectorAll?.(valueSelectors.join(',')).forEach(element=>{const value=element.textContent.trim(),old=previous.get(element);previous.set(element,value);if(old!==undefined&&old!==value&&canMove()){element.classList.remove('x10-value-pulse');void element.offsetWidth;element.classList.add('x10-value-pulse');element.addEventListener('animationend',()=>element.classList.remove('x10-value-pulse'),{once:true});}});}
  const animatedHosts=['index-ribbon','market-movers','watchlist','positions','trades','rankings','alert-list','alert-rules','financials-table','comparison-statistics'];
  function watchHost(host){if(!host||host.dataset.motionObserved)return;host.dataset.motionObserved='true';new MutationObserver(records=>{for(const record of records)for(const added of record.addedNodes)if(added.nodeType===1)animate(added,[{opacity:.01,transform:'translateY(6px)'},{opacity:1,transform:'none'}],{duration:200});pulseValues(host);}).observe(host,{childList:true,subtree:false});}
  function observe(){animatedHosts.forEach(id=>watchHost(document.getElementById(id)));pulseValues();}
  document.addEventListener('pointerdown',ripple,{passive:true});
  window.addEventListener('x10:view',event=>requestAnimationFrame(()=>{observe();revealView(event.detail?.view);}));
  window.addEventListener('x10:stock-quote',()=>requestAnimationFrame(()=>pulseValues(document.getElementById('stock'))));
  new MutationObserver(()=>pulseValues()).observe(document.querySelector('main'),{subtree:true,childList:true,characterData:true});
  observe();requestAnimationFrame(()=>revealView(location.hash.slice(1)||'overview'));
  window.X10Motion={revealView,pulseValues,reduced:()=>document.body.classList.contains('x10-motion-off')};
})();
