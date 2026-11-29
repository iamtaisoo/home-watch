import assert from 'node:assert/strict';
import {liveListings} from '../lib/live-feed.ts';
import fees from '../data/private-school-tuition.json' with {type:'json'};
const baseline=[{id:'1',address:'10 Main St',status:'active',price_usd:100,images:['original.jpg'],line:['school'],note:['visit']}];
globalThis.fetch=async()=>Response.json({listings:[{id:'1',address:'10 Main St',status:'pending',status_checked_at:'2026-11-29',price_usd:50}]});
let rows=await liveListings(baseline);
assert.equal(rows[0].status,'pending');assert.equal(rows[0].price_usd,100);
assert.deepEqual(rows[0].images,['original.jpg']);assert.deepEqual(rows[0].note,['visit']);
globalThis.fetch=async()=>Response.json({listings:[{id:'1',address:'10 Main St',status:'active',price_usd:50,price_checked_at:'2026-11-29'}]});
rows=await liveListings(baseline);assert.equal(rows[0].price_usd,50);
globalThis.fetch=async()=>{throw Error('offline')};assert.deepEqual(await liveListings(baseline),baseline);
assert.equal(fees['harker-lower'].grade1.annual_usd,51550);
assert.equal(fees['harker-middle'].grade7.annual_usd,61450);
assert.equal(fees['harker-upper'].grade7.status,'not_offered');
assert.equal(fees.valley.grade1.status,'other_campus');
assert.equal(fees.valley.grade7.annual_usd,32930);
assert.equal(fees.waprep.academic_year,'2027-2028');
for(const school of Object.values(fees))for(const grade of [school.grade1,school.grade7]){
 if(grade.status==='not_offered')assert.equal(grade.annual_usd,null);
 else assert.ok(grade.annual_usd>0);
 assert.ok(school.source_url.startsWith('https://'));
}
console.log('Live-feed merge, stale fallback, separate price evidence and grade/campus tuition checks passed');
