import type {Candidate} from './recommendation';
export type ListingRecord=Candidate & {
 url:string;region:string;source_status_text:string;price_text:string;match:string;
 images:string[];source_urls:string[];trend:string[];note:string[];cond:string[];verdict:string[];
 coordinates?:{lat:number;lng:number};verification_url?:string|null;
 status_checked_at?:string|null;status_source_url?:string|null;status_evidence?:string;
 last_status_attempt_at?:string|null;status_check_error?:string|null;status_attempt_urls?:string[];
 price_checked_at?:string;price_source_url?:string;
};
