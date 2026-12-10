import {useEffect, useRef, useState} from 'react'
import {createRoot} from 'react-dom/client'
import {Workspace} from './Workspace'
import {api} from './api'
import './style.css'

type Repo = {id:number,name:string,branch:string,active_version:number|null}
function App() {
  const [user,setUser] = useState(''), [register,setRegister] = useState(false)
  const [repos,setRepos] = useState<Repo[]>([]), [selected,setSelected] = useState<Repo|null>(null)
  const [versions,setVersions] = useState<{id:number,sha:string}[]>([]), [version,setVersion] = useState<number|null>(null)
  const [notice,setNotice] = useState(''), [error,setError] = useState(''), [busy,setBusy] = useState(false)
  const serial = useRef(0)
  useEffect(()=>{api('/auth/me').then(x=>setUser(x.email)).catch(()=>{})},[])
  useEffect(()=>{if(user) api('/repositories').then(setRepos).catch(e=>setError(e.message))},[user])
  async function act(f:()=>Promise<void>) {
    setError(''); setBusy(true)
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
        setNotice(`${status} · ${job.progress} files inspected`)
        if(status!=='ready') await new Promise(r=>setTimeout(r,650))
      }
    }
    setNotice('Indexed commit '+result.sha)
    const list:Repo[] = await api('/repositories')
    setRepos(list); await open(list.find(x=>x.id===result.repository_id)!)
  }
  return <><header><strong>CodeMind</strong><span>Local workspace</span>{user && <button disabled={busy} onClick={()=>act(async()=>{await api('/auth/logout',{});setUser('');setSelected(null);setVersions([]);setVersion(null);setRepos([]);setNotice('')})}>Sign out</button>}</header>
    {error && <p className="error" role="alert">{error}</p>}
    {!user ? <main key="auth" className="login"><h1>{register?'Create local account':'Open your workspace'}</h1>
      <form onSubmit={e=>{e.preventDefault(); const f=new FormData(e.currentTarget);act(async()=>{const u=await api('/auth/'+(register?'register':'login'),Object.fromEntries(f));setUser(u.email)})}}>
        <label>Email<input name="email" type="email" autoComplete="username" required/></label>
        <label>Password<input name="password" type="password" autoComplete={register?'new-password':'current-password'} minLength={10} required/></label>
        <button disabled={busy}>{register?'Create account':'Sign in'}</button></form>
      <button className="quiet" onClick={()=>setRegister(!register)}>{register?'Use an existing account':'Create a local account'}</button></main>
    : <main key="workspace"><h1>Repository snapshots</h1><form className="import" onSubmit={e=>{e.preventDefault();const f=new FormData(e.currentTarget);act(async()=>{setNotice('Resolving branch…');await watch(await api('/repositories',{url:f.get('url'),branch:f.get('branch')||null}))})}}>
        <label>Public GitHub URL<input name="url" type="url" required placeholder="https://github.com/owner/repository"/></label>
        <label>Branch<input name="branch" placeholder="Default branch"/></label><button disabled={busy}>Import repository</button></form>
      <p aria-live="polite" className="status">{notice}</p>
      <div className="repo-list">{repos.map(r=><button className="quiet" aria-pressed={selected?.id===r.id} disabled={busy} key={r.id} onClick={()=>act(()=>open(r))}>{r.name}</button>)}</div>
      {selected && <div className="snapshot"><label>Indexed snapshot<select value={version??''} onChange={e=>setVersion(Number(e.target.value))}>
        {versions.map(v=><option key={v.id} value={v.id}>{selected.branch} ? {v.sha.slice(0,12)}</option>)}</select></label>
        <button disabled={busy} onClick={()=>act(async()=>watch(await api('/repositories/'+selected.id+'/reindex',{})))}>Reindex branch</button></div>}
      {selected&&version?<Workspace key={selected.id+':'+version} base={'/repositories/'+selected.id+'/versions/'+version}/>:<p>Select or import a repository to inspect its source.</p>}
      </main>}</>
}
createRoot(document.getElementById('root')!).render(<App/>)
