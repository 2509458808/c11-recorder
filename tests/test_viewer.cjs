const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const events = {}, calls = [], articles = [], articleNodes=[],drawn=[0,0,0,0];
const element = () => ({hidden:false, value:'5', textContent:'', addEventListener(name, fn){if(name==='click')this.clickHandler=fn;else this[name]=fn;}, removeAttribute(){}, setAttribute(){},classList:{toggle(){}},click(){this.clickHandler?.();}, append(){}, querySelector(){return element();}});
const elements = Object.fromEntries(['#login','#channels','#message','#connection','#fps','#account','#password','#back-grid'].map(key=>[key,element()]));
const document = {visibilityState:'visible',querySelector:key=>elements[key],createElement:()=>{const image=element(),placeholder=element(),text=element(),index=articleNodes.length,canvas={...element(),width:640,height:480,getContext:()=>({drawImage(){drawn[index]++;}})};const article={...element(),addEventListener(name,fn){if(name==='click')this.clickHandler=fn;else if(name==='click')this.clickHandler=fn;else this[name]=fn;},querySelector:key=>key==='img'?image:key==='canvas'?canvas:key==='p'?text:placeholder};articleNodes.push(article);articles.push(image);return article;},addEventListener:(name,fn)=>events[name]=fn};
const context = {document,crypto:require('crypto').webcrypto,Uint8Array,Array,URL,Blob,AbortController,performance,setTimeout,clearTimeout,console,TextDecoder,createImageBitmap:async()=>({width:640,height:480,close(){}}),
  navigator:{sendBeacon:(path,body)=>calls.push({path,leave:true})},URLSearchParams,window:{location:{hash:'#account=car2',pathname:'/',search:''},history:{replaceState(...args){this.cleaned=args[2];}},addEventListener(){}},
  fetch:async(path,options={})=>{
    calls.push({path,headers:options.headers,body:options.body?JSON.parse(options.body):null,time:performance.now()});
    if(path.startsWith('/api/stream/')){
      const payload = new Uint8Array(Buffer.concat([Buffer.from('--c11frame\r\nContent-Type: image/jpeg\r\nContent-Length: 4\r\n\r\n'),Buffer.from([255,216,255,217]),Buffer.from('\r\n')]));
      let used=false;
      return {status:200,ok:true,headers:{get:()=> 'multipart/x-mixed-replace; boundary=c11frame'},body:{getReader:()=>({read:async()=>{if(used)return {done:true};used=true;return {done:false,value:payload};},cancel:async()=>{}})}};
    }
    return {status:204,ok:true,json:async()=>({channels:Array.from({length:4},(_,channel)=>({channel,fresh:true,receivedAt:Date.now()/1000,ageSeconds:0,receivedFps:20}))})};
  }};
vm.runInNewContext(fs.readFileSync('server/static/viewer.js','utf8'),context);
(async()=>{
  assert.equal(elements['#account'].value,'car2');
  assert.equal(context.window.history.cleaned,'/');
  assert(!calls.some(call=>call.path),'Scan must not request vehicle data or auto-login');
  elements['#password'].value=' Password123 ';
  await elements['#login'].submit({preventDefault(){}});
  assert(calls.some(call=>call.path==='/api/login'&&call.body.account==='car2'&&call.body.password===' Password123 '));
  assert.equal(elements['#password'].value,'');
  assert(calls.filter(call=>call.path==='/api/watch').every(call=>call.headers?.['X-Vehicle-Account']==='car2'));
  await new Promise(resolve=>setTimeout(resolve,1100));
  assert(calls.filter(call=>call.path==='/api/status').length>=2,'Status must refresh independently of MJPEG');
  assert.equal(calls.filter(call=>call.path==='/api/watch'&&!call.leave).length,1,'Heartbeat must not run at frame rate');
  assert(drawn.every(count=>count>0),'All four channels must decode to canvas');
  await new Promise(resolve=>setTimeout(resolve,1100));
  assert(calls.filter(call=>call.path.startsWith('/api/stream/')).length>=8,'Ended streams must reconnect while status remains fresh');
  assert(!calls.some(call=>call.path.startsWith('/api/frame/')),'No per-frame HTTP round trips');
  elements['#fps'].value='10'; elements['#fps'].change();
  await new Promise(resolve=>setTimeout(resolve,250));
  assert(calls.some(call=>call.body?.fps===10),'FPS selection must reach backend');
  const beforeFocus=calls.length;
  articleNodes[2].click();
  await new Promise(resolve=>setTimeout(resolve,1200));
  assert(calls.slice(beforeFocus).some(call=>JSON.stringify(call.body?.channels)==='[2]'),'Focused heartbeat requests only channel2');
  assert(calls.slice(beforeFocus).filter(call=>call.path.startsWith('/api/stream/')).every(call=>call.path.startsWith('/api/stream/2/')),'Focus must not open other camera streams');
  assert(articleNodes.every((card,index)=>card.hidden===(index!==2)),'Other cards hidden in focused layout');
  const beforeBack=calls.length;
  elements['#back-grid'].click();
  await new Promise(resolve=>setTimeout(resolve,1200));
  assert(calls.slice(beforeBack).some(call=>JSON.stringify(call.body?.channels)==='[0,1,2,3]'),'Return grid restores all channels');
  assert(articleNodes.every(card=>card.hidden===false),'Returning shows all four cards');
  document.visibilityState='hidden';events.visibilitychange();
  const count=calls.length;
  await new Promise(resolve=>setTimeout(resolve,300));
  assert.equal(calls.length,count,'Hidden page must stop polling');
  document.visibilityState='visible';events.visibilitychange();
  await new Promise(resolve=>setTimeout(resolve,250));
  assert(calls.length>count,'Visible page must resume');
  document.visibilityState='hidden';events.visibilitychange();
  console.log('PASS: FPS refresh, independent heartbeat, selection, hidden/visible lifecycle');
})().catch(error=>{console.error(error);process.exit(1);});
