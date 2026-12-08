import { MotionConfig } from 'framer-motion'
import { FileStack, MessageSquare, PanelLeftOpen } from 'lucide-react'
import { useEffect, useState } from 'react'
import { getDocument, getHealth } from './api.js'
import ChatPanel from './ChatPanel.jsx'
import EvidencePanel from './EvidencePanel.jsx'
import useConversations from './useConversations.js'
import { IconButton, SidePanel, usePanels } from './ui.jsx'
import WorkspacePanel from './WorkspacePanel.jsx'

export default function App() {
  const chat = useConversations()
  const panels = usePanels()
  const [chatVersion, setChatVersion] = useState(0)
  const [document, setDocument] = useState(null)
  const [health, setHealth] = useState(null)
  const [evidence, setEvidence] = useState(null)
  const [browsePage, setBrowsePage] = useState(null)

  useEffect(() => {
    const controller = new AbortController()
    let loading = false
    async function checkBackend() {
      if (loading) return
      loading = true
      const [service, textbook] = await Promise.allSettled([
        getHealth(controller.signal), getDocument(controller.signal),
      ])
      if (controller.signal.aborted) return
      setHealth(service.status === 'fulfilled' && service.value?.status === 'ok' ? service.value : { error: true })
      if (textbook.status === 'fulfilled') setDocument(textbook.value)
      loading = false
    }
    checkBackend()
    const poll = setInterval(checkBackend, 30000)
    return () => { clearInterval(poll); controller.abort() }
  }, [])

  const answered = chat.active?.turns.filter((turn) => turn.response) ?? []
  const selectedTurn = answered.find((turn) => turn.id === evidence?.turnId) ?? answered.at(-1)
  const selectedSource = selectedTurn?.id === evidence?.turnId ? evidence?.source : null

  function openConversation(id) {
    chat.setActiveId(id)
    setEvidence(null)
    setBrowsePage(null)
    setChatVersion((version) => version + 1)
    if (panels.left.compact) panels.left.setOpen(false)
  }

  function showEvidence(turnId, source) {
    setEvidence({ turnId, source })
    setBrowsePage(null)
    panels.right.setOpen(true)
  }

  function closePanel(panel) {
    panel.setOpen(false)
    if (!panel.compact) requestAnimationFrame(() => window.document.getElementById(`open-${panel.side}`)?.focus())
  }

  const title = chat.active?.turns[0].question ?? 'New conversation'
  return <MotionConfig reducedMotion="user">
    <a className="skip-link" href="#question">Skip to question input</a>
    <div className="workspace">
      <SidePanel panel={panels.left} label="Workspace">
        <WorkspacePanel document={document} health={health} chat={chat} onClose={() => closePanel(panels.left)}
          onNew={() => openConversation(null)} onSelect={openConversation} />
      </SidePanel>
      <main className="chat-panel" aria-label="Textbook chat">
        <header className="panel-header chat-header">
          <div className="chat-title">
            {(panels.left.compact || !panels.left.open) && <IconButton id="open-left" label="Open workspace" icon={PanelLeftOpen} onClick={() => panels.left.setOpen(true)} />}
            <MessageSquare size={16} aria-hidden="true" className="chat-title-icon" /><span title={title}>{title}</span>
          </div>
          <div className="chat-header-actions">
            <span className="mode-label"><span /> Textbook only</span>
            {(panels.right.compact || !panels.right.open) && <IconButton id="open-right" label="Open evidence" icon={FileStack} onClick={() => panels.right.setOpen(true)} />}
          </div>
        </header>
        <ChatPanel key={chatVersion} chat={chat} onEvidence={showEvidence} />
      </main>
      <SidePanel panel={panels.right} label="Supporting evidence">
        <EvidencePanel document={document} response={selectedTurn?.response} selectedSource={selectedSource} browsePage={browsePage}
          onSource={(source) => showEvidence(selectedTurn.id, source)} onBrowse={setBrowsePage} onClose={() => closePanel(panels.right)} />
      </SidePanel>
    </div>
  </MotionConfig>
}
