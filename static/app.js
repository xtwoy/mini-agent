const $ = s => document.querySelector(s)
const chat = $('#chat'), panel = $('#panel'), input = $('textarea')
let sid, token, active, todos = [], tab = 0, busy = false, pending, version = 0
const base = '/api/sessions'
const tabKey=()=> 'mini-session-'+$('#profile').selectedIndex
const navigation=performance.getEntriesByType('navigation')[0]?.type
// A new tab can inherit an opener's sessionStorage snapshot.
if(navigation==='navigate'){
  for(const k of ['mini-profile','mini-session-0','mini-session-1'])sessionStorage.removeItem(k)
}
$('#profile').selectedIndex=sessionStorage.getItem('mini-profile')==='1'?1:0
function node(parent, tag, text, cls = '') {
  const el = document.createElement(tag)
  el.className = cls
  el.textContent = text
  parent.append(el)
  return el
}
async function api(path = '', body) {
  const res = await fetch(base + path, {
    method: body ? 'POST' : 'GET',
    headers: {Authorization: 'Bearer ' + token, 'Content-Type': 'application/json'},
    body: body ? JSON.stringify(body) : undefined
  })
  if (!res.ok) throw Error('请求失败 (' + res.status + ')')
  return res.json()
}
const states = {pending:'待处理',in_progress:'进行中',completed:'已完成',cancelled:'已取消'}
function todoPanel() {
  if (!todos.length) return node(panel,'p','本会话暂无待办','note')
  const filter=node(panel,'select','','filter')
  filter.setAttribute('aria-label','按待办状态筛选')
  for (const [key,label] of Object.entries({all:'全部',...states})) {
    const count=todos.filter(t=>key==='all'||t.status===key).length
    node(filter,'option',label+' · '+count).value=key
  }
  const list=node(panel,'div','')
  function render() {
    list.replaceChildren()
    for(const t of todos.filter(t=>filter.value==='all'||t.status===filter.value)) {
      const row=node(list,'div','','row')
      node(row,'span',states[t.status],'state '+t.status)
      node(row,'span','#'+t.id+'  '+t.title)
      const actions=node(row,'div','','actions')
      for (const [key,label] of Object.entries({pending:'恢复',in_progress:'开始',completed:'完成',cancelled:'取消',delete:'删除'})) {
        if(key===t.status)continue
        const b=node(actions,'button',label)
        b.onclick=()=>{
          if(busy)return
          input.value=label+' '+t.id
          $('aside').classList.remove('open')
          input.focus()
        }
      }
    }
    if (!list.children.length) node(list,'p','没有符合条件的待办','note')
  }
  filter.onchange=render
  render()
  node(panel,'p','点击操作填入指令，发送后生效。','note')
}
function inspect(run) {
  active = run
  panel.replaceChildren()
  document.querySelectorAll('#tabs button').forEach((b,i) => b.classList.toggle('active', i===tab))
  if (tab===2) return todoPanel()
  if (!run?.trace) return node(panel,'p','发送一条消息后，可在这里检查每次决策与工具返回。','note')
  if (tab===1) {
    const c = run.context
    if(c.input_tokens!=null) {
      const row=node(panel,'div','本地计数 · '+c.input_tokens+' / '+c.limit+' Token','row')
      const meter=node(row,'progress','')
      meter.max=c.limit
      meter.value=c.input_tokens
      node(row,'div','输出预留 '+c.reserve+' · 保留 '+c.recent_turns+' 轮','note')
      node(row,'div',c.encoding+' · 消息与工具定义','note')
    } else node(panel,'div',(c.bytes || 0)+' B · 旧版记录','row')
    const usage=run.trace.filter(e=>e.event==='usage')
    if(usage.length)node(panel,'div','本轮模型报告的总 Token · '+usage.reduce((n,e)=>n+(e.total_tokens??((e.prompt_tokens||0)+(e.completion_tokens||0))),0),'row')
    if(Object.keys(c.memory||{}).length) {
      node(panel,'p','压缩后保留的会话信息','note')
      node(panel,'pre',JSON.stringify(c.memory,null,2),'row')
    }
    node(panel,'p','历史摘录','note')
    node(panel,'div',c.summary || '尚未触发压缩','row')
    node(panel,'pre',JSON.stringify(c.messages || [],null,2))
    return
  }
  const labels={usage:'模型用量',late_receipt:'补查回执',decision_result:'删除决定',context:'构建上下文',decision:'模型决策',call:'调用',attempt:'执行尝试',duration:'耗时',result:'工具返回',finish:'运行结束',uncertain:'结果待核实',recovered:'恢复回执',replay:'复用回执',model_retry:'模型重试',model_error:'模型错误'}
  node(panel,'div',run.state+'  /  '+run.id.slice(0,10),'note')
  for (const e of run.trace) {
    const d=node(panel,'details','')
    node(d,'summary',[labels[e.event] || e.event,e.tool,e.action,e.at_ms==null?'':e.at_ms+' ms'].filter(Boolean).join(' · '))
    node(d,'pre',JSON.stringify(e,null,2))
    d.open=e.event==='result'
  }
}
function intro() {
  const div=node(chat,'div','','intro')
  node(div,'span','MINIAGENT   /   工作台','note')
  node(div,'h1','今天想先做什么？')
  for(const q of ['查广州明天天气，下雨就添加带伞待办','计算 (128 + 32) * 6','阅读幂等设计','查看我的待办']) {
    node(div,'button',q).onclick=()=>{input.value=q;input.focus()}
  }
}
async function refresh(current) {
  const v=++version
  const data=await api()
  if(v!==version)return
  $('#mode').textContent=data.mode==='demo'?'● 规则演示':'● 在线模型'
  const selected=current || sessionStorage.getItem(tabKey())
  if(!data.sessions.some(s=>s.id===selected))return create(data.sessions.length)
  sid=selected
  sessionStorage.setItem(tabKey(),sid)
  $('#sessions').replaceChildren()
  for(const s of data.sessions) {
    const b=node($('#sessions'),'button',s.title,s.id===sid?'active':'')
    b.onclick=()=>{if(!busy){input.value='';load(()=>refresh(s.id))}}
    if(s.id===sid)$('#title').textContent=s.title
  }
  const history=await api('/'+sid)
  if(v!==version)return
  todos=history.todos
  chat.replaceChildren()
  if(!history.runs.length)intro()
  async function show(id) {
    const r=await api('/'+sid+'/runs/'+id)
    if(v===version)inspect(r)
  }
  for(const r of history.runs) {
    node(chat,'div',r.prompt,'bubble user')
    node(chat,'button','MiniAgent  ·  查看运行 ↗','turn').onclick=()=>{tab=0;$('aside').classList.add('open');show(r.id).catch(error)}
    node(chat,'div',r.answer || '运行中或已中断，请核实。','bubble')
    if(r.state==='pending'){
      const actions=node(chat,'div','','approval')
      for(const approve of [false,true]){
        const b=node(actions,'button',approve?'确认删除':'保留待办',approve?'danger':'')
        b.onclick=async()=>{
          if(busy||v!==version)return
          lock(true)
          try{
            const result=await api('/'+sid+'/runs/'+r.id+'/decision',{approve})
            await refresh(sid)
            $('#notice').textContent=result.answer
          }catch(e){error(e)}finally{lock(false)}
        }
      }
    }
    if (['running','unknown'].includes(r.state)) {
      node(chat,'button','核实原请求','turn').onclick=async()=>{
        if(busy || v!==version)return
        lock(true)
        try {
          const prior=await api('/'+sid+'/runs/'+r.id)
          const result=await api('/'+sid+'/chat',{prompt:prior.prompt,request_id:prior.request})
          await refresh(sid)
          $('#notice').textContent=result.state==='unknown'?'仍未查到回执，请勿重复创建。':'已核实原请求，未发起新操作。'
        } catch(e){error(e)} finally{lock(false)}
      }
    }
  }
  chat.scrollTop=chat.scrollHeight
  inspect(null)
  if(history.runs.length)await show(history.runs.at(-1).id)
}
async function create(count=$('#sessions').children.length) {
  const s=await api('',{title:'会话 '+(count+1)})
  input.value=''
  await refresh(s.id)
}
function error(e) {$('#notice').textContent=e.message}
function lock(value) {
  busy=value
  for(const s of ['#send','#profile','#new','textarea'])$(s).disabled=value
}
async function profile() {
  sessionStorage.setItem('mini-profile',$('#profile').selectedIndex)
  const key='mini-user-'+$('#profile').selectedIndex
  const identity=()=>{
    const value=localStorage.getItem(key)||crypto.randomUUID()
    localStorage.setItem(key,value)
    return value
  }
  token=navigator.locks?await navigator.locks.request(key,identity):identity()
  sid=null
  input.value=''
  $('#sessions').replaceChildren()
  chat.replaceChildren()
  todos=[]
  inspect(null)
  await refresh()
}
const hint='天气和搜索为模拟数据 · 可批量创建与更新待办 · 删除需单独确认'
async function streamChat(prompt,id) {
  const response=await fetch(base+'/'+sid+'/stream',{
    method:'POST',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},
    body:JSON.stringify({prompt,request_id:id})
  })
  if(!response.ok)throw Error('请求失败 ('+response.status+')')
  const reader=response.body.pipeThrough(new TextDecoderStream()).getReader()
  const events=[]
  const names={context:'构建上下文',call:'调用工具',result:'已收到结果',model_retry:'重试模型',decision:'模型已响应',recovered:'已恢复回执'}
  let buffer='', final=false
  while(true) {
    const chunk=await reader.read()
    if(chunk.done)break
    buffer+=chunk.value
    const frames=buffer.split('\n\n')
    buffer=frames.pop()
    for(const frame of frames) {
      if(!frame.startsWith('data: ')) continue
      const e=JSON.parse(frame.slice(6))
      if(e.event==='error')throw Error(e.detail)
      if(e.event==='final'){final=true;continue}
      events.push(e)
      if(names[e.event]) $('#notice').textContent=names[e.event]+' '+(e.tool||'')
      if(tab===0) inspect({state:'运行中',id,trace:events,context:{}})
    }
  }
  if(!final)throw Error('连接中断，保留原文重新发送可核实原请求。')
}
$('form').onsubmit=async e=>{
  e.preventDefault()
  const prompt=input.value.trim()
  if(!prompt || busy || !sid)return
  lock(true)
  if(pending?.prompt!==prompt || pending?.sid!==sid)pending={sid,prompt,id:crypto.randomUUID()}
  $('#notice').textContent='正在运行…'
  try {
    await streamChat(prompt,pending.id)
    pending=null
    input.value=''
    await refresh(sid)
    $('#notice').textContent=hint
  } catch(e) {error(e)} finally {lock(false);input.focus()}
}
input.onkeydown=e=>{
  if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();$('form').requestSubmit()}
}
async function load(fn) {
  lock(true)
  try {await fn();$('#notice').textContent=hint} catch(e){error(e)} finally{lock(false)}
}
$('#profile').onchange=()=>load(profile)
$('#new').onclick=()=>load(create)
$('#inspect').onclick=()=>$('aside').classList.add('open')
$('#close').onclick=()=>$('aside').classList.remove('open')
document.querySelectorAll('#tabs button').forEach((b,i)=>b.onclick=()=>{tab=i;inspect(active)})
load(profile)
