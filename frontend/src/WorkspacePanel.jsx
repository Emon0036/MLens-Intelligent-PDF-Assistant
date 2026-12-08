import { ArrowUpRight, MessageSquare, PanelLeftClose, Plus } from 'lucide-react'
import { originalPdfUrl } from './api.js'
import { BookIcon, BrandMark, IconButton } from './ui.jsx'

function backendStatus(health) {
  if (!health) return { text: 'Connecting to backend…', tone: 'idle' }
  if (health.error) return { text: 'Backend offline', tone: 'error' }
  if (health.provider === 'authentication_failed') return { text: 'Answer provider unavailable', tone: 'error' }
  if (!health.ready) return { text: 'Answer service not ready', tone: 'idle' }
  return { text: 'Backend connected', tone: 'ready' }
}

export default function WorkspacePanel({ document, health, chat, onClose, onNew, onSelect }) {
  const status = backendStatus(health)
  return (
    <>
      <div className="panel-header workspace-header">
        <div className="brand"><BrandMark /><span>MLens</span></div>
        <IconButton label="Collapse workspace" icon={PanelLeftClose} onClick={onClose} />
      </div>
      <div className="workspace-body">
        <button type="button" className="new-chat" onClick={onNew}><Plus size={17} aria-hidden="true" /> New conversation</button>
        <section className="workspace-section" aria-labelledby="reference-heading">
          <h2 id="reference-heading" className="eyebrow">REFERENCE</h2>
          <div className="reference-card">
            <div className="reference-title">
              <BookIcon />
              <div>
                <strong>{document?.title || 'Reference textbook'}</strong>
                <p>{document ? 'Source PDF' : health?.error ? 'Backend unavailable' : 'Document metadata unavailable'}</p>
              </div>
              {document && <a className="icon-button reference-link" href={originalPdfUrl()} target="_blank"
                rel="noopener noreferrer" aria-label="Open textbook PDF" title="Open textbook PDF"><ArrowUpRight aria-hidden="true" /></a>}
            </div>
            {document && <dl className="document-stats">
              <div><dt>Pages</dt><dd>{document.pdf_page_count}</dd></div>
              <div><dt>Tables</dt><dd>{document.tables_ready ? document.tables.length : '—'}</dd></div>
              <div><dt>Figures</dt><dd>{document.figures_ready ? document.figures.length : '—'}</dd></div>
            </dl>}
          </div>
        </section>
        <nav className="workspace-section history" aria-labelledby="history-heading">
          <div className="section-heading">
            <h2 id="history-heading" className="eyebrow">HISTORY</h2>
            <span>{chat.canSave ? 'Local only' : 'Not saved'}</span>
          </div>
          {chat.conversations.length ? <ul>
            {chat.conversations.map(({ id, turns }) => <li key={id}>
              <button type="button" aria-current={chat.activeId === id ? 'true' : undefined}
                title={turns[0].question} onClick={() => onSelect(id)}>
                <MessageSquare size={15} aria-hidden="true" /><span>{turns[0].question}</span>
              </button>
            </li>)}
          </ul> : <p className="history-empty">Your conversations will appear here.</p>}
        </nav>
      </div>
      <div className="workspace-footer" role="status"><span className={`status-dot status-${status.tone}`} />{status.text}</div>
    </>
  )
}
