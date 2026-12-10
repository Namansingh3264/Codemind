export async function api(path:string, body?:object) {
  const response = await fetch('/api/v1'+path, body ? {method:'POST', headers:{
    'Content-Type':'application/json','X-CodeMind-Request':'1'},body:JSON.stringify(body)} : {})
  if (response.status === 204) return
  const data = await response.json()
  if (!response.ok) throw Error(typeof data.detail === 'string' ? data.detail : 'Check the supplied values.')
  return data
}
export type FileRow = {id:number,path:string,line_count:number,language:string}
export type Span = {file_id:number,start:number,end:number}
export type Source = Span & {path:string,sha:string,snippet:string,github_url:string}

