const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL?.trim() || 'http://127.0.0.1:8000').replace(/\/+$/, '')

const errors = {
  422: 'The backend could not process this question. Check the wording and any calculation inputs.',
  429: 'The answer service is receiving too many requests. Wait a moment and try again.',
  502: 'The answer service could not return a verified response. Try again.',
  503: 'The answer service is temporarily unavailable. Try again when it is ready.',
  504: 'The answer service took too long. Try again.',
}

async function getJson(path, { signal, timeout = 10000, ...options } = {}) {
  const deadline = AbortSignal.timeout(timeout)
  try {
    const response = await fetch(`${apiBaseUrl}${path}`, {
      ...options,
      signal: signal ? AbortSignal.any([signal, deadline]) : deadline,
    })
    if (!response.ok) {
      throw new Error(errors[response.status] || 'The backend could not complete this request. Try again.')
    }
    try {
      return await response.json()
    } catch (error) {
      if (deadline.aborted || signal?.aborted) throw error
      throw new Error('The backend returned an invalid response. Try again.')
    }
  } catch (error) {
    if (signal?.aborted) throw error
    if (deadline.aborted) throw new Error('The request timed out. Try again.')
    if (error instanceof TypeError) throw new Error('Cannot reach the MLens backend. Check that it is running and try again.')
    throw error
  }
}

export function getHealth(signal) {
  return getJson('/health', { signal })
}

export async function getDocument(signal) {
  const data = await getJson('/document', { signal })
  if (!data?.title || !Number.isInteger(data.pdf_page_count) ||
    !Array.isArray(data.figures) || !Array.isArray(data.tables)) {
    throw new Error('The backend returned invalid textbook metadata.')
  }
  return data
}

export function isAnswer(data) {
  return Boolean(typeof data?.answer === 'string' && data.answer.trim() && Array.isArray(data.sources) &&
    data.sources.every((source) => typeof source?.section === 'string' && source.section.trim() &&
      Number.isInteger(source.page) && source.page >= 1 && source.page <= 48 &&
      (source.type === 'figure' ? /^Figure [0-9]+\.[0-9]+\.[0-9]+$/.test(source.label)
        : source.type === 'table' ? /^Table (?:[A-Z]|[0-9]+)\.[0-9]+\.[0-9]+$/.test(source.label)
          : ['text', 'formula'].includes(source.type) && source.label === '')))
}

export async function askQuestion(question, signal) {
  const data = await getJson('/ask', {
    signal,
    // Allows generation and support-check requests, model fallback, bounded
    // rate-limit waits, and one regeneration on the backend.
    timeout: 180000,
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question }),
  })
  if (!isAnswer(data)) throw new Error('The backend returned an invalid answer. Try again.')
  return data
}

export function originalPdfUrl(page) {
  return `${apiBaseUrl}/document/pdf${page ? `#page=${page}` : ''}`
}

export function pageImageUrl(page) {
  return `${apiBaseUrl}/document/pages/${page}`
}

export function figureImageUrl(id) {
  return `${apiBaseUrl}/document/figures/${encodeURIComponent(id)}`
}

export function getTable(id, signal) {
  return getJson(`/document/tables/${encodeURIComponent(id)}`, { signal })
}
