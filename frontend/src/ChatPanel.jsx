import { motion, useReducedMotion } from 'framer-motion'
import { ArrowDownLeft, ArrowRight, ArrowUp, Calculator, Check, CircleAlert, Copy, RotateCcw, ScanLine } from 'lucide-react'
import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { BrandMark, sourceKinds } from './ui.jsx'
import { sourceKey } from './EvidencePanel.jsx'

const AnswerMarkdown = lazy(() => import('./AnswerMarkdown.jsx'))

const suggestions = [
  { type: 'text', title: 'Explore a definition', question: 'What is data leakage, and why is it a problem?' },
  { type: 'table', title: 'Read a table', question: 'How are true and false positives shown in Table 5.3.1?' },
  { type: 'figure', title: 'Interpret a figure', question: 'How does Figure 7.1.1 decide whether to approve a loan?' },
  { type: 'formula', title: 'Run a calculation', question: 'Using the fitted house-price model, predict the price for 120 m² and an age of 8 years.' },
]

function Welcome({ onSuggestion }) {
  const reduced = useReducedMotion()
  return <motion.section className="welcome" aria-labelledby="welcome-title"
    initial={reduced ? false : { opacity: 0, y: 7 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.26 }}>
    <div className="welcome-mark" aria-hidden="true"><span className="orbit orbit-outer" /><span className="orbit orbit-inner" />
      <span className="orbit-node" /><span className="welcome-icon"><ScanLine strokeWidth={1.55} /></span>
    </div>
    <h1 id="welcome-title">Ask the textbook<span>.</span></h1>
    <p className="welcome-intro">Explore <em>Machine Learning Essentials</em> with answers grounded in the original PDF.</p>
    <div className="suggestions" aria-label="Suggested questions">
      {suggestions.map(({ type, title, question }) => {
        const Icon = type === 'formula' ? Calculator : sourceKinds[type].Icon
        return <button type="button" className="suggestion" key={type} onClick={() => onSuggestion(question)}>
          <span className="suggestion-top"><span className={`category-icon kind-${type}`}><Icon size={16} aria-hidden="true" /></span>
            <strong>{title}</strong><ArrowDownLeft size={15} aria-hidden="true" className="suggestion-arrow" /></span>
          <span className="suggestion-question">{question}</span>
        </button>
      })}
    </div>
  </motion.section>
}

function CopyAnswer({ answer }) {
  const [status, setStatus] = useState('')
  const timeout = useRef(null)
  useEffect(() => () => clearTimeout(timeout.current), [])
  async function copy() {
    clearTimeout(timeout.current)
    try {
      await navigator.clipboard.writeText(answer)
      setStatus('Copied')
    } catch {
      setStatus('Could not copy')
    }
    timeout.current = setTimeout(() => setStatus(''), 2400)
  }
  const Icon = status === 'Copied' ? Check : Copy
  return <button type="button" className="answer-action" onClick={copy} aria-label="Copy answer">
    <Icon size={15} aria-hidden="true" /><span aria-live="polite">{status || 'Copy'}</span>
  </button>
}

