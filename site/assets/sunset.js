const menu=document.querySelector('.menu'),nav=document.querySelector('#nav');
menu?.addEventListener('click',()=>{const b=nav.classList.toggle('open');menu.setAttribute('aria-expanded',String(b));menu.textContent=b?'Close':'Menu'});
nav?.addEventListener('click',e=>{if(e.target.closest('a')&&menu){nav.classList.remove('open');menu.setAttribute('aria-expanded','false');menu.textContent='Menu'}});
const preview=document.querySelector('.show-sample'),result=document.querySelector('#result-preview');
preview?.addEventListener('click',()=>{const show=result.hidden;result.hidden=!show;preview.setAttribute('aria-expanded',String(show));preview.textContent=show?'Hide sample result':'See sample result'});
document.querySelector('.close-result')?.addEventListener('click',()=>{result.hidden=true;preview.setAttribute('aria-expanded','false');preview.textContent='See sample result';preview.focus()});
const form=document.querySelector('#download-form'),field=document.querySelector('#video-url'),status=document.querySelector('#form-status'),notice=document.querySelector('#service-notice');
const groups={instagram:['instagram.com','www.instagram.com'],facebook:['facebook.com','www.facebook.com','m.facebook.com'],tiktok:['tiktok.com','www.tiktok.com'],twitter:['twitter.com','www.twitter.com','mobile.twitter.com','x.com','www.x.com'],pinterest:['pinterest.com','www.pinterest.com']};
function message(text){status.textContent=text;status.hidden=false}
function apiOrigin(){
 const raw=document.body.dataset.apiBase||'';
 if(!raw)return '';
 const u=new URL(raw);
 if(u.protocol!=='https:'||u.username||u.password||u.port||u.pathname!=='/'||u.search||u.hash)throw Error('Download service is not configured.');
 return u.origin;
}
form?.addEventListener('submit',async e=>{
 e.preventDefault();
 const button=form.querySelector('button[type="submit"]');
 let url,api;
 try{
  url=new URL(field.value.trim());
  const selected=document.body.dataset.platform||'';
  const allowed=selected?groups[selected]:Object.values(groups).flat();
  if(url.protocol!=='https:'||url.username||url.password||url.port||!allowed?.includes(url.hostname))throw Error();
 }catch{message('Enter a full HTTPS link to one public video from a supported platform. Expand short links first.');return}
 if(!document.querySelector('#permission')?.checked){message('Confirm you have permission to download this video.');return}
 try{api=apiOrigin()}catch(err){message(err.message);return}
 button.disabled=true;message('Checking the download service…');
 const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),85000);
 try{
  const health=await fetch(api+'/api/health',{signal:controller.signal,cache:'no-store'});
  if(!health.ok||!(await health.json()).downloads_enabled){message('Download service is not enabled yet.');return}
  if(notice)notice.textContent='Download only videos you own or have permission to save.';
  message('Preparing your video… Please keep this page open.');
  const resp=await fetch(api+'/api/prepare',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({url:url.href,platform:document.body.dataset.platform||'',permission:true}),signal:controller.signal,cache:'no-store'});
  const d=await resp.json();
  if(!resp.ok){throw Error(typeof d.detail==='string'?d.detail:'The video could not be prepared.')}
  if(d.format!=='MP4'||!Number.isSafeInteger(d.bytes)||d.bytes<1||d.bytes>50*1048576||!/^\/api\/file\/[A-Za-z0-9_-]{32}$/.test(d.download_path))throw Error('Invalid download response.');
  message('MP4 ready ('+(d.bytes/1048576).toFixed(1)+' MB). Download within 10 minutes.');
  const a=document.createElement('a');a.href=api+d.download_path;a.textContent='Download MP4';a.className='api-save';a.rel='noopener';status.append(a);
  a.addEventListener('click',()=>{a.textContent='Download started';},{once:true});
 }catch(err){message(err.name==='AbortError'?'The request timed out. Please try again.':err.message==='Failed to fetch'?'Download service is not available yet.':err.message||'Download service unavailable.')}
 finally{clearTimeout(timeout);button.disabled=false}
});
if(form&&notice){
 try{const api=apiOrigin();fetch(api+'/api/health',{cache:'no-store'}).then(r=>r.ok?r.json():null).then(d=>{if(d?.downloads_enabled)notice.textContent='Download only videos you own or have permission to save.'}).catch(()=>{})}catch{}
}
