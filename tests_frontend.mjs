import assert from 'node:assert/strict';
import vm from 'node:vm';
import fs from 'node:fs';
const code=fs.readFileSync(new URL('./site/assets/sunset.js',import.meta.url),'utf8');
async function run({enabled,permission=true,url='https://www.instagram.com/reel/TEST123/',platform='instagram',badResponse=false}){
 const requests=[],handlers={};
 const status={hidden:true,textContent:'',links:[],append(a){this.links.push(a)}};
 const field={value:url},check={checked:permission},button={disabled:false};
 const form={addEventListener(k,fn){handlers[k]=fn},querySelector(){return button}};
 const elements={'#download-form':form,'#video-url':field,'#permission':check,'#form-status':status};
 const document={body:{dataset:{platform}},querySelector:s=>elements[s]??null,createElement:()=>({addEventListener(){}})};
 const fetch=async(path,opts)=>{requests.push([path,opts]);return {ok:true,json:async()=>path.endsWith('/health')?{downloads_enabled:enabled}:{format:'MP4',bytes:100,download_path:badResponse?'https://evil.example/file':'/api/file/'+'A'.repeat(32)}}};
 vm.runInNewContext(code,{document,fetch,URL,AbortController,setTimeout,clearTimeout,Number,Error});
 await handlers.submit({preventDefault(){}});
 return {requests,status,button};
}
let r=await run({enabled:false});assert.equal(r.requests.length,1);assert.match(r.status.textContent,/not enabled/);
r=await run({enabled:true,permission:false});assert.equal(r.requests.length,0);assert.match(r.status.textContent,/permission/);
r=await run({enabled:true,url:'https://instagram.com.evil.example/reel/a'});assert.equal(r.requests.length,0);
r=await run({enabled:true,badResponse:true});assert.match(r.status.textContent,/Invalid download/);assert.equal(r.status.links.length,0);
r=await run({enabled:true});assert.equal(r.requests.length,2);assert.equal(JSON.parse(r.requests[1][1].body).platform,'instagram');assert.equal(r.status.links[0].href,'/api/file/'+'A'.repeat(32));assert.equal(r.button.disabled,false);
console.log('Frontend: 5 mocked integration scenarios passed.');
