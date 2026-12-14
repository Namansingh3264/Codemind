import {useEffect,useRef,useState} from 'react'
import {api,type FileRow,type Source,type Span} from './api'
import {SymbolSearch} from './SymbolSearch'

type Summary = {name:string,description:string,sha:string,branch:string,stars:number,files:number,symbols:number,
  languages:Record<string,number>,skipped:Record<string,number>,manifests:FileRow[],entrypoints:{key:string,file:FileRow}[],dependencies:string[],test_files:FileRow[]}
type Turn = {request_id:string,question:string,status:string,answer_kind?:string,answer?:string,citation?:Source,reason?:string,
  steps?:{text:string,citation:Source}[],sources:Source[],latency_ms:number,retrieval_ms:number}
type Conversation = {id:number,title:string}
const reasons:Record<string,string> = {
  model_unavailable:'The local Ollama server or model is unavailable.',
  model_error:'Ollama could not complete generation on this laptop.',
  low_memory:'Less than 640 MiB of physical memory was available to start generation.',
  busy:'The local model is answering another question.',
  timeout:'The local model reached its 20-second limit.',
  invalid_evidence:'The generated citation could not be verified against the indexed code.'
}

function FileTree({files,open,prefix=''}:{files:FileRow[],open:(id:number)=>void,prefix?:string}) {
  const nested=new Set<string>()
  const entries=files.filter(f=>f.path.startsWith(prefix))
  entries.forEach(f=>{const p=f.path.slice(prefix.length).split('/');if(p.length>1) nested.add(p[0])})
  return <>{[...nested].sort().map(dir=><details key={dir}><summary>{dir}/</summary>
    <div className="indent"><FileTree files={entries} open={open} prefix={prefix+dir+'/'}/></div></details>)}
    {entries.filter(f=>!f.path.slice(prefix.length).includes('/')).map(f=>
      <button className="row" key={f.id} onClick={()=>open(f.id)}>{f.path.slice(prefix.length)}</button>)}</>
}

