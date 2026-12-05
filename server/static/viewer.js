'use strict';
const form = document.querySelector('#login');
const scannedAccount = new URLSearchParams(window.location.hash.slice(1)).get('account');
if (scannedAccount !== null) {
  if (/^[A-Za-z0-9_.-]{1,64}$/.test(scannedAccount)) document.querySelector('#account').value = scannedAccount;
  window.history.replaceState(null, '', window.location.pathname + window.location.search);
}
let authenticated = false, loginPending = false, activeAccount = '';
const section = document.querySelector('#channels');
const message = document.querySelector('#message');
const connection = document.querySelector('#connection');
const random = new Uint8Array(24);
crypto.getRandomValues(random);
let viewer = Array.from(random, value => value.toString(16).padStart(2, '0')).join('');
let selectedChannel = null;
const cards = Array.from({length:4}, (_, channel) => {
  const card = document.createElement('article');
  card.innerHTML = `<h2>通道 ${channel}</h2><canvas width="640" height="480" hidden aria-label="摄像头画面"></canvas><img alt="通道 ${channel} 最新画面" hidden><div class="placeholder">等待画面</div><p>尚无上传</p>`;
  card.tabIndex=0;card.setAttribute('role','button');card.setAttribute('aria-label',`通道 ${channel}，点击放大或返回四宫格`);
  card.addEventListener('click', () => {
    selectedChannel=selectedChannel===channel?null:channel;
    stop();section.classList.toggle('focused',selectedChannel!==null);
    cards.forEach((item,index)=>{item.article.hidden=selectedChannel!==null&&index!==selectedChannel;item.retryAt=0;});
    document.querySelector('#back-grid').hidden=selectedChannel===null;
    start();
  });
  card.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();card.click();}});
  section.append(card);
  return {article:card, canvas:card.querySelector("canvas"), image:card.querySelector('img'), placeholder:card.querySelector('.placeholder'), text:card.querySelector('p'), url:null, stream:null, controller:null, retryAt:0, arrivals:[]};
});
const fpsSelect = document.querySelector('#fps');
let active = false, running = false, timer = null, controller = null, generation = 0, nextHeartbeat = 0;
function clearCard(card) {
  if (card.controller) card.controller.abort();
  card.controller = null;
  card.arrivals = [];
  card.canvas.hidden=true;
  card.image.onload=null;
  card.image.hidden = true;
  card.image.removeAttribute('src');
  card.placeholder.hidden = false;
  if (card.url) URL.revokeObjectURL(card.url);
  card.url = null;
  card.stream = null;
}
function stop() {
  active = false;
  generation++;
  clearTimeout(timer);
  if (controller) controller.abort();
  cards.forEach(clearCard);
  navigator.sendBeacon('/api/watch', new Blob([JSON.stringify({viewer, action:'leave', account:activeAccount})], {type:'application/json'}));
}
async function poll() {
  if (running || !active || document.visibilityState !== 'visible') return;
  running = true;
  const epoch = generation;
  const cycle = new AbortController();
  controller = cycle;
  const deadline = setTimeout(() => cycle.abort(), 3500);
  const started = performance.now();
  try {
    if (performance.now() >= nextHeartbeat) {
    const heartbeat = await fetch('/api/watch', {method:'POST', headers:{'Content-Type':'application/json','X-Vehicle-Account':activeAccount}, body:JSON.stringify({account:activeAccount, viewer, action:'heartbeat', fps:Number(fpsSelect.value), channels:selectedChannel===null?[0,1,2,3]:[selectedChannel]}), signal:cycle.signal});
    if (epoch !== generation || cycle.signal.aborted) return;
    if (heartbeat.status === 401) { form.hidden = false; section.hidden = true; throw new Error('登录已过期'); }
    if (!heartbeat.ok) throw new Error('观看心跳失败');
    nextHeartbeat = performance.now() + 4000;
    }
    if (!active || cycle.signal.aborted) return;
    form.hidden = true; section.hidden = false;
    const response = await fetch('/api/status', {cache:'no-store', headers:{'X-Vehicle-Account':activeAccount}, signal:cycle.signal});
    if (!response.ok) throw new Error('服务器连接中断');
    const status = await response.json();
    if (!active || cycle.signal.aborted || document.visibilityState !== 'visible') return;
    connection.textContent = `正在观看 · 目标每路 ${fpsSelect.value} FPS · 持续传输`;
    await Promise.all(status.channels.map(async item => {
      const card = cards[item.channel];
      if(selectedChannel!==null&&item.channel!==selectedChannel){clearCard(card);return;}
      card.text.textContent = item.receivedAt === null ? '等待车端上传' : `${item.fresh ? '在线' : '画面已过期 · 离线'} · 实测接收 ${item.receivedFps ?? 0} FPS · ${Math.floor(item.ageSeconds)} 秒前`;
      if (!item.fresh) { clearCard(card); return; }
      const now = performance.now();
      card.arrivals = card.arrivals.filter(stamp => stamp >= now-3000);
      card.text.textContent += ` · 网页接收 ${(card.arrivals.length/3).toFixed(1)} FPS`;
      const source = `/api/stream/${item.channel}/${viewer}`;
      if (card.stream === source && now-(card.arrivals[card.arrivals.length-1] ?? card.started)>5000) {card.controller?.abort();return;}
      if (card.stream === source || now < card.retryAt) return;
      const streamControl = new AbortController();
      card.controller = streamControl;card.stream = source;card.started=performance.now();
      (async () => {
        let reader = null;
        try {
          const response = await fetch(source, {cache:'no-store',headers:{'X-Vehicle-Account':activeAccount},signal:streamControl.signal});
          if (!response.ok || !response.headers.get('Content-Type')?.startsWith('multipart/x-mixed-replace')) throw new Error('画面连接失败');
          reader = response.body.getReader();
          let buffer = new Uint8Array(0), length = null;
          while (active && epoch === generation && !streamControl.signal.aborted) {
            const chunk = await reader.read();
            if (chunk.done) throw new Error('画面连接已结束');
            if(buffer.length+chunk.value.length>2099200)throw new Error("画面缓存过大");
            const joined = new Uint8Array(buffer.length+chunk.value.length);
            joined.set(buffer);joined.set(chunk.value,buffer.length);buffer=joined;
            while (true) {
              if (length === null) {
                let end = -1;
                for (let i=0;i+3<buffer.length;i++) if (buffer[i]===13&&buffer[i+1]===10&&buffer[i+2]===13&&buffer[i+3]===10) {end=i;break;}
                if (end<0) {if(buffer.length>2048)throw new Error('画面头过大');break;}
                const header = new TextDecoder().decode(buffer.slice(0,end));
                const match = header.match(/Content-Length:\s*(\d+)/i);
                if (!match || !header.includes('--c11frame')) throw new Error('画面格式错误');
                length = Number(match[1]);
                if (!Number.isSafeInteger(length)||length<4||length>1048576)throw new Error('画面大小错误');
                buffer=buffer.slice(end+4);
              }
              if (buffer.length<length+2) break;
              if (streamControl.signal.aborted || epoch!==generation || !active) return;
              const jpeg = buffer.slice(0,length);
              if (buffer[length]!==13||buffer[length+1]!==10)throw new Error('画面边界错误');
              buffer=buffer.slice(length+2);length=null;
              let displayed=false;
              const blob = new Blob([jpeg],{type:'image/jpeg'});
              if (typeof createImageBitmap==='function') {
                const bitmap = await createImageBitmap(blob);
                try {
                  if(streamControl.signal.aborted||epoch!==generation)return;
                  if(card.canvas.width!==bitmap.width||card.canvas.height!==bitmap.height){card.canvas.width=bitmap.width;card.canvas.height=bitmap.height;}
                  card.canvas.getContext('2d').drawImage(bitmap,0,0);
                  card.canvas.hidden=false;card.image.hidden=true;displayed=true;
                } finally {bitmap.close();}
              } else {
                const url = URL.createObjectURL(blob),old=card.url;
                card.url=url;card.image.onload=()=>{if(active&&epoch===generation&&!streamControl.signal.aborted&&card.url===url){card.arrivals.push(performance.now());if(card.arrivals.length>120)card.arrivals.shift();}};card.image.src=url;card.image.hidden=false;
                if(old)URL.revokeObjectURL(old);
              }
              card.placeholder.hidden=true;
              if(streamControl.signal.aborted||epoch!==generation)return;
              if(displayed)card.arrivals.push(performance.now());
              if(card.arrivals.length>120)card.arrivals.shift();
            }
          }
        } catch (error) {
          if (active && epoch===generation && !streamControl.signal.aborted) card.text.textContent='画面连接中断 · 正在重连';
        } finally {
          if(reader)try{await reader.cancel();}catch{}
          if(card.controller===streamControl){card.controller=null;card.stream=null;card.retryAt=performance.now()+1000;}
        }
      })();
    }));
  } catch (error) {
    if (active && epoch === generation) {
      stop();
      connection.textContent = error.message === '登录已过期' ? error.message : '连接中断 · 已停止观看';
      authenticated = false;
      section.hidden = true;
      form.hidden = false;
      message.textContent = '请重新登录，或切换回此页面重试。';
    }
  } finally {
    clearTimeout(deadline);
    running = false;
    if (controller === cycle) controller = null;
    if (active && document.visibilityState === 'visible') timer = setTimeout(poll, Math.max(0, 1000 - (performance.now() - started)));
  }
}
function start() {
  if (!authenticated || document.visibilityState !== 'visible' || active) return;
  crypto.getRandomValues(random);
  viewer = Array.from(random, value => value.toString(16).padStart(2, "0")).join("");
  active = true;
  nextHeartbeat = 0;
  poll();
}
document.querySelector('#back-grid').addEventListener('click',()=>{if(selectedChannel!==null)cards[selectedChannel].article.click();});
document.addEventListener('keydown',event=>{if(event.key==='Escape'&&selectedChannel!==null)cards[selectedChannel].article.click();});
fpsSelect.addEventListener('change', () => { nextHeartbeat = 0; clearTimeout(timer); poll(); });
form.addEventListener('submit', async event => {
  event.preventDefault();
  if (loginPending) return;
  loginPending = true;
  if (active) stop();
  authenticated = false;
  section.hidden = true;
  form.hidden = false;
  const account = document.querySelector('#account').value.trim();
  const input = document.querySelector('#password');
  const password = input.value; input.value = '';
  try {
    if (!/^[A-Za-z0-9_.-]{1,64}$/.test(account) || Array.from(password).length < 8 || Array.from(password).length > 128) { message.textContent = '请输入有效账户和 8–128 字符密码。'; return; }
    const response = await fetch('/api/login', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({account, password})});
    if (!response.ok) { message.textContent = response.status === 429 ? '尝试过于频繁，请稍后再试。' : '登录失败，请检查车辆账户和密码。'; return; }
    activeAccount = account;
    authenticated = true;
    message.textContent = '';
    connection.textContent = '正在连接 · ' + account;
    start();
  } catch { message.textContent = '服务器连接失败。'; }
  finally { loginPending = false; }

});
document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'visible') start();
  else { stop(); connection.textContent = '页面已隐藏 · 停止观看'; }
});
window.addEventListener('pagehide', stop);
window.addEventListener('pageshow', start);
start();
