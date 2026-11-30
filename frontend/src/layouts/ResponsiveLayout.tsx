import type { ReactNode } from 'react'
/** 手機直向／桌機橫向的差異由 styles.css 的 media query 處理 */
export function ResponsiveLayout({ top, children }: { top: ReactNode; children: ReactNode }) {
  return <div className="shell">{top}<main>{children}</main></div>
}
