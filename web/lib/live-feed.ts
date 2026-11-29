// Public US-only evidence feed; never point this at a private asset configuration.
const feedBase = 'https://raw.githubusercontent.com/iamtaisoo/home-watch/main/data/feed.json';
const allowedStatuses = new Set(['active','pending','sold','off_market','unknown']);
export async function liveListings<T extends {id:string;address:string;status:string}>(baseline:T[], revision?:string|null):Promise<T[]>{
 try{
  const url=revision&&/^[a-f0-9]{40}$/.test(revision)?feedBase.replace('/main/',`/${revision}/`):`${feedBase}?minute=${Math.floor(Date.now()/60000)}`;
  const response=await fetch(url,{signal:AbortSignal.timeout(10000),cache:'no-store'});
  if(!response.ok)return baseline;
  const feed=await response.json() as {listings?:Record<string,unknown>[]};
  if(!Array.isArray(feed.listings)||feed.listings.length>2000)return baseline;
  const rows=new Map(baseline.map(x=>[x.id,{...x}]));
  const fields=['status','status_checked_at','status_source_url','status_evidence','last_status_attempt_at','status_check_error','price_usd','price_text','price_checked_at','price_source_url','price_history'];
  for(const patch of feed.listings){
   if(typeof patch.id!=='string'||typeof patch.address!=='string'||!allowedStatuses.has(String(patch.status)))continue;
   const previous=rows.get(patch.id);
   if(previous){
    if(previous.address!==patch.address)continue;
    const safe=Object.fromEntries(fields.filter(k=>k in patch).map(k=>[k,patch[k]]));
    // A price must have its own verification date; status-only patches preserve original prices.
    if(!patch.price_checked_at){delete safe.price_usd;delete safe.price_text;delete safe.price_history;}
    rows.set(patch.id,{...previous,...safe});
   }else if(patch.origin==='agent'&&Array.isArray(patch.line)&&Array.isArray(patch.images)&&typeof patch.details==='string'){
    rows.set(patch.id,{...patch,note:[],verdict:[]} as unknown as T);
   }
  }
  return [...rows.values()];
 }catch{return baseline;}
}
