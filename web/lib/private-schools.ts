import schools from '../data/private-schools.json' with {type:'json'};
import fees from '../data/private-school-tuition.json' with {type:'json'};
export type Coordinates={lat:number;lng:number};
export function distanceKm(a:Coordinates,b:Coordinates){const r=Math.PI/180,dlat=(b.lat-a.lat)*r,dlon=(b.lng-a.lng)*r;const h=Math.sin(dlat/2)**2+Math.cos(a.lat*r)*Math.cos(b.lat*r)*Math.sin(dlon/2)**2;return 6371.0088*2*Math.atan2(Math.sqrt(h),Math.sqrt(1-h))}
export function nearbyPrivateSchools(x:{address:string;region:string;coordinates?:Coordinates}){
 const region=x.region==='sea'||x.address.includes(', WA ')?'sea':'bay';
 return schools.filter(s=>s.region===region).map(s=>{const km=x.coordinates&&s.coordinates?distanceKm(x.coordinates,s.coordinates):null;return {...s,tuition:fees[s.id as keyof typeof fees]||null,distance_km:km==null?null:Math.round(km*10)/10,distance_miles:km==null?null:Math.round(km/1.609344*10)/10,distance_method:'approximate_straight_line',route_url:'https://www.google.com/maps/dir/?'+new URLSearchParams({api:'1',origin:x.address,destination:s.address,travelmode:'driving'}).toString()}}).sort((a,b)=>(a.distance_km??Infinity)-(b.distance_km??Infinity)||a.id.localeCompare(b.id));
}
export function privateSchoolHighlights(rows:ReturnType<typeof nearbyPrivateSchools>){const academic=rows.find(s=>s.category==='일반 사립'),faith=rows.find(s=>s.category!=='일반 사립');return [academic,faith].filter((s):s is NonNullable<typeof s>=>!!s)}
