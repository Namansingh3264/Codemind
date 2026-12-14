/// <reference types="vite/client" />
import {useEffect, useRef, useState} from 'react'
import {createRoot} from 'react-dom/client'
import {Workspace} from './Workspace'
import {api} from './api'
import './style.css'

type Repo = {id:number,name:string,branch:string,active_version:number|null}
function Brand() {
  return <strong className="brand"><span aria-hidden="true" className="mark">{'{/}'}</span>CodeMind</strong>
}

function SourceMap() {
  return <figure className="source-map" aria-hidden="true">
    <figcaption><span>source.map</span><span>TSX</span></figcaption>
    <pre><i>01</i> <b>import</b> {'{ snapshot }'} <b>from</b> <em>'./source'</em>{'\n'}<i>02</i>{'\n'}<i>03</i> <b>const</b> evidence = snapshot.search(query){'\n'}<i>04</i> <b>return</b> evidence.lines</pre>
    <div className="trace"><span>Repository</span><i/><span>Snapshot</span><i/><span>Source lines</span></div>
  </figure>
}

function HostedPreview() {
  const commit = '666df7c10035f7e26f27ec214fe5ae3173435f34'
  const url = 'https://github.com/sindresorhus/is-plain-obj/blob/' + commit + '/index.js#L6'
  return <><header><Brand/><span className="context">Public preview</span></header>
    <main className="login preview">
      <section className="intro"><h1>Explore code.<br/><span>Verify the answer.</span></h1>
        <p>Follow a repository question to the exact source line in a pinned commit.</p>
        <article className="sample"><div className="sample-meta">sindresorhus/is-plain-obj</div>
          <h2>Where is the input's prototype read?</h2>
          <pre><code>const prototype = Object.getPrototypeOf(value);</code></pre>
          <a href={url}>Inspect index.js, line 6 on GitHub</a>
          <small>Commit <code>{commit.slice(0,12)}</code></small>
        </article>
      </section>
      <section className="auth-panel"><h2>Run your workspace locally</h2>
        <p>This hosted preview shows a fixed public source example. Sign-in, imports, search and chat run in the local app with SQLite and Ollama.</p>
        <details><summary>Start an installed workspace</summary>
          <p>From the CodeMind project folder in PowerShell, run</p>
          <pre><code>{'.\\.venv\\Scripts\\python.exe scripts/local.py'}</code></pre>
          <p>Then open <code>http://127.0.0.1:8000/</code> on that computer.</p></details>
      </section>
    </main></>
}

function RepoCard({repo, selected, busy, onOpen}: {
  repo: Repo, selected: boolean, busy: boolean, onOpen: () => void
}) {
  return <article className="repo-card">
    <div className="card-top"><span aria-hidden="true" className="repo-icon">&lt;/&gt;</span>
      <small className={repo.active_version !== null ? 'indexed' : ''}>{repo.active_version !== null ? 'Indexed' : 'No active snapshot'}</small></div>
    <button className="repo-name" aria-pressed={selected} disabled={busy} onClick={onOpen}>{repo.name}</button>
    <div className="branch">Branch &middot; {repo.branch}</div>
  </article>
}

