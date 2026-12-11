import {useState, type FormEvent} from 'react'

type Hit = {
  name:string, kind:string, file_id:number, path:string, start_line:number, end_line:number,
  github_url:string, snippet:string, rank?:number, bm25?:number, cosine?:number,
  rrf?:number, lexical_rank?:number|null, semantic_rank?:number|null,
  rerank_score?:number, hybrid_rank?:number
}

export function SymbolSearch({endpoint,open}:{endpoint:string,open:(id:number,start:number,end:number)=>void}) {
  const [name,setName] = useState('')
  const [mode,setMode] = useState('hybrid')
  const [results,setResults] = useState<Hit[]|null>(null)
  const [pending,setPending] = useState(false)
  const [error,setError] = useState('')
  const [more,setMore] = useState(false)
  const [fallback,setFallback] = useState(false)
  const [rerank,setRerank] = useState(false)
  const [rerankStatus,setRerankStatus] = useState('')
  const [filters,setFilters] = useState({language:'',path:'',kind:''})
  function filter(key:keyof typeof filters,value:string) {
    setFilters({...filters,[key]:value});setResults(null);setMore(false);setFallback(false)
  }
  async function search(offset:number) {
    setPending(true)
    setError('')
    try {
      const exact = mode === 'exact'
      const query = new URLSearchParams({[exact?'name':'q']:name,offset:String(offset),limit:'20'})
      for(const [key,value] of Object.entries(filters)) if(value)query.set(key,value)
      if (mode==='hybrid' && rerank) query.set('rerank','true')
      const response = await fetch((exact ? endpoint : endpoint+'/'+mode)+'?'+query)
      if (response.status===503) throw Error('Local semantic model unavailable. Choose exact name or ranked keywords.')
      if (!response.ok) throw Error('Could not search this snapshot.')
      const payload = await response.json()
      const page:Hit[] = mode==='hybrid' ? payload.hits : payload
      setFallback(mode==='hybrid' && Boolean(payload.fallback))
      setRerankStatus(mode==='hybrid' ? payload.reranker : '')
      setResults(offset ? [...(results??[]),...page] : page)
      setMore(mode==='hybrid' ? offset+page.length<payload.total : page.length===20)
    } catch(e) {
      setError(e instanceof Error ? e.message : 'Search failed.')
    } finally {
      setPending(false)
    }
  }
  function submit(event:FormEvent) {
    event.preventDefault()
    void search(0)
  }
  return <section aria-label="Symbol search">
    <h2>Search this snapshot</h2><form className="import" onSubmit={submit}>
      <label>Search mode<select value={mode} disabled={pending} onChange={event=>{
        setMode(event.target.value);setResults(null);setMore(false);setError('');setFallback(false)
      }}><option value="exact">Exact symbol name</option><option value="keyword">Ranked keywords</option><option value="semantic">Semantic search</option><option value="hybrid">Hybrid search</option></select></label>
      <label>{mode==='exact'?'Exact symbol name':mode==='keyword'?'Keywords in name or source':'Describe the code'}<input value={name} required disabled={pending} spellCheck={false}
        onChange={event=>{setName(event.target.value);setResults(null);setMore(false);setFallback(false)}}/></label>
      <button disabled={pending || !name}>{pending?'Searching...':'Search symbols'}</button>
      <details><summary>Search filters</summary><fieldset disabled={pending} className="selection">
        <label>Language<select value={filters.language} onChange={e=>filter('language',e.target.value)}>
          <option value="">Any language</option>{['Python','JavaScript','TypeScript'].map(l=><option key={l}>{l}</option>)}</select></label>
        <label>Path contains<input value={filters.path} onChange={e=>filter('path',e.target.value)}/></label>
        <label>Symbol kind<select value={filters.kind} onChange={e=>filter('kind',e.target.value)}>
          <option value="">Any kind</option>{['function','method','class'].map(k=><option key={k}>{k}</option>)}</select></label>
      </fieldset></details>
      {mode==='hybrid' && <label><input type="checkbox" checked={rerank} disabled={pending}
        onChange={e=>{setRerank(e.target.checked);setResults(null);setMore(false);setFallback(false)}}/>Rerank top 10 locally</label>}
    </form>
    {error && <p role="alert">{error}</p>}
    {fallback && <p role="status">Lexical fallback · Local embedding model unavailable.</p>}
    {results && ['failed','unavailable'].includes(rerankStatus) && <p role="status">Showing the original hybrid ranking. Local reranker {rerankStatus}.</p>}
    {results?.length===0 && <p role="status">No matching definition in this snapshot.</p>}
    {results?.map((hit,index)=><article key={index}>
      <h3>{hit.rank && `#${hit.rank} `}{hit.name} <small>{hit.kind}</small></h3>
      {hit.bm25!==undefined && <small>BM25 {hit.bm25.toPrecision(6)}</small>}
      {hit.cosine!==undefined && <small>Cosine similarity {hit.cosine.toFixed(4)}</small>}
      {hit.rerank_score!==undefined && <small>Reranker {hit.rerank_score.toFixed(4)} · Original hybrid rank {hit.hybrid_rank}</small>}
      {hit.rrf!==undefined && <small>RRF {hit.rrf.toFixed(6)} · Lexical rank {hit.lexical_rank??'—'} · Semantic rank {hit.semantic_rank??'—'}</small>}
      <a href={hit.github_url} target="_blank" rel="noreferrer">{hit.path} · lines {hit.start_line}–{hit.end_line}</a>
      <button className="quiet" onClick={()=>open(hit.file_id,hit.start_line,hit.end_line)}>Inspect lines</button>
      <pre>{hit.snippet}</pre>
    </article>)}
    {more && <button disabled={pending} onClick={()=>search(results?.length??0)}>Show more matches</button>}
  </section>
}
