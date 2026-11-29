import type { Metadata } from 'next';
import './globals.css';
export const metadata: Metadata={title:'Home Watch · Seattle & Bay Area',description:'학군, 골프, 교통까지 함께 비교하는 우리 가족의 집 찾기'};
export default function RootLayout({children}:Readonly<{children:React.ReactNode}>){return <html lang="ko"><body>{children}</body></html>}
