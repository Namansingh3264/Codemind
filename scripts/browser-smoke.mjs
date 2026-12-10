/** Drive installed Chrome/Edge over an inherited pipe; no browser automation dependency. */
import {spawn} from 'node:child_process'
import {existsSync,mkdtempSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {randomUUID} from 'node:crypto'
import assert from 'node:assert/strict'

const exe=[process.env.CHROME_PATH,process.env.ProgramFiles+'\\Google\\Chrome\\Application\\chrome.exe',
  process.env['ProgramFiles(x86)']+'\\Microsoft\\Edge\\Application\\msedge.exe'].find(p=>p&&existsSync(p))
if(!exe)throw Error('Set CHROME_PATH to installed Chrome or Edge.')
const profile=mkdtempSync(join(tmpdir(),'codemind-browser-'))
const browser=spawn(exe,['--headless=new','--disable-gpu','--no-first-run','--disable-background-networking',
  '--no-default-browser-check','--disable-extensions','--remote-debugging-pipe','--user-data-dir='+profile,'about:blank'],
  {stdio:['ignore','ignore','ignore','pipe','pipe'],windowsHide:true})
let serial=0,session='',buffer=''
const pending=new Map(),urls=new Set(),errors=[]
browser.stdio[4].setEncoding('utf8')
browser.stdio[4].on('data',chunk=>{
  buffer+=chunk
  let end
  while((end=buffer.indexOf('\0'))>=0){
    const msg=JSON.parse(buffer.slice(0,end));buffer=buffer.slice(end+1)
    if(msg.method==='Network.requestWillBeSent')urls.add(msg.params.request.url)
    if(msg.method==='Runtime.exceptionThrown')errors.push(msg.params.exceptionDetails.text)
    if(msg.method==='Fetch.requestPaused'){
      const local=new URL(msg.params.request.url).origin==='http://127.0.0.1:8000'
      const params={requestId:msg.params.requestId,...(local?{}:{errorReason:'InternetDisconnected'})}
      void rpc(local?'Fetch.continueRequest':'Fetch.failRequest',params,msg.sessionId).catch(e=>errors.push(String(e)))
    }
    const cb=pending.get(msg.id);if(cb){pending.delete(msg.id);cb(msg)}
  }
})
function rpc(method,params={},sid=session){
  const id=++serial
  return new Promise((ok,fail)=>{
    const timer=setTimeout(()=>{pending.delete(id);fail(Error('Timed out: '+method))},10000)
    pending.set(id,msg=>{clearTimeout(timer);msg.error?fail(Error(msg.error.message)):ok(msg.result)})
    browser.stdio[3].write(JSON.stringify({id,method,params,...(sid?{sessionId:sid}:{})})+'\0')
  })
}
async function js(expression){
  const r=await rpc('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true})
  if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description??r.exceptionDetails.text)
  return r.result.value
}
const q=JSON.stringify
const buttons='[...document.querySelectorAll("button")]'
const button=t=>buttons+'.find(b=>b.textContent.trim()==='+q(t)+')'
async function until(expr,timeout=30000){
  const end=Date.now()+timeout
  while(Date.now()<end){if(await js('Boolean('+expr+')'))return;await new Promise(r=>setTimeout(r,150))}
  throw Error('Missing '+expr+'; page: '+(await js('document.body.innerText')).slice(-1800))
}
async function click(t){const b=button(t);await until(b+' && !'+b+'.disabled');await js(b+'.click()')}
async function fill(sel,value){
  await until('document.querySelector('+q(sel)+')')
  await js('(()=>{const e=document.querySelector('+q(sel)+');Object.getOwnPropertyDescriptor(Object.getPrototypeOf(e),"value").set.call(e,'+q(value)+');e.dispatchEvent(new Event("input",{bubbles:true}));})()')
}
const has=t=>'document.body.innerText.includes('+q(t)+')'
try {
  const {targetId}=await rpc('Target.createTarget',{url:'about:blank'})
  session=(await rpc('Target.attachToTarget',{targetId,flatten:true})).sessionId
  await rpc('Network.enable');await rpc('Runtime.enable')
  await rpc('Fetch.enable',{patterns:[{urlPattern:'http://*'},{urlPattern:'https://*'}]})
  await rpc('Page.navigate',{url:'http://127.0.0.1:8000/'})
  await click('Create a local account')
  await fill('[name=email]','browser-'+randomUUID()+'@local.test')
  await fill('[name=password]',randomUUID())
  await click('Create account')
  async function importRepo(name) {
    await fill('[name=url]','https://github.com/'+name)
    assert.equal(await js('document.querySelector("[name=branch]").value.length'),0,'Import branch field must start empty after authentication')
    await click('Import repository')
    await until('document.querySelector(".workspace section h2")?.textContent==='+q(name),90000)
  }
  await importRepo('sindresorhus/is-plain-obj')
  const sha=await js('document.querySelector(".sha").textContent')
  assert.match(sha,/^[a-f0-9]{40}$/)
  await click('index.js')
  await until(has('Jump to symbol'))
  assert.ok(await js('[...document.querySelectorAll("select option")].some(o=>o.text.includes("isPlainObject"))'))
  await click('Search');await fill('input[spellcheck=false]','prototype');await click('Search symbols')
  await until(has('isPlainObject'))
  await click('Inspect lines')
  await until('document.querySelector(".code .highlight")')
  const highlighted=await js('[...document.querySelectorAll(".highlight")].map(n=>n.innerText)')
  assert.ok(highlighted.join('').toLowerCase().includes('prototype'))
  await click('Ask about selected lines')
  const question='Which prototype does this code inspect?'
  await fill('textarea',question);await click('Ask CodeMind')
  await until(has('Generation ')+' && '+has('Verify on GitHub'),45000)
  const link=await js('document.querySelector(".workspace aside:last-child a").href')
  const m=link.match(/\/blob\/([0-9a-f]+)\/(.+)#L(\d+)-L(\d+)$/)
  assert.ok(m);assert.equal(m[1],sha)
  const evidence=await js('document.querySelector(".workspace aside:last-child pre").textContent')
  await js('document.querySelector(".workspace aside:last-child .cite").click()')
  await until('document.querySelector(".code .highlight")')
  const snapshot=await js('[...document.querySelectorAll(".highlight code")].map(x=>x.textContent).join("\\n")')
  assert.equal(snapshot,evidence)
  await rpc('Page.reload')
  await click('sindresorhus/is-plain-obj');await click(question);await until(has('Generation '))
  const status=await js('document.querySelector(".workspace section article p").innerText')
  console.log(JSON.stringify({sha,link,highlighted,status,historyAfterReload:true},null,2))
  await click('New conversation')
  await fill('textarea','ZXQVuniqueterm987654?')
  await click('Ask CodeMind');await until(has('Insufficient evidence in the indexed source.'))
  if(process.argv.includes('--second'))await importRepo('sindresorhus/p-limit')
  const external=[...urls].filter(url=>/^https?:/.test(url)&&new URL(url).origin!=='http://127.0.0.1:8000')
  assert.deepEqual(external,[]);assert.deepEqual(errors,[])
  console.log('PASS browser import, overview, hybrid search, selected lines, chat evidence, exact local citation, persisted history; browser external HTTP requests: 0.')
}finally{
  try{await rpc('Browser.close',{},'')}catch{browser.kill()}
}

