// Guida: scelta del sistema, avvio del download, copia di comandi e prompt. Senza JavaScript tutte le sezioni restano visibili.
{
const $$=(s,r=document)=>[...r.querySelectorAll(s)],it=document.documentElement.lang==='it',L=(a,b)=>it?a:b;
const ua=navigator.userAgent,phone=/Android|iPhone|iPad|Mobile/.test(ua)||(/Mac/.test(ua)&&navigator.maxTouchPoints>1);
const q=new URLSearchParams(location.search),ids=$$('.case').map(x=>x.id),hash=()=>location.hash.slice(1);
const show=id=>{const el=document.getElementById(id),box=el.closest('[data-group]');
  $$('.case',box).forEach(x=>{x.hidden=x!==el;if(x.hidden)$$('video',x).forEach(v=>v.pause())});
  $$('.tabs a').forEach(a=>{const t=a.hash.slice(1);if(t===id)a.setAttribute('aria-current','true');else if(box.querySelector('#'+t))a.removeAttribute('aria-current')});};
const found=/Windows/.test(ua)?'win':/Mac/.test(ua)?'mac':/Linux/.test(ua)&&!phone?'lin':'win';
const os=['win','mac','lin'].includes(q.get('os'))?q.get('os'):found;
show(os);show('foto');if(ids.includes(hash()))show(hash());
$$('.tabs a').forEach(a=>a.addEventListener('click',e=>{e.preventDefault();show(a.hash.slice(1));history.replaceState(null,'',location.pathname+a.hash)}));
addEventListener('hashchange',()=>{if(ids.includes(hash())){show(hash());document.getElementById(hash()).scrollIntoView()}});
const started=id=>{const s=document.querySelector('#'+id+' .get p');if(s){s.setAttribute('role','status');s.textContent=L('Il download è partito. Non lo vedi? Premi di nuovo il pulsante. Intanto guarda il video qui sotto.','Your download has started. Don’t see it? Press the button again. Watch the video below while you wait.')}};
$$('a[data-dl]').forEach(a=>a.addEventListener('click',()=>started(a.closest('.case').id)));
if(q.get('dl')){history.replaceState(null,'',location.pathname+'?os='+os);
  const a=document.querySelector('#'+os+' a[data-dl]');if(a&&!phone){started(os);location.href=a.href}}
const copy=async(b)=>{const src=document.getElementById(b.dataset.copy),out=b.closest('[data-box]').querySelector('.said');
  try{await navigator.clipboard.writeText(src.textContent);out.textContent=b.dataset.ok}
  catch(e){getSelection().selectAllChildren(src);out.textContent=L('Testo selezionato. Ora copialo.','Text selected. Now copy it.')}};
$$('[data-copy]').forEach(b=>b.addEventListener('click',()=>copy(b)));
$$('video').forEach(v=>v.addEventListener('play',()=>$$('video').forEach(o=>o!==v&&o.pause())));
}
