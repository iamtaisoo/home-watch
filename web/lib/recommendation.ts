import criteria from '../data/search-criteria.json' with {type:'json'};
export type Candidate={id:string;address:string;region:string;status:string;price_usd:number|null;beds:number|null;baths:number|null;area:number|null;lot:number|null;garage:number|null;specs_text:string;line:string[];details:string;adu_tag:string[];verified_at?:string|null;ranking_inputs?:{school_ratings?:number[];units?:number;owner_beds?:number;owner_laundry?:boolean;expansion_feasible?:boolean;flip?:boolean;major_road?:boolean}};
export function recommendation(x:Candidate){
 const good:string[]=[],missing:string[]=[],bad:string[]=[]; let preference=0;
 if(x.status==='unknown')missing.push('현재 판매 상태 미확인');
 const check=(label:string,value:number|null|undefined,min:number)=>{if(value==null||!Number.isFinite(value))missing.push(label+' 미확인');else if(value>=min)good.push(label);else bad.push(`${label} 미달 (${value.toLocaleString()} / ${min.toLocaleString()})`)};
 const schoolText=(x.line.find(t=>t.startsWith('🏫'))||'').split('⛳')[0].replace(/\([^)]*\)/g,'').replace(/K[-–]8/g,'통합학교');
 let ratings=x.ranking_inputs?.school_ratings||Array.from(schoolText.matchAll(/\b(10|[0-9])\b/g),m=>Number(m[1]));
 if(ratings.length===2&&/K[-–]8/.test(x.line.find(t=>t.startsWith('🏫'))||''))ratings=[ratings[0],ratings[0],ratings[1]];
 const school=(minimums:number[])=>{const actual=ratings.length>=minimums.length?ratings.slice(-minimums.length):[];minimums.forEach((m,i)=>check((minimums.length===3?['초등','중등','고등']:['중등','고등'])[i]+' 평점',actual[i],m));if(actual.length)preference+=actual.reduce((a,b)=>a+b,0)/30};
 let expansion=false;
 if(x.region==='mf'){
  const unitLine=x.line.find(t=>t.includes('유닛 구성'))||'';
  const listedUnits=Number(x.specs_text.match(/(\d+)\s*유닛/)?.[1]||0);
  const explicitMinimum=Array.from(unitLine.matchAll(/[×x]\s*(\d+)/g),m=>Number(m[1])).reduce((a,b)=>a+b,0);
  const units=x.ranking_inputs?.units??(listedUnits||(explicitMinimum>=3?explicitMinimum:0));
  check('3유닛 이상',units||null,criteria.multifamily.min_units);
  // Total building bedrooms never count as bedrooms of the owner's unit.
  const owner=x.ranking_inputs?.owner_beds??(/가장 큰 유닛이 2|3베드 유닛.*없|3베드라.*미달/.test(unitLine)?2:/3\s*(?:bd|베드)/i.test(unitLine)?3:null);
  check('오너 유닛 침실',owner,criteria.multifamily.owner_unit_min_bedrooms);
  school([8,8,9]);
  const laundry=x.line.find(t=>t.includes('세탁:'))||'';
  const privateLaundry=x.ranking_inputs?.owner_laundry??(/전 유닛 인유닛|오너 유닛.*인유닛|메인 유닛.*전용|전 유닛 세탁 훅업|유닛별 세탁 훅업/.test(laundry)?true:null);
  if(privateLaundry===true)good.push(/훅업/.test(laundry)?'오너 세탁 훅업 (설치 필요)':'오너 전용 세탁');else if(privateLaundry===false)bad.push('오너 전용 세탁 미달');else missing.push('오너 전용 세탁·개조 가능성 미확인');
  missing.push('멀티패밀리 예산 상한 미정');
 }else{
  const sea=x.region==='sea',c=sea?criteria.single_family.seattle:criteria.single_family.bay_area;
  check('침실',x.beds,c.min_bedrooms);check('욕실',x.baths,c.min_bathrooms);check('실내 sqft',x.area,c.min_living_sqft);check('대지 sqft',x.lot,criteria.single_family.min_lot_sqft);school([9,9]);
  let cap:number|null=null;
  if(!sea){const caps=criteria.single_family.bay_area.price_caps_usd;const city=Object.keys(caps).find(city=>x.address.includes(', '+city+','));cap=city?caps[city as keyof typeof caps]:x.address.includes(', Sunnyvale,')&&x.beds===3?3000000:null;
   if(cap==null)missing.push('지역별 예산 상한 미정');else if(x.price_usd==null)missing.push('가격 미확인');else if(x.price_usd>cap)bad.push('지역 예산 초과');else good.push('지역 예산 이내');
   for(const [key,label] of [['flip','플립'],['major_road','대로변']] as const){const flag=x.ranking_inputs?.[key];if(flag===true)bad.push(label+' 제외 조건');else if(flag==null)missing.push(label+' 여부 미확인')}
   expansion=x.beds===3&&x.lot!=null&&x.lot>=7000&&x.ranking_inputs?.expansion_feasible!==false;
   if(expansion)missing.push('3베드 확장 예외: 확장·인허가 확인 필요');
  }else{
   const transit=x.line.find(t=>/역/.test(t)&&!/💬/.test(t))||'';
   const minutes=transit.match(/(?:—|역)\s*~?\s*(\d+)\s*분/);
   if(!(minutes&&Number(minutes[1])<=7&&x.price_usd!=null&&x.price_usd<=2300000))missing.push('Seattle 공통 예산 상한 미정');
   if(minutes){if(Number(minutes[1])<=7&&x.price_usd!=null&&x.price_usd<=2300000){preference+=3;good.push('경전철 7분·$2.3M 이내')}else missing.push('경전철 하위검색 기준 밖 (공통 탈락 아님)')}else missing.push('역 운전시간 미확인');
   if(/Newport/.test(schoolText)&&ratings.length>=3&&ratings.slice(-3).every(n=>n===10)&&x.garage!=null&&x.garage>=3){preference+=3;good.push('Newport 10/10/10·차고 3대')}
  }
 }
 const golf=x.line.find(t=>t.startsWith('⛳'))||'';const gm=golf.match(/(?:—\s*~?\s*|\)\s*[—~]?\s*|\s)(\d+)\s*분/);if(gm){preference+=Math.max(0,1-Number(gm[1])/30);good.push('골프장 '+gm[1]+'분 (원본)')}
 if(x.line.some(t=>t.includes('여자 골프팀')))preference+=.5;
 if(x.lot!=null)preference+=Math.min(x.lot/70000,1);
 if(x.adu_tag.length)preference+=.25;
 const unavailable=['pending','sold','off_market'].includes(x.status);
 // Strict failures precede preference points. Expansion exceptions stay below baseline fits.
 const tier=unavailable?4:bad.length===0?0:expansion&&bad.every(t=>/침실|욕실|실내 sqft/.test(t))?1:2;
 const middleHigh=ratings.length>=2?ratings.slice(-2):[];
 const schoolFloor=middleHigh.length?Math.min(...middleHigh):-1;
 const schoolAverage=middleHigh.length?middleHigh.reduce((a,b)=>a+b,0)/middleHigh.length:-1;
 const livingTarget=x.region==='sea'?3000:2000;
 const areaFactor=x.area?Math.max(.5,livingTarget/x.area):1.25;
 const lotFactor=x.lot?Math.max(.25,7000/x.lot):1.25;
 // Transparent comparison heuristic, not an appraisal or predicted investment return.
 const valueCost=x.price_usd!=null?x.price_usd*(.75+.15*areaFactor+.10*lotFactor):Infinity;
 const elementary=ratings.length>=3?ratings[0]:-1;
 return {elementary,valueCost,schoolFloor,schoolAverage,tier,failures:bad.length,unknowns:missing.length,preference,good,bad,missing,label:unavailable?'판매 중 후보 제외':tier===0?'원본 조건 우선 후보':tier===1?'3베드 확장 검토 후보':'조건 미달 항목 있음',basis:'원본 조건 기반 · 학군 배정/인허가 검증 전'};
}
export function compareRecommended(a:Candidate,b:Candidate){const x=recommendation(a),y=recommendation(b);const unavailable=(c:Candidate)=>['pending','sold','off_market'].includes(c.status)?1:0;return unavailable(a)-unavailable(b)||y.schoolFloor-x.schoolFloor||y.schoolAverage-x.schoolAverage||y.elementary-x.elementary||x.tier-y.tier||x.failures-y.failures||x.valueCost-y.valueCost||x.unknowns-y.unknowns||(a.price_usd??Infinity)-(b.price_usd??Infinity)||y.preference-x.preference||a.id.localeCompare(b.id)}
