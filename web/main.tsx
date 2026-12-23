import {useEffect, useRef, useState} from 'react'
import {createRoot} from 'react-dom/client'
import {snapshot, defaults, matches, budgetCents, type Filters, type Car, type Snapshot, type Signal} from './data'
import './style.css'

const repo = 'https://github.com/JieHou3/YRadar'
const usd = new Intl.NumberFormat('en-US',{style:'currency',currency:'USD',maximumFractionDigits:0})
const exactUsd = new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'})
const money = (n:number)=>(n%100?exactUsd:usd).format(n/100)
const date = (s:string)=>s.slice(5,10).replace('-', '/')
const label = (c:Car)=>c.year+' '+c.model
const fee = (c:Car)=>c.inventory_type!=='used'?'Cash price only':c.transport_cents===null?'Quote pending':
  money(c.transport_cents)+' '+c.transport_status
const total = (c:Car)=>c.inventory_type!=='used'?'—':c.transport_cents===null?'Pending':money(c.sticker_cents+c.transport_cents)

function Controls({f,set}:{f:Filters,set:(f:Filters)=>void}) {
  const select = (key:keyof Filters,title:string,options:string[])=><label>{title}
    <select value={String(f[key])} onChange={e=>set({...f,[key]:e.target.value})}>
      {options.map(o=><option key={o}>{o}</option>)}</select></label>
  const field = (key:keyof Filters,title:string)=><label>{title}
    <input type="number" min={key==='budget'?'0.01':'1'} step={key==='budget'?'0.01':'1'} value={String(f[key])} onChange={e=>set({...f,[key]:e.target.value})}/></label>
  const check = (key:keyof Filters,title:string)=><label className="check">
    <input type="checkbox" checked={!!f[key]} onChange={e=>set({...f,[key]:e.target.checked})}/>{title}</label>
  return <section className="filters">
    <div className="fields">
      {select('kind','Inventory',['Used','New & Demo'])}
      {select('model','Model',['Both models','Model Y','Model 3'])}
      {field('budget','Max price ($)')}{field('miles','Max miles')}
      {select('year','From year',['2023','2024','2025','2026'])}
      {select('interior','Interior',['Any','Black','White'])}
    </div>
    <div className="bar">{check('awd','AWD only')}{f.kind==='Used' && <>
      {check('clean','Clean history')}{check('shipping','Include transport')}
      {f.shipping && check('pending','Keep pending quotes')}</>}
      <button className="link end" onClick={()=>set(defaults)}>Reset filters</button>
    </div>
  </section>
}

function signal(s?:Signal) {
  if(!s) return 'Unverified'
  if(s.source==='tesla_listing') {
    if(s.status==='confirmed') return 'Confirmed · Listing'
    if(s.status==='unlikely') return 'Absent · Listing'
    if(s.status==='likely') return 'Likely · Listing'
    return 'Conflicting listing data'
  }
  if(s.source==='vin_mixed_production') return 'Unknown · Mixed production'
  if(s.source==='vin') return 'Unknown · No cutoff'
  return (s.status==='likely'?'Likely':'Unlikely')+(s.source==='vin_model_year'?' · Model year':' · Production clue')
}