function App() {
  const [user,setUser] = useState(''), [register,setRegister] = useState(false)
  const [repos,setRepos] = useState<Repo[]>([]), [selected,setSelected] = useState<Repo|null>(null)
  const [versions,setVersions] = useState<{id:number,sha:string}[]>([]), [version,setVersion] = useState<number|null>(null)
  const [notice,setNotice] = useState(''), [error,setError] = useState(''), [busy,setBusy] = useState(false)
  const [repoState,setRepoState] = useState<'loading'|'ready'|'failed'>('loading')
  const urlInput = useRef<HTMLInputElement>(null)
  const serial = useRef(0)
  useEffect(()=>{api('/auth/me').then(x=>setUser(x.email)).catch(()=>{})},[])
  useEffect(()=>{
    if(!user)return
    let current=true
    setRepoState('loading')
    api('/repositories').then(rows=>{if(current){setRepos(rows);setRepoState('ready')}})
      .catch(e=>{if(current){setError(e.message);setRepoState('failed')}})
    return ()=>{current=false}
  },[user])
  async function act(f:()=>Promise<void>) {
    setError(''); setNotice(''); setBusy(true)
    try {await f()} catch (e) {setNotice('');setError(e instanceof Error ? e.message+' You can retry the request.' : 'Request failed. Please retry.')} finally {setBusy(false)}
  }
  async function open(repo:Repo) {
    const turn = ++serial.current
    setSelected(repo); setVersions([]); setVersion(repo.active_version)
    const rows = await api('/repositories/'+repo.id+'/versions')
    if(turn===serial.current) setVersions(rows)
  }
  async function watch(result:{repository_id:number,job_id?:number,status:string,sha:string}) {
    if(result.job_id) {
      let status = result.status
      while(status !== 'ready') {
        const job = await api(`/repositories/${result.repository_id}/jobs/${result.job_id}`)
        status = job.status
        if(status==='failed') {setNotice('Indexing failed. Submit the repository again to retry.');throw Error(job.error)}
        setNotice(status==='queued'?'Waiting for the indexing worker…':`Indexing ${result.sha.slice(0,9)} · ${job.progress} files inspected`)
        if(status!=='ready') await new Promise(r=>setTimeout(r,650))
      }
    }
    setNotice('Indexed commit '+result.sha)
    const list:Repo[] = await api('/repositories')
    setRepoState('ready'); setRepos(list); await open(list.find(x=>x.id===result.repository_id)!)
  }
  const temporary = import.meta.env.VITE_TEMPORARY_WORKSPACE === 'true'
  return <><header><Brand/><span className="context">{temporary?'Temporary workspace':'Local workspace'}</span>{user && <span className="account">{user}</span>}{user && <button disabled={busy} onClick={()=>act(async()=>{await api('/auth/logout',{});setUser('');setSelected(null);setVersions([]);setVersion(null);setRepos([]);setNotice('')})}>Sign out</button>}</header>
    {temporary&&<p className="status">This free Render workspace clears accounts and snapshots on restart. Chat provides retrieved source excerpts.</p>}
    {user && error && <p className="error" role="alert">{error}</p>}
    {!user ? <main key="auth" className="login"><section className="intro"><h1>Know your code.<br/><span>Follow the source.</span></h1>
      <p>Explore a repository, find definitions, and trace answers back to the lines that support them.</p><SourceMap/></section>
      <section className="auth-panel"><h2>{register?'Create local account':'Open your workspace'}</h2><p>{register?'Your repositories and saved conversations belong to this account.':'Access your indexed repositories and saved conversations.'}</p>{error && <p className="error" role="alert">{error}</p>}
      <form onSubmit={e=>{e.preventDefault(); const f=new FormData(e.currentTarget);act(async()=>{const u=await api('/auth/'+(register?'register':'login'),Object.fromEntries(f));setUser(u.email)})}}>
        <label>Email address<input name="email" type="email" placeholder="you@example.com" autoComplete="username" required/></label>
        <label>Password<input name="password" type="password" autoComplete={register?'new-password':'current-password'} minLength={10} required/>{register && <small>Use at least 10 characters.</small>}</label>
        <button disabled={busy}>{register?'Create account':'Sign in'}</button></form>
      <button className="quiet" onClick={()=>setRegister(!register)}>{register?'Use an existing account':'Create a local account'}</button></section></main>
    : <main key="workspace"><div className="dashboard-title"><div><h1>Repository workspace</h1><p>Welcome back. Pick a snapshot to explore or index a public repository.</p></div>
      <button onClick={()=>urlInput.current?.focus()}><span aria-hidden="true">+ </span>Add repository</button></div>
      <form className="import add-form" onSubmit={e=>{e.preventDefault();const f=new FormData(e.currentTarget);act(async()=>{setNotice('Resolving branch…');await watch(await api('/repositories',{url:f.get('url'),branch:f.get('branch')||null}))})}}>
        <label>Public GitHub URL<input ref={urlInput} name="url" type="url" required placeholder="https://github.com/owner/repository"/></label>
        <label>Branch<input name="branch" placeholder="Default branch"/></label><button disabled={busy}>Import repository</button></form>
      <div aria-live="polite" className="status">{busy&&notice&&<progress aria-label="Repository operation in progress"/>} {notice}</div>
      <h2 className="collection">Your repositories</h2>{repoState==='loading' && <p role="status">Loading repositories...</p>}{repoState==='ready' && !repos.length && <div className="empty"><h3>No repositories yet</h3><p>Import a public GitHub repository above to create your first searchable snapshot.</p></div>}<div className="repo-list">{repos.map(repo=>
        <RepoCard key={repo.id} repo={repo} selected={selected?.id===repo.id} busy={busy} onOpen={()=>act(()=>open(repo))}/>
      )}</div>
      {selected && <div className="snapshot"><label>Indexed snapshot<select value={version??''} onChange={e=>setVersion(Number(e.target.value))}>
        {versions.map(v=><option key={v.id} value={v.id}>{selected.branch} &middot; {v.sha.slice(0,12)}</option>)}</select></label>
        <button disabled={busy} onClick={()=>act(async()=>watch(await api('/repositories/'+selected.id+'/reindex',{})))}>Reindex branch</button></div>}
      {selected&&version?<Workspace key={selected.id+':'+version} base={'/repositories/'+selected.id+'/versions/'+version}/>:selected?<p role="status">No active snapshot. Reindex the branch to inspect its source.</p>:null}
      </main>}</>
}
createRoot(document.getElementById('root')!).render(import.meta.env.MODE === 'hosted' ? <HostedPreview/> : <App/>)