function Turn({ turn, onRetry, onEvidence, pending }) {
  const { question, response, error } = turn
  const reduced = useReducedMotion()
  return <motion.article className="turn" initial={reduced ? false : { opacity: 0, y: 5 }}
    animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.2 }}>
    <div className="question-message"><span className="sr-only">You: </span>{question}</div>
    <div className="assistant-message">
      <div className="message-heading"><BrandMark small /><span>MLens</span></div>
      <div className="message-content">
        {turn.pending && <p className="answer-loading" role="status"><span aria-hidden="true" className="loading-dot" /> Finding evidence in the textbook…</p>}
        {error && <div className="ask-error"><div role="alert"><CircleAlert size={17} aria-hidden="true" /><span>{error}</span></div>
          <button type="button" className="outline-button" disabled={pending} onClick={() => onRetry(question, turn.id)}>
            <RotateCcw size={14} aria-hidden="true" /> Retry</button></div>}
        {response && <>
          <Suspense fallback={<p role="status">Rendering answer…</p>}>
            <AnswerMarkdown content={response.answer} />
          </Suspense>
          <div className="answer-actions">
            {response.sources.length ? <div className="citation-chips" aria-label="Answer citations">
              {response.sources.map((source) => {
                const { Icon } = sourceKinds[source.type]
                return <button type="button" className="citation-chip" key={sourceKey(source)}
                  aria-label={`View ${source.label || source.section}, PDF page ${source.page}`} onClick={() => onEvidence(turn.id, source)}>
                  <Icon size={13} aria-hidden="true" />{source.label || `PDF page ${source.page}`}
                </button>
              })}
            </div> : <button type="button" className="no-citations" onClick={() => onEvidence(turn.id, null)}>No textbook sources</button>}
            <CopyAnswer answer={response.answer} />
          </div>
        </>}
      </div>
    </div>
  </motion.article>
}

export default function ChatPanel({ chat, onEvidence }) {
  const [draft, setDraft] = useState('')
  const input = useRef(null)
  const log = useRef(null)
  const previousThread = useRef(null)
  const reduced = useReducedMotion()
  const turns = chat.active?.turns
  const pending = Boolean(turns?.some((turn) => turn.pending))

  useEffect(() => {
    const container = log.current
    const changed = previousThread.current !== chat.activeId
    previousThread.current = chat.activeId
    const last = container.querySelector('.turn:last-child .assistant-message')
    let frame
    function scrollToLatest() {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => {
        const top = last && last.offsetHeight > container.clientHeight - 70
          ? container.scrollTop + last.getBoundingClientRect().top - container.getBoundingClientRect().top - 18
          : container.scrollHeight
        container.scrollTo({ top, behavior: reduced || changed ? 'instant' : 'smooth' })
      })
    }
    scrollToLatest()
    // Markdown and math load on the first answer, after the question has rendered.
    const observer = new ResizeObserver(scrollToLatest)
    if (last) observer.observe(last)
    return () => { observer.disconnect(); cancelAnimationFrame(frame) }
  }, [turns, reduced, chat.activeId])

  function suggest(value) {
    setDraft(value)
    input.current.focus()
  }

  function submit(event) {
    event.preventDefault()
    if (chat.submit(draft)) setDraft('')
  }

  function handleKey(event) {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      if (!pending && !event.repeat) event.currentTarget.form.requestSubmit()
    }
  }

  return <>
    <div ref={log} className={`chat-scroll${turns?.length ? ' has-messages' : ''}`}>
      {turns?.length ? <div className="messages" role="log" aria-label="Conversation" aria-relevant="additions text">
        {turns.map((turn) => <Turn key={turn.id} turn={turn} onRetry={chat.submit} onEvidence={onEvidence} pending={pending} />)}
      </div> : <Welcome onSuggestion={suggest} />}
    </div>
    <div className="composer-area">
      <form className="composer" onSubmit={submit} aria-label="Ask the textbook">
        <label htmlFor="question" className="sr-only">Question</label>
        <textarea ref={input} rows={2} id="question" maxLength={4000} placeholder="Ask a question about the textbook…"
          value={draft} onChange={(event) => setDraft(event.target.value)} onKeyDown={handleKey} aria-describedby="composer-hint" />
        <div className="composer-controls"><span className="keyboard-hint" aria-hidden="true">Enter to send <span>·</span> Shift+Enter for a new line</span>
          <button className="send-button" type="submit" disabled={pending || !draft.trim()} aria-label="Send question" title="Send question">
            <ArrowUp size={19} strokeWidth={2.3} aria-hidden="true" />
          </button>
        </div>
      </form>
      <p className="composer-note" id="composer-hint">Each question is answered independently.<ArrowRight size={12} aria-hidden="true" /><span>Check citations in Evidence.</span></p>
    </div>
  </>
}