function Facts({c}:{c:Car}) {
  return <dl>{Object.entries({
    Inventory:c.inventory_type, Sticker:money(c.sticker_cents),Transport:fee(c),
    'With transport':total(c), Mileage:c.mileage_mi===null?'Unknown':c.mileage_mi.toLocaleString('en-US')+' mi',
    Interior:c.interior, History:c.inventory_type==='used'?c.history:'—',
    Wheels:c.wheel_inches?c.wheel_inches+' in':'Unknown',
    HW4:signal(c.hardware?.hw4), 'Matrix lights':!c.hardware?.matrix && c.evidence==='mixed_production'?
      'Unknown · Mixed production':signal(c.hardware?.matrix)
  }).map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
}

function History({data,c}:{data:Snapshot,c:Car}) {
  const end = Date.parse(data.as_of_utc)
  const span = 30*86400000
  const events = data.events.filter(e=>e.listing_id===c.listing_id)
  const prices = events.map(e=>e.sticker_cents)
  const max = Math.max(...prices), min = Math.min(...prices)
  const x = (s:string)=>Math.max(0, 300*(1-(end-Date.parse(s))/span))
  const y = (p:number)=>max===min?32:8+48*(max-p)/(max-min)
  const steps = events.map((e,i)=>{
    if(e.kind==='removed') return ''
    return 'M'+x(e.at_utc)+' '+y(e.sticker_cents)+' H'+(events[i+1]?x(events[i+1].at_utc):300)+
      (events[i+1]?.kind==='price_drop'?' V'+y(events[i+1].sticker_cents):'')
  }).join(' ')
  return <><h3>Sticker history · 30 days</h3>
    <svg viewBox="0 0 306 64" role="img" aria-label="Asking price over time">
      {[8,32,56].map(n=><path key={n} d={'M0 '+n+'H300'} stroke="#e1ebe9"/>)}
      <path d={steps} stroke="#008576" strokeWidth="2.5" fill="none"/>
      <circle cx="300" cy={y(c.sticker_cents)} r="4" fill="#008576"/>
    </svg>
    <small>{events.filter(e=>Date.parse(e.at_utc)>=end-span).map(e=>
      date(e.at_utc)+' '+e.kind.replace('_',' ')+' '+money(e.sticker_cents)).join(' · ')||'No changes in this window'}</small>
  </>
}

function Budget({c,f}:{c:Car,f:Filters}) {
  const shipping = c.inventory_type==='used' && f.shipping
  const pending = shipping && c.transport_cents===null
  const estimate = shipping && c.transport_status==='estimated'
  const amount = c.sticker_cents + (shipping ? c.transport_cents??0 : 0)
  const maximum=budgetCents(f)
  if(maximum===null) return <p>Enter a positive budget with up to two decimal places.</p>
  const gap = maximum - amount
  const basis = pending?'before transport':estimate?'with estimated transport':
    shipping?'with quoted transport':c.inventory_type==='used'?'on sticker only':'on cash price'
  const status = gap<0?money(-gap)+' over budget':gap===0?'At budget':money(gap)+' under budget'
  return <div className={'budget '+(gap<0 || pending?'caution':'')}>
    <b>{status}</b> {basis}
    {pending && gap>=0 && <div>Quote pending. Transport must be {money(gap)} or less to stay within budget.</div>}
    {estimate && <div>Check the final quote before relying on this total.</div>}
  </div>
}

function Backtest({lab}:{lab:NonNullable<Snapshot['backtest']>}) {
  const dialog=useRef<HTMLDialogElement>(null)
  const [all,setAll]=useState(false)
  const sample=all?lab.all:lab.shared
  const bars:[string,number][]=[
    ['Model and year',sample.year_mae_cents],
    [all?'Peers with fallback':'Comparable vehicles',sample.peer_mae_cents]
  ]
  const scale=Math.max(lab.all.year_mae_cents,lab.shared.year_mae_cents,lab.all.peer_mae_cents,lab.shared.peer_mae_cents,1)
  return <>
    <button className="link study" onClick={()=>dialog.current?.showModal()}>Explore the 90-day Model Y backtest ↗</button>
    <dialog ref={dialog} aria-labelledby="study-title">
      <div className="bar"><small>SYNTHETIC MODEL Y · OFFLINE TEST</small>
        <button className="link end" onClick={()=>dialog.current?.close()}>Close</button></div>
      <h2 id="study-title">How close were the estimates?</h2>
      <p>A separate experiment tracks 1,800 simulated vehicles. Each day uses only earlier scans to estimate the first asking price.</p>
      <div className="timeline"><span>60 days<br/>History</span><span>15 days<br/>Validation</span><span>15 days<br/>Holdout</span></div>
      <h3>Final 15 days · {lab.shared.count} of {lab.all.count} cars had enough peers</h3>
      <div className="switch">
        <button aria-pressed={!all} onClick={()=>setAll(false)}>Shared sample</button>
        <button aria-pressed={all} onClick={()=>setAll(true)}>All vehicles</button>
      </div>
      <div aria-live="polite">
        <small>Mean absolute error · {sample.count} cars · Lower is better</small>
        {bars.map(([title,amount])=><div className="metric" key={title}>
          <div>{title}<b>{money(amount)}</b></div>
          <div className="track"><div style={{width:(100*amount/scale)+'%'}}/></div>
        </div>)}
        <p>{all?'For the remaining '+(lab.all.count-lab.shared.count)+' cars, the fallback uses the year median, then the model median.':
          'Both methods are scored on the same cars. Vehicles with fewer than ten peers are excluded.'}</p>
      </div>
      <p>Simulated prices depend on trim and mileage, favoring the peer method. These errors cannot predict accuracy on real listings.</p>
      <a href={repo+'/blob/main/docs/backtest.md'}>Method and reproduction steps ↗</a>
    </dialog>
  </>
}

function Detail({c,data,go,f}:{c:Car,data:Snapshot,go:(id:string)=>void,f:Filters}) {
  const a=c.analysis, delta=a?.delta_cents??0
  return <aside className="box" id="detail">
    <small>{c.listing_id} · Observed {date(c.last_seen_utc)} UTC</small>
    <h2>{label(c)} <span>{c.trim_group} {c.drive}</span></h2>
    <Budget c={c} f={f}/>
    {a && <div className="insight">
      <div>Sticker comparison · {money(c.sticker_cents)}</div>
      {a.median_cents ? <>
        <strong>{delta===0?'At median':money(Math.abs(delta))+(delta>0?' below':' above')+' median'}</strong>
        {Math.abs(a.delta_pct!)}% difference · {a.sample_size} peers · {money(a.median_cents)} median
        <div>Middle 50% · {money(a.q25_cents!)} – {money(a.q75_cents!)}</div>
      </>:<>Only {a.sample_size} peers observed · 10 needed</>}
      {data.backtest && <Backtest lab={data.backtest}/>}
      <details><summary>How were peers selected?</summary>
        Same model, year, trim, drive and history within 10,000 miles. One sticker per car over 30 days.
        The synthetic sample stays fixed when filters change.
        {a.comparable_ids.map(id=>{
          const peer=data.listings.find(v=>v.listing_id===id)!
          return <button className="peer" key={id} onClick={()=>go(id)}>{id} · {peer.mileage_mi} mi · {money(peer.sticker_cents)}</button>
        })}
      </details>
    </div>}
    <Facts c={c}/>
    {a && <History c={c} data={data}/>}
    <details className="evidence"><summary>How reliable is the hardware evidence?</summary>
      <p>Listing confirmations use explicit fields in the synthetic example. Model-year and production clues are estimates. Check the actual hardware and headlight photos before buying.</p>
      {c.hardware?.hw4.source==='tesla_listing' && c.hardware.hw4.status==='unknown' &&
        <p>This example lists both HW3 and HW4. Conflicting entries override the year estimate.</p>}
      {c.evidence==='mixed_production' &&
        <p>Early Austin Model Y builds used both light types. The production sequence cannot confirm the equipment.</p>}
      {c.model==='Model 3' && <p>Model Y production cutoffs are never applied to Model 3.</p>}
    </details>
  </aside>
}

function Replay({data}:{data:Snapshot}) {
  const [step,set]=useState(0)
  const [fault,setFault]=useState(false)
  const car=data.listings[0]
  const prices=data.events.filter(e=>e.listing_id===car.listing_id).map(e=>money(e.sticker_cents+car.transport_cents!))
  const stages=fault?data.scan_health.map((s,i)=>date(s.at_utc)+' · '+s.status.replace('_',' ')+' · '+
    ['Duplicate page detected. Keep the previous inventory.','Scan blocked. Delivery retry pending.',
     'Scan recovered. Retry delivered once.','Complete scan. No duplicate alert.'][i]):
    ['Watch '+car.listing_id+' with a $32,000 transport-inclusive budget.',
     prices[0]+' including transport · Above budget',prices[1]+' including transport · Entered budget',
     'Simulated alert · '+label(car)+' now matches at '+prices[1]]
  return <section className="box replay">
    <div className="bar"><h2>Alert simulator</h2><button className="link end" onClick={()=>{setFault(!fault);set(0)}}>{fault?'Price drop scenario':'Recovery scenario'}</button></div>
    <p>Fixed scenario · Browser only · No messages sent</p>
    <ol aria-live="polite">{stages.slice(0,step+1).map(s=><li key={s}>{s}</li>)}</ol>
    <div className="bar"><button disabled={step===stages.length-1} onClick={()=>set(step+1)}>{step===0?(fault?'Replay outage':'Replay price drop'):'Next step'}</button>
      <button className="link" onClick={()=>set(0)}>Reset replay</button></div>
  </section>
}

function Explorer({data}:{data:Snapshot}) {
  const [f,set]=useState(defaults)
  const [limit,more]=useState(12)
  const [selected,pick]=useState<Car[]>([])
  const [id,select]=useState(location.hash.slice(1))
  const [compare,show]=useState(false)
  useEffect(()=>{
    const change=()=>select(location.hash.slice(1))
    window.addEventListener('hashchange',change)
    return ()=>window.removeEventListener('hashchange',change)
  },[])
  const go=(key:string)=>{
    if(key) location.hash=key
    else history.replaceState(null,'',location.pathname+location.search)
    select(key)
    if(key && matchMedia('(max-width: 880px)').matches)
      requestAnimationFrame(()=>document.getElementById('detail')?.scrollIntoView())
  }
  const cars=data.listings.filter(c=>matches(c,f))
  const alternative=cars.findIndex(c=>c.model==='Model 3')
  if(alternative>2) cars.splice(2,0,...cars.splice(alternative,1))
  const current=data.listings.find(c=>c.listing_id===id)??cars[0]
  return <>
    <div className="bar headline"><div><small>INTERACTIVE DEMO · SYNTHETIC DATA</small>
      <h1>Inventory explorer</h1></div>
      <button className="outline end" onClick={()=>document.getElementById('replay')?.scrollIntoView()}>▷ Replay alerts</button>
    </div>
    <Controls f={f} set={v=>{set(v);go('');more(12)}}/>
    <div className="bar"><h2>{cars.length} matches</h2>
      <small>Snapshot · {data.as_of_utc.slice(0,10)}</small>
      {selected.length>0 && <button className="link" onClick={()=>{pick([]);show(false)}}>Clear selection</button>}
      <button className="end" disabled={selected.length<2} onClick={()=>show(!compare)}>{compare?'Close comparison':'Compare'} ({selected.length}/3)</button>
    </div>
    {compare && selected.length>=2 && <section className="compare">{selected.map(c=>
      <div className="box" key={c.listing_id}><small>{c.listing_id}</small><h2>{label(c)}</h2>
        {c.trim_group} {c.drive}<Facts c={c}/></div>)}</section>}
    <div className="grid">
      <section id="matches">
        {cars.length===0 && <div className="box">{budgetCents(f)===null?'Enter a positive budget with up to two decimal places.':'No results. Raise your budget or reset filters.'}</div>}
        {cars.slice(0,limit).map(c=>{
          const checked=selected.includes(c)
          const price=c.inventory_type==='used' && f.shipping && c.transport_cents!==null?total(c):money(c.sticker_cents)
          return <div className={'row '+(current===c?'active':'')} key={c.listing_id}>
            <input aria-label={'Compare '+c.listing_id} type="checkbox" checked={checked} disabled={!checked && selected.length===3}
              onChange={()=>{if(checked && selected.length===2) show(false)
                pick(checked?selected.filter(v=>v!==c):[...selected,c])}}/>
            <button className="car" onClick={()=>go(c.listing_id)}>
              <div><b>{label(c)} · {c.drive}</b><small>{c.listing_id} · {c.interior} · {c.mileage_mi?.toLocaleString('en-US')??'—'} mi</small></div>
              <div><b>{price}</b><small>{c.inventory_type!=='used'?c.inventory_type+' · cash':
                !f.shipping?'Sticker only':c.transport_cents===null?'Quote pending':'Incl. transport'}</small></div>
            </button>
          </div>
        })}
        {cars.length>limit && <button className="outline" onClick={()=>more(limit+12)}>Show more</button>}
      </section>
      {current && <div>
        <a className="back" href="#matches" onClick={e=>{e.preventDefault();document.getElementById('matches')?.scrollIntoView()}}>↑ Back to results</a>
        {!cars.includes(current) && <p>Peer outside current filters</p>}
        <Detail key={current.listing_id} c={current} data={data} go={go} f={f}/>
      </div>}
    </div>
    <div id="replay"><Replay data={data}/></div>
  </>
}
function App() {
  const [data,save]=useState<Snapshot>()
  const [failed,fail]=useState(false)
  function load(){fail(false);snapshot().then(save).catch(()=>fail(true))}
  useEffect(load,[])
  return <><header><nav><b>◉ YRadar</b><a className="end" href={repo}>View source</a>
    <a href={repo+'#desktop-app'}>Get YRadar ↗</a></nav></header>
    <main>{failed?<button onClick={load}>Load failed · Retry</button>:data?<Explorer data={data}/>:<p>Loading inventory…</p>}</main></>
}
createRoot(document.getElementById('root')!).render(<App/>)
