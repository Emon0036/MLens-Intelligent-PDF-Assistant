import { BookOpenText, Calculator, FileText, Image, ScanLine, Table2 } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'

export const sourceKinds = {
  text: { name: 'Text', Icon: FileText },
  table: { name: 'Table', Icon: Table2 },
  figure: { name: 'Figure', Icon: Image },
  formula: { name: 'Formula', Icon: Calculator },
}

export function BrandMark({ small = false }) {
  return <span className={`brand-mark${small ? ' brand-mark-small' : ''}`} aria-hidden="true"><ScanLine /></span>
}

export function IconButton({ label, icon: Icon, ...props }) {
  return <button type="button" className="icon-button" aria-label={label} title={label} {...props}><Icon aria-hidden="true" /></button>
}

export function BookIcon() {
  return <span className="book-icon" aria-hidden="true"><BookOpenText /></span>
}

function useMedia(query) {
  const [matches, setMatches] = useState(() => matchMedia(query).matches)
  useEffect(() => {
    const media = matchMedia(query)
    const update = () => setMatches(media.matches)
    media.addEventListener('change', update)
    update()
    return () => media.removeEventListener('change', update)
  }, [query])
  return matches
}

export function usePanels() {
  const leftCompact = useMedia('(max-width: 820px)')
  const rightCompact = useMedia('(max-width: 1150px)')
  const [desktop, setDesktop] = useState({ left: true, right: true })
  const [drawer, setDrawer] = useState(null)

  function panel(side, compact) {
    return {
      side,
      compact,
      open: compact ? drawer === side : desktop[side],
      setOpen: (open) => compact
        ? setDrawer((current) => open ? side : current === side ? null : current)
        : setDesktop((current) => ({ ...current, [side]: open })),
    }
  }
  return { left: panel('left', leftCompact), right: panel('right', rightCompact) }
}

export function SidePanel({ panel, label, children }) {
  const dialog = useRef(null)
  const { compact, open, side, setOpen } = panel
  useEffect(() => {
    if (!compact) return
    const element = dialog.current
    if (open && !element.open) element.showModal()
    if (!open && element.open) element.close()
  }, [compact, open])

  if (!compact) {
    return open ? <aside aria-label={label} className={`side-panel panel-${side}`}>{children}</aside> : null
  }
  return (
    <dialog ref={dialog} aria-label={label} className={`drawer drawer-${side}`}
      onCancel={(event) => { event.preventDefault(); setOpen(false) }}
      onClick={(event) => { if (event.target === event.currentTarget) setOpen(false) }}>
      <aside className={`side-panel panel-${side}`}>{children}</aside>
    </dialog>
  )
}
