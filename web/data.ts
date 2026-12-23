export type Signal = {status:string,source:string}
export type Car = {
  hardware?:{hw4:Signal,matrix:Signal}, wheel_inches?:number,
  listing_id:string, inventory_type:'used'|'new'|'demo', year:number, model:string,
  drive:string, trim_group:string, mileage_mi:number|null, interior:string, history:string,
  sticker_cents:number, transport_cents:number|null, transport_status:string,
  last_seen_utc:string, evidence:string,
  analysis:null|{sample_size:number, comparable_ids:string[], median_cents?:number,
    delta_cents?:number, delta_pct?:number, q25_cents?:number, q75_cents?:number}
}
type Score = {count:number, year_mae_cents:number, peer_mae_cents:number}
export type Snapshot = {
  backtest?:{shared:Score, all:Score}
  source:string, schema_version:number, listings:Car[], as_of_utc:string,
  events:{listing_id:string, at_utc:string, sticker_cents:number, kind:string}[],
  scan_health:{at_utc:string,status:string}[]
}
export async function snapshot(): Promise<Snapshot> {
  const response = await fetch(import.meta.env.BASE_URL+'inventory.json')
  if (!response.ok) throw Error()
  const data:Snapshot = await response.json()
  if (data.schema_version !== 1 || data.source !== 'synthetic' || !data.listings?.length ||
      !data.events?.length || !data.scan_health?.length) throw Error()
  if ('backtest' in data) {
    const lab=data.backtest
    if (!lab || [lab.shared,lab.all].some(s=>!s || s.count<1 ||
        ![s.count,s.year_mae_cents,s.peer_mae_cents].every(n=>Number.isSafeInteger(n) && n>=0))
        || lab.shared.count>lab.all.count) throw Error()
  }
  const ids = new Set(data.listings.map(c=>c.listing_id))
  if (ids.size!==data.listings.length || !ids.has('DEMO-000') ||
      data.listings.some(c=>!/^DEMO-[0-9]{3}$/.test(c.listing_id) ||
        !Number.isFinite(c.sticker_cents) ||
        (c.analysis && !c.analysis.comparable_ids.every(id=>ids.has(id) && id!==c.listing_id))) ||
      data.events.some(e=>!ids.has(e.listing_id))) throw Error()
  return data
}

export const defaults = {kind:'Used', model:'Both models', budget:'38000', miles:'75000',
  year:'2023', interior:'Any', awd:false, clean:false, shipping:true, pending:true}
export type Filters = typeof defaults
export function budgetCents(f:Filters) {
  if(!/^\d+(\.\d{1,2})?$/.test(f.budget)) return null
  const cents=Math.round(Number(f.budget)*100)
  return Number.isSafeInteger(cents) && cents>0?cents:null
}
export function matches(c:Car, f:Filters) {
  const maximum=budgetCents(f)
  if(maximum===null) return false
  const used = c.inventory_type==='used'
  if (used !== (f.kind==='Used') || (f.model!=='Both models' && c.model!==f.model)) return false
  if (c.year<Number(f.year) || (c.mileage_mi===null ? used : c.mileage_mi>Number(f.miles))) return false
  if (f.awd && c.drive!=='AWD' || used && f.clean && c.history!=='clean') return false
  if (f.interior!=='Any' && c.interior!==f.interior) return false
  if (used && f.shipping && c.transport_cents===null && !f.pending) return false
  return c.sticker_cents+(used && f.shipping ? c.transport_cents??0 : 0)<=maximum
}
