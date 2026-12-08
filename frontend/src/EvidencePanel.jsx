import { ArrowUpRight, ChevronLeft, ChevronRight, FileStack, FileText, PanelRightClose } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { figureImageUrl, getTable, originalPdfUrl, pageImageUrl } from './api.js'
import { IconButton, sourceKinds } from './ui.jsx'

export function sourceKey({ type, label, page, section }) {
  return JSON.stringify([type, label, page, section])
}

function PreviewImage({ url, alt }) {
  const [status, setStatus] = useState('loading')
  return <div className={`preview-image${status === 'ready' ? ' image-ready' : ''}`}>
    {status === 'loading' && <p role="status">Loading preview…</p>}
    {status === 'error' ? <p role="status">Preview unavailable. Try opening the original PDF.</p> : <img
      src={url} alt={alt} onLoad={() => setStatus('ready')} onError={() => setStatus('error')} />}
  </div>
}

function StructuredTable({ id }) {
  const [result, setResult] = useState(null)
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    getTable(id, controller.signal).then((table) => {
      if (!Array.isArray(table?.header_rows) || !Array.isArray(table?.rows)) throw new Error('Invalid table.')
      setResult({ table })
    }).catch(() => {
      if (!controller.signal.aborted) setResult({ error: true })
    })
    return () => controller.abort()
  }, [id, attempt])

  if (!result) return <p className="preview-message" role="status">Loading table…</p>
  if (result.error) return <div className="preview-message">
    <p role="status">The table preview is unavailable.</p>
    <button type="button" className="outline-button" onClick={() => { setResult(null); setAttempt(attempt + 1) }}>Retry table</button>
  </div>

  const { table } = result
  const merged = table.merged_cells ?? []
  const firstBodyRow = table.header_rows.length

  function row(cells, rowIndex, isHeader) {
    return <tr key={rowIndex}>{cells.map((cell, column) => {
      const merge = merged.find((entry) => rowIndex >= entry.row && rowIndex < entry.row + entry.row_span &&
        column >= entry.column && column < entry.column + entry.column_span)
      if (merge && (rowIndex !== merge.row || column !== merge.column)) return null
      const isRowHeader = !isHeader && table.row_header_columns?.includes(column)
      const Cell = isHeader || isRowHeader ? 'th' : 'td'
      const scope = isHeader ? (merge?.column_span > 1 ? 'colgroup' : 'col')
        : isRowHeader ? (merge?.row_span > 1 ? 'rowgroup' : 'row') : undefined
      return <Cell key={column} scope={scope} colSpan={merge?.column_span} rowSpan={merge?.row_span}>
        {typeof cell === 'string' ? cell : ''}
      </Cell>
    })}</tr>
  }

  return <div className="table-scroll evidence-table" tabIndex={0} role="region" aria-label="Structured table preview">
    <table>
      <caption>{table.caption}</caption>
      <thead>{table.header_rows.map((cells, index) => row(cells, index, true))}</thead>
      <tbody>{table.rows.map(({ cells }, index) => row(cells, firstBodyRow + index, false))}</tbody>
    </table>
  </div>
}

function EvidencePreview({ source, page, document, onPageChange }) {
  const assetType = source?.type === 'figure' || source?.type === 'table' ? source.type : null
  const assetId = assetType ? source.label.toLowerCase().replace(' ', '-') : null
  const tableId = assetType === 'table' ? `table-${source.label.slice('Table '.length)}` : null
  const [view, setView] = useState(assetType || 'page')
  const maxPage = document?.pdf_page_count
  return <section className="evidence-preview" aria-label="Evidence preview">
    <div className="section-heading preview-heading">
      <h3>Preview</h3>
      <a href={originalPdfUrl(page)} className="text-link" target="_blank" rel="noopener noreferrer">
        Open in PDF <ArrowUpRight size={13} aria-hidden="true" />
      </a>
    </div>
    {assetType && <div className="preview-options" role="group" aria-label="Preview type">
      <button type="button" aria-pressed={view === assetType} onClick={() => setView(assetType)}>{sourceKinds[assetType].name}</button>
      <button type="button" aria-pressed={view === 'page'} onClick={() => setView('page')}>PDF page</button>
    </div>}
    {!source && <div className="page-navigation">
      <IconButton label="Previous PDF page" icon={ChevronLeft} disabled={page <= 1} onClick={() => onPageChange(page - 1)} />
      <span>PDF page {page} of {maxPage}</span>
      <IconButton label="Next PDF page" icon={ChevronRight} disabled={page >= maxPage} onClick={() => onPageChange(page + 1)} />
    </div>}
    {view === 'figure' ? <PreviewImage key={assetId} url={figureImageUrl(assetId)} alt={`${source.label} from the textbook`} />
      : view === 'table' ? <StructuredTable key={tableId} id={tableId} />
        : <PreviewImage key={page} url={pageImageUrl(page)} alt={`Original PDF page ${page}`} />}
  </section>
}

export default function EvidencePanel({ document, response, selectedSource, browsePage, onSource, onBrowse, onClose }) {
  const sources = response?.sources ?? []
  const preview = useRef(null)
  useEffect(() => {
    if (!selectedSource) return
    const frame = requestAnimationFrame(() => preview.current?.scrollIntoView({ block: 'nearest' }))
    return () => cancelAnimationFrame(frame)
  }, [selectedSource])
  return <>
    <div className="panel-header evidence-header">
      <div><FileStack size={17} aria-hidden="true" /><h2>Evidence</h2></div>
      <IconButton label="Collapse evidence" icon={PanelRightClose} onClick={onClose} />
    </div>
    <div className="evidence-body">
      {sources.length > 0 ? <section aria-labelledby="citation-heading">
        <div className="section-heading citation-heading"><h3 id="citation-heading" className="eyebrow">CITED IN THIS ANSWER</h3><span>{sources.length}</span></div>
        <ol className="source-list">
          {sources.map((source) => {
            const { Icon, name } = sourceKinds[source.type]
            const key = sourceKey(source)
            return <li key={key}><button type="button" className="source-card" aria-pressed={!!selectedSource && sourceKey(selectedSource) === key}
              onClick={() => onSource(source)}>
              <span className={`category-icon kind-${source.type}`}><Icon size={16} aria-hidden="true" /></span>
              <span className="source-card-text"><strong>{source.label || name}</strong><span>{source.section}</span><small>PDF page {source.page}</small></span>
              <ChevronRight size={15} aria-hidden="true" className="source-chevron" />
            </button></li>
          })}
        </ol>
      </section> : <div className="evidence-empty">
        <span className="empty-icon"><FileStack size={24} strokeWidth={1.4} aria-hidden="true" /></span>
        <h3>{response ? 'No textbook sources' : 'No sources yet'}</h3>
        <p>{response ? 'The backend returned no citations for this answer.' : 'Citations from an answer will appear here, with links to the original textbook.'}</p>
      </div>}
      {selectedSource || browsePage ? <div ref={preview}><EvidencePreview key={selectedSource ? sourceKey(selectedSource) : 'browse'}
        source={selectedSource} page={selectedSource?.page ?? browsePage} document={document} onPageChange={onBrowse} /></div>
        : document && <div className="evidence-browse">
          <button type="button" className="outline-button" onClick={() => onBrowse(1)}><FileText size={15} aria-hidden="true" /> Browse the textbook</button>
        </div>}
    </div>
  </>
}
