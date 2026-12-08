import { useEffect, useRef, useState } from 'react'
import { askQuestion, isAnswer } from './api.js'

const storageKey = 'mlens.conversations.v1'

function readHistory() {
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey))
    if (!Array.isArray(saved?.conversations)) return { conversations: [], activeId: null }
    const conversations = saved.conversations.flatMap((thread) => {
      if (typeof thread?.id !== 'string' || !Array.isArray(thread.turns)) return []
      const turns = thread.turns.filter((turn) => typeof turn?.id === 'string' &&
        typeof turn.question === 'string' && turn.question.trim() && isAnswer(turn.response))
      return turns.length ? [{ id: thread.id, turns }] : []
    })
    return { conversations, activeId: conversations.some(({ id }) => id === saved.activeId) ? saved.activeId : null }
  } catch {
    return { conversations: [], activeId: null }
  }
}

export default function useConversations() {
  const [initial] = useState(readHistory)
  const [conversations, setConversations] = useState(initial.conversations)
  const [activeId, setActiveId] = useState(initial.activeId)
  const [canSave, setCanSave] = useState(true)
  const requests = useRef(new Map())
  const active = conversations.find(({ id }) => id === activeId)

  useEffect(() => {
    // Persist completed turns only; interrupted requests never appear as completed answers.
    const completed = conversations.flatMap(({ id, turns }) => {
      const answered = turns.filter((turn) => turn.response)
      return answered.length ? [{ id, turns: answered }] : []
    })
    try {
      localStorage.setItem(storageKey, JSON.stringify({ conversations: completed, activeId }))
      setCanSave(true)
    } catch {
      setCanSave(false)
    }
  }, [conversations, activeId])

  useEffect(() => {
    const inFlight = requests.current
    return () => inFlight.forEach((controller) => controller.abort())
  }, [])

  function updateTurn(threadId, turnId, changes) {
    setConversations((threads) => threads.map((thread) => thread.id === threadId
      ? { ...thread, turns: thread.turns.map((turn) => turn.id === turnId ? { ...turn, ...changes } : turn) }
      : thread))
  }

  function submit(value, retryId) {
    const question = value.trim()
    if (!question || question.length > 4000 || requests.current.has(activeId)) return false
    const threadId = activeId ?? crypto.randomUUID()
    const turnId = retryId ?? crypto.randomUUID()
    const controller = new AbortController()
    requests.current.set(threadId, controller)
    if (retryId) {
      updateTurn(threadId, turnId, { pending: true, error: null })
    } else {
      const turn = { id: turnId, question, pending: true }
      setConversations((threads) => [
        { id: threadId, turns: [...(threads.find(({ id }) => id === threadId)?.turns ?? []), turn] },
        ...threads.filter(({ id }) => id !== threadId),
      ])
      setActiveId(threadId)
    }

    askQuestion(question, controller.signal)
      .then((response) => updateTurn(threadId, turnId, { response, pending: false }))
      .catch((error) => {
        if (!controller.signal.aborted) updateTurn(threadId, turnId, { error: error.message, pending: false })
      })
      .finally(() => requests.current.delete(threadId))
    return true
  }

  return { active, activeId, conversations, canSave, setActiveId, submit }
}
