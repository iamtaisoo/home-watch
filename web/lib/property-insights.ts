import teams from '../data/girls-golf.json' with {type:'json'};
import type {Candidate} from './recommendation';
export function propertyInsights(x:Candidate & {trend?:string[];cond?:string[];note?:string[];verdict?:string[]}){
 const school=x.line.find(t=>t.startsWith('🏫'))||'';
 const team=[...teams].sort((a,b)=>b.school.length-a.school.length).find(t=>school.includes(t.school+' HS')||school.includes(t.school+' High')||t.school==='Mercer Island'&&school.includes('Mercer Island schools'));
 const condition=[...(x.cond||[]),...(x.note||[]),...(x.verdict||[])];
 const relevant=condition.filter(t=>/수리|원형|노후|리모델링|재건축|철거|토지 가치|신축|증축|확장|플립/.test(t));
 const teardown=relevant.some(t=>/철거|재건축/.test(t));
 const fixer=relevant.some(t=>/수리 필요|원형 그대로|노후/.test(t));
 const renovation=relevant.some(t=>/리모델링|증축|확장/.test(t));
 const type=teardown?'철거·재건축 검토':fixer?'픽서어퍼·수리 검토':renovation?'리모델링·확장 검토':relevant.some(t=>/신축/.test(t))?'신축':'상태 미확인';
 return {type,condition_notes:relevant,history:x.trend||[],price_per_living_sqft:x.price_usd&&x.area?Math.round(x.price_usd/x.area):null,price_per_lot_sqft:x.price_usd&&x.lot?Math.round(x.price_usd/x.lot):null,team:team||null,risks:['수리·철거·설계·증축 비용 미확인','용도지역·셋백·FAR·ADU 허가 미확인','공사 중 보유비·세금·매도비를 포함한 총투입비 확인 필요'],basis:'원본 메모 기반 · 공사비/인허가 실사 전'};
}
