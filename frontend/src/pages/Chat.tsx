import { useEffect, useRef, useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { queryApi } from '@/services/api'
import type { ChatMessage, QueryResponse } from '@/types'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { Loader2, Send, Zap, Database, Clock, ChevronDown, ChevronUp } from 'lucide-react'
import { clsx } from 'clsx'
import { v4 as uuidv4 } from 'uuid'

function SourcesPanel({ message }: { message: ChatMessage }) {
  const [open, setOpen] = useState(false)
  if (!message.sources?.length) return null
  return (
    <div className="mt-2">
      <button
        onClick={() => setOpen(!open)}
        className="flex items-center gap-1.5 text-xs text-blue-600 hover:text-blue-800 transition-colors"
      >
        <Database size={12} />
        {message.sources.length} source{message.sources.length > 1 ? 's' : ''}
        {open ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
      </button>
      {open && (
        <div className="mt-2 space-y-2">
          {message.sources.map((s, i) => (
            <div key={i} className="bg-blue-50 border border-blue-100 rounded-lg p-2.5 text-xs">
              <div className="flex items-center justify-between mb-1">
                <span className="font-medium text-blue-800">{s.filename}</span>
                <span className="source-badge">
                  {s.retrieval_method} · score {s.score.toFixed(3)}
                  {s.page && ` · p.${s.page}`}
                </span>
              </div>
              <p className="text-gray-600 line-clamp-3">{s.content}</p>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

function MetaBadges({ message }: { message: ChatMessage }) {
  const latency = message.latency?.total
  return (
    <div className="flex items-center gap-2 mt-1">
      {message.cacheHit && (
        <span className="inline-flex items-center gap-1 text-xs text-green-600 bg-green-50 rounded-full px-2 py-0.5 border border-green-200">
          <Zap size={10} /> cached
        </span>
      )}
      {message.queryType && (
        <span className="text-xs text-gray-400">{message.queryType}</span>
      )}
      {latency && (
        <span className="inline-flex items-center gap-1 text-xs text-gray-400">
          <Clock size={10} /> {(latency / 1000).toFixed(1)}s
        </span>
      )}
    </div>
  )
}

export default function Chat() {
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [input, setInput] = useState('')
  const bottomRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)

  const mutation = useMutation({
    mutationFn: (query: string) => queryApi.query(query),
    onSuccess: (res) => {
      const data: QueryResponse = res.data
      setMessages((prev) => [
        ...prev,
        {
          id: uuidv4(),
          role: 'assistant',
          content: data.answer,
          sources: data.sources,
          queryType: data.query_type,
          cacheHit: data.cache_hit,
          latency: data.latency_ms,
          timestamp: new Date(),
        },
      ])
    },
    onError: (err: any) => {
      setMessages((prev) => [
        ...prev,
        {
          id: uuidv4(),
          role: 'assistant',
          content: `Error: ${err.response?.data?.detail || 'Query failed. Please try again.'}`,
          timestamp: new Date(),
        },
      ])
    },
  })

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, mutation.isPending])

  const handleSend = () => {
    const q = input.trim()
    if (!q || mutation.isPending) return
    setMessages((prev) => [
      ...prev,
      { id: uuidv4(), role: 'user', content: q, timestamp: new Date() },
    ])
    setInput('')
    mutation.mutate(q)
  }

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSend()
    }
  }

  return (
    <div className="flex flex-col h-full">
      <div className="border-b border-gray-200 px-6 py-4 bg-white">
        <h1 className="text-lg font-semibold text-gray-900">Knowledge Base Chat</h1>
        <p className="text-xs text-gray-400 mt-0.5">
          Ask questions about your uploaded documents · Hybrid BM25 + Vector retrieval
        </p>
      </div>

      {/* Messages */}
      <div className="flex-1 overflow-y-auto px-6 py-4 space-y-4">
        {messages.length === 0 && (
          <div className="text-center py-16 text-gray-400">
            <Database size={40} className="mx-auto mb-3 opacity-30" />
            <p className="text-sm font-medium">Ask anything about your documents</p>
            <p className="text-xs mt-1">Shift+Enter for newline · Enter to send</p>
          </div>
        )}

        {messages.map((msg) => (
          <div
            key={msg.id}
            className={clsx('flex', msg.role === 'user' ? 'justify-end' : 'justify-start')}
          >
            <div>
              <div
                className={
                  msg.role === 'user' ? 'chat-bubble-user' : 'chat-bubble-assistant'
                }
              >
                {msg.role === 'assistant' ? (
                  <ReactMarkdown
                    remarkPlugins={[remarkGfm]}
                    className="prose prose-sm max-w-none prose-blue"
                  >
                    {msg.content}
                  </ReactMarkdown>
                ) : (
                  <p className="text-sm whitespace-pre-wrap">{msg.content}</p>
                )}
              </div>
              {msg.role === 'assistant' && (
                <>
                  <MetaBadges message={msg} />
                  <SourcesPanel message={msg} />
                </>
              )}
            </div>
          </div>
        ))}

        {mutation.isPending && (
          <div className="flex justify-start">
            <div className="chat-bubble-assistant flex items-center gap-2">
              <Loader2 size={14} className="animate-spin text-gray-400" />
              <span className="text-sm text-gray-400">Thinking…</span>
            </div>
          </div>
        )}

        <div ref={bottomRef} />
      </div>

      {/* Input */}
      <div className="border-t border-gray-200 px-6 py-4 bg-white">
        <div className="flex items-end gap-3 max-w-4xl mx-auto">
          <textarea
            ref={inputRef}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            rows={1}
            placeholder="Ask a question about your documents…"
            className="flex-1 border border-gray-300 rounded-xl px-4 py-3 text-sm resize-none focus:ring-2 focus:ring-blue-500 focus:border-transparent outline-none max-h-40"
            style={{ minHeight: '46px' }}
          />
          <button
            onClick={handleSend}
            disabled={!input.trim() || mutation.isPending}
            className="bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white p-3 rounded-xl transition-colors shrink-0"
          >
            {mutation.isPending ? (
              <Loader2 size={18} className="animate-spin" />
            ) : (
              <Send size={18} />
            )}
          </button>
        </div>
      </div>
    </div>
  )
}
