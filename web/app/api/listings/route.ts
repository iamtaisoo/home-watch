import baselineData from '../../../data/listings.json';
import type {ListingRecord} from '../../../lib/listing';
const baseline=baselineData as unknown as ListingRecord[];
import {liveListings} from '../../../lib/live-feed';
import {nearbyPrivateSchools,privateSchoolHighlights} from '../../../lib/private-schools';
import {propertyInsights} from '../../../lib/property-insights';
import {recommendation,compareRecommended} from '../../../lib/recommendation';
export async function GET(request: Request) {
 const q=new URL(request.url).searchParams;
 const listings=await liveListings(baseline,q.get('feed_revision'));
 let rows=listings.filter(x=>(!q.get('region')||x.region===q.get('region'))&&(!q.get('q')||x.details.toLowerCase().includes(q.get('q')!.toLowerCase()))&&(!q.get('status')||x.status===q.get('status'))&&(!q.get('beds')||(x.beds||0)>=Number(q.get('beds')))&&(!q.get('max')||Number(x.price_usd)<=Number(q.get('max'))));
 if(!q.get('sort')||q.get('sort')==='recommended')rows.sort(compareRecommended);
 if(q.get('sort')==='price')rows.sort((a,b)=>(a.price_usd||0)-(b.price_usd||0));
 if(q.get('sort')==='area')rows.sort((a,b)=>(b.area||0)-(a.area||0));
 const all=listings;
 const lastStatusCheck=all.map(x=>x.status_checked_at||x.verified_at||'').sort().at(-1)||null;
 const summary={total:all.length,sea:all.filter(x=>x.region==='sea').length,bay:all.filter(x=>x.region==='bay').length,mf:all.filter(x=>x.region==='mf').length,status_date:lastStatusCheck,status_count:all.filter(x=>lastStatusCheck&&(x.status_checked_at||x.verified_at)===lastStatusCheck).length};
 return Response.json({summary,as_of:'2026-11-28',baseline:'2026-11-26',total:listings.length,count:rows.length,listings:rows.map(x=>{const privateSchools=nearbyPrivateSchools(x);return {...x,recommendation:recommendation(x),insights:propertyInsights(x),private_schools:privateSchools,private_school_highlights:privateSchoolHighlights(privateSchools)}})});
}