function codeLine(line:string) {
  const parts=line.split(/(\/\/.*$|#.*$|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|\b(?:const|let|return|function|class|export|default|def|if|else|for|while|import|from|async|await|null|true|false)\b)/g)
  return parts.map((part,i)=>i%2?<span key={i} className={part.startsWith('//')||part.startsWith('#')?'comment':/^["']/.test(part)?'string':'keyword'}>{part}</span>:part)
}

export function Workspace({base}:{base:string}) {
  const [tab,setTab]=useState('Overview'),[info,setInfo]=useState<Summary>(),[files,setFiles]=useState<FileRow[]>([])
  const [list,setList]=useState<Conversation[]>([]),[cid,setCid]=useState<number>(),[turns,setTurns]=useState<Turn[]>([])
  const [sources,setSources]=useState<Source[]>([]),[source,setSource]=useState<Source>(),[range,setRange]=useState<Span>()
  const [scope,setScope]=useState<Span>(),[question,setQuestion]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('')
  const [symbols,setSymbols]=useState<{id:number,name:string,start_line:number,end_line:number}[]>([])
  const request=useRef<AbortController|null>(null),viewerSeq=useRef(0),chatSeq=useRef(0)
  const retry=useRef<{draft:string,id:string}|null>(null)
  const thread=base+'/conversations'
  useEffect(()=>{
    let active=true
    Promise.all([api(base+'/overview'),api(base+'/tree'),api(thread)]).then(([overview,tree,chats])=>{
      if(active){setInfo(overview);setFiles(tree);setList(chats)}
    }).catch(e=>{if(active)setError(e.message)})
    return ()=>{active=false;request.current?.abort()}
  },[base,thread])
  async function inspect(id:number,start=1,end?:number) {
    const seq=++viewerSeq.current
    const file=files.find(f=>f.id===id)
    if(!file)return
    const from=Math.max(1,start-4)
    const until=Math.min(file.line_count,from+199,Math.max(from+39,(end??start)+4))
    try {
      const [view,defs]=await Promise.all([api(base+'/files/'+id+(until?'?start='+from+'&end='+until:'')),api(base+'/files/'+id+'/symbols')])
      if(seq!==viewerSeq.current)return
      setSymbols(defs);setSource({...view,file_id:id});setRange(end?{file_id:id,start,end}:undefined);setTab('Explorer');setError('')
    } catch(e){setError(String(e))}
  }
  async function load(id:number) {
    const seq=++chatSeq.current
    try{const items:Turn[]=await api(thread+'/'+id+'/messages')
      if(seq!==chatSeq.current)return
      setCid(id);setTurns(items);setSources(items.at(-1)?.sources??[]);setScope(undefined);setTab('Chat')
    }catch(e){setError(String(e))}
  }
  async function ask() {
    if(!question.trim()||busy)return
    ++chatSeq.current
    const ctrl=new AbortController();request.current=ctrl;setBusy(true);setError('');setSources([])
    try {
      const id=cid??(await api(thread,{})).id
      setCid(id)
      if(!cid)setList(await api(thread))
      const draft=JSON.stringify([id,question,scope])
      if(retry.current?.draft!==draft)retry.current={draft,id:crypto.randomUUID()}
      const response=await fetch('/api/v1'+thread+'/'+id+'/messages',{method:'POST',
        headers:{'Content-Type':'application/json','X-CodeMind-Request':'1'},signal:ctrl.signal,
        body:JSON.stringify({question,request_id:retry.current.id,selection:scope??null})})
      if(response.status===409)throw Error('This request is in progress. Reopen the conversation or retry shortly.')
      if(!response.ok||!response.body)throw Error('Question failed ('+response.status+'). Check the selected range.')
      const reader=response.body.pipeThrough(new TextDecoderStream()).getReader()
      let buffer='',complete=false
      while(true){
        const packet=await reader.read()
        if(packet.done)break
        buffer+=packet.value
        const lines=buffer.split('\n');buffer=lines.pop()!
        for(const line of lines){
          const item=JSON.parse(line)
          if(item.event==='evidence')setSources(item.sources)
          if(item.event==='result'){setTurns(t=>[...t.filter(x=>x.request_id!==item.turn.request_id),item.turn]);retry.current=null;setQuestion('');setScope(undefined);complete=true}
        }
      }
      if(!complete)throw Error('The response was interrupted. Reopen this conversation to check its history.')
      setList(await api(thread))
    } catch(e){if(!ctrl.signal.aborted)setError(String(e))}
    finally{setBusy(false)}
  }
  function link(s:Source) {return <button className="row cite" onClick={()=>void inspect(s.file_id,s.start,s.end)}>
    {s.path} · L{s.start}–{s.end}</button>}
  const currentFile=files.find(f=>f.id===source?.file_id)
  return <div className="workspace">
    <aside><h2>Snapshot files</h2>{info && !files.length && <p>No indexed files.</p>}<div className="tree"><FileTree files={files} open={id=>void inspect(id)}/></div>
      <h2>Conversations</h2>{list.map(c=><button className="row" disabled={busy} key={c.id} onClick={()=>void load(c.id)}>{c.title}</button>)}
      <button className="quiet" disabled={busy} onClick={()=>{++chatSeq.current;setCid(undefined);setTurns([]);setSources([]);setScope(undefined);setQuestion('');setTab('Chat')}}>New conversation</button></aside>
    <section><nav aria-label="Workspace views">{['Overview','Search','Chat','Explorer'].map(t=>
      <button key={t} aria-pressed={t===tab} onClick={()=>setTab(t)}>{t}</button>)}</nav>
      {error&&<p role="alert">{error}</p>}
      {tab==='Overview' && (info?<><h2>{info.name}</h2><p>{info.description}</p>
        <p>{info.branch} · {info.stars} GitHub stars at import</p><code className="sha">{info.sha}</code>
        <div className="stats"><strong>{info.files} files</strong><strong>{info.symbols} symbols</strong></div>
        <h3>Languages by indexed file count</h3><p>{Object.entries(info.languages).map(([l,n])=>l+' ('+n+')').join(', ')}</p>
        <h3>Excluded at import</h3><p>{Object.entries(info.skipped).map(([why,n])=>why.replaceAll('_',' ')+' ('+n+')').join(', ')||'None.'}</p>
        <h3>Manifests</h3>{info.manifests.length?info.manifests.map(f=><button className="row" key={f.id} onClick={()=>inspect(f.id)}>{f.path}</button>):<p>None indexed.</p>}
        <h3>Package entry points</h3>{info.entrypoints.length?info.entrypoints.map(e=><button className="row" key={e.key} onClick={()=>inspect(e.file.id)}>{e.key} → {e.file.path}</button>):<p>No simple file entry found in the indexed package manifest.</p>}
        <h3>Declared npm runtime dependencies</h3><p>{info.dependencies.join(', ')||'None identified.'}</p>
        <h3>Test files by filename</h3>{!info.test_files.length && <p>None indexed.</p>}{info.test_files.map(f=><button key={f.id} className="row" onClick={()=>inspect(f.id)}>{f.path}</button>)}</>:<p>Loading snapshot…</p>)}
      {tab==='Search'&&<SymbolSearch endpoint={'/api/v1'+base+'/symbols'} open={inspect}/>}
      {tab==='Chat'&&<><h2>Ask about this snapshot</h2>{turns.map(t=><article key={t.request_id}>
        <h3>{t.question}</h3><p>{t.status==='answered'?(t.answer_kind==='explanation'?'Repository operations in source order':t.answer_kind==='extract'?'Source excerpt':t.answer):t.status==='insufficient_evidence'?'Insufficient evidence in the indexed source.':reasons[t.reason??'']??'Only retrieved sources are available.'}</p>
        {t.steps&&<ol className="answer-steps">{t.steps.map(step=><li key={step.citation.github_url+step.text}>
          <p>{step.text}</p>{link(step.citation)} <a href={step.citation.github_url} target="_blank" rel="noreferrer">GitHub ↗</a>
          <details><summary>Supporting code</summary><pre>{step.citation.snippet}</pre></details>
        </li>)}</ol>}
        {t.answer_kind==='extract'&&<pre>{t.answer}</pre>}{t.citation&&link(t.citation)}<small>Retrieval {t.retrieval_ms} ms · Generation {t.latency_ms} ms</small>
        <button className="quiet" onClick={()=>setSources(t.sources)}>Show retrieved sources</button></article>)}
        <form onSubmit={e=>{e.preventDefault();void ask()}}>
          {scope&&<p>Selected {files.find(f=>f.id===scope.file_id)?.path} · L{scope.start}–{scope.end} <button type="button" className="quiet" onClick={()=>setScope(undefined)}>Clear</button></p>}
          <label>Question<textarea placeholder="Ask a question about the indexed source" required maxLength={256} value={question} onChange={e=>setQuestion(e.target.value)}/></label>
          <button disabled={busy||!question.trim()}>Ask CodeMind</button>{busy&&<button type="button" className="quiet" onClick={()=>request.current?.abort()}>Cancel</button>}
        </form>{busy&&<p role="status">{sources.length?'Sources ready. Waiting for local generation…':'Retrieving source lines…'}</p>}</>}
      {tab==='Explorer'&&<><h2>{source?.path??'Code explorer'}</h2>{source&&currentFile?<><p>
        {source.github_url&&<a href={source.github_url} target="_blank" rel="noreferrer">GitHub snapshot ↗</a>}</p>
        {symbols.length>0&&<label>Jump to symbol<select value="" onChange={e=>{const s=symbols.find(x=>x.id===Number(e.target.value));if(s)void inspect(source.file_id,s.start_line,s.end_line)}}>
          <option value="">Choose a definition</option>{symbols.map(s=><option key={s.id} value={s.id}>{s.name} · L{s.start_line}–{s.end_line}</option>)}</select></label>}
        {source.start?<><div className="code" aria-label="Numbered source lines">{source.snippet.split('\n').map((line,i)=>{
          const n=source.start+i;return <div key={n} className={range&&n>=range.start&&n<=range.end?'highlight':''}>
            <button aria-label={'Select line '+n} onClick={()=>setRange({file_id:source.file_id,start:n,end:n})}>{n}</button><code>{codeLine(line)}</code></div>})}</div>
        <div className="pager">{source.start>1&&<button onClick={()=>inspect(source.file_id,Math.max(1,source.start-35))}>Previous lines</button>}
        {source.end<currentFile.line_count&&<button onClick={()=>inspect(source.file_id,source.end+1)}>Next lines</button>}</div>
        <form className="selection" onSubmit={e=>{e.preventDefault();if(range){setScope(range);setTab('Chat')}}}>
          <label>From<input type="number" min={1} max={currentFile.line_count} value={range?.start??source.start}
            onChange={e=>{const n=Number(e.target.value);setRange({file_id:source.file_id,start:n,end:Math.max(n,range?.end??n)})}}/></label>
          <label>Through<input type="number" min={range?.start??source.start} max={Math.min(currentFile.line_count,(range?.start??source.start)+39)}
            value={range?.end??source.start} onChange={e=>setRange({file_id:source.file_id,start:range?.start??source.start,end:Number(e.target.value)})}/></label>
          <button disabled={!range}>Ask about selected lines</button></form></>:<p>This file is empty.</p>}</>:<p>Select a file or open a citation.</p>}</>}
    </section>
    <aside><h2>Retrieved evidence</h2>{sources.length?sources.map(s=><article key={s.file_id+':'+s.start}>
      {link(s)}<pre>{s.snippet}</pre><a href={s.github_url} target="_blank" rel="noreferrer">Verify on GitHub ↗</a>
    </article>):<p>Source excerpts for your question appear here.</p>}</aside>
  </div>
}

