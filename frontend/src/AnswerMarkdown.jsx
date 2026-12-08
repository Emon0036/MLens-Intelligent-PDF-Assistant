import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import remarkMath from 'remark-math'
import rehypeKatex from 'rehype-katex'
import 'katex/dist/katex.min.css'

// Preserve code and explicit display math. Escape currency such as "$200 and $300"
// so Markdown does not treat the prose between dollar amounts as an equation.
function normalizeMath(text) {
  const delimited = /^( {0,3})(`{3,}|~{3,})[^\n]*\n[\s\S]*?(?:^ {0,3}\2[ \t]*$|(?![\s\S]))|(`+)[^\n]*?\3|\$\$[\s\S]+?\$\$|\\\[([\s\S]+?)\\\]|\\\(([^\n]+?)\\\)/.source
  const currency = /(?<amount>(?<![\\$])\$\d+(?:,\d{3})*(?:\.\d{1,2})?(?=\s|[.,!?;:)\]]|$)(?!\s*[$+*/=<>^_{}\\-]))/.source
  return text.replace(new RegExp(`${delimited}|${currency}`, 'gm'),
    (match, _indent, _fence, _code, display, inline, amount) => {
      if (display) return `\n\n$$\n${display.trim()}\n$$\n\n`
      if (inline) return `$$${inline}$$`
      return amount ? `\\${amount}` : match
    })
}

const elements = {
  // No remote resources (including tracking pixels) in answer text.
  img: ({ alt }) => alt || null,
  a: ({ href, children }) => /^https?:\/\//i.test(href || '')
    ? <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>
    : <>{children}</>,
  table: ({ children }) => <div className="table-scroll" role="region" aria-label="Table in answer" tabIndex={0}>
    <table>{children}</table>
  </div>,
}

const remarkPlugins = [remarkGfm, remarkMath]
const rehypePlugins = [[rehypeKatex, { trust: false, maxExpand: 500, maxSize: 10 }]]

export default function AnswerMarkdown({ content }) {
  return <div className="answer-markdown">
    <Markdown skipHtml remarkPlugins={remarkPlugins} rehypePlugins={rehypePlugins} components={elements}>
      {normalizeMath(content)}
    </Markdown>
  </div>
}
