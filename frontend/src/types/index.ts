export interface User {
  id: string
  email: string
  full_name?: string
  is_active: boolean
  is_superuser: boolean
  created_at: string
}

export interface Token {
  access_token: string
  refresh_token: string
  token_type: string
}

export interface Document {
  id: string
  filename: string
  original_filename: string
  file_type: 'pdf' | 'docx' | 'txt' | 'image' | 'unknown'
  file_size_bytes: number
  status: 'pending' | 'processing' | 'completed' | 'failed'
  error_message?: string
  chunk_count: number
  page_count: number
  ocr_applied: boolean
  created_at: string
  updated_at: string
}

export interface DocumentListResponse {
  items: Document[]
  total: number
  page: number
  page_size: number
}

export interface SourceChunk {
  document_id: string
  filename: string
  content: string
  page?: number
  score: number
  retrieval_method: string
}

export interface QueryResponse {
  query_id: string
  query: string
  answer: string
  query_type: 'extraction' | 'reasoning'
  sources: SourceChunk[]
  cache_hit: boolean
  latency_ms: Record<string, number>
  token_usage?: { prompt_tokens: number; completion_tokens: number }
  trace_id?: string
  created_at: string
}

export interface QueryLogRead {
  id: string
  query: string
  query_type?: string
  response?: string
  cache_hit: boolean
  total_latency_ms?: number
  faithfulness_score?: number
  retrieval_precision?: number
  hallucination_detected?: boolean
  created_at: string
}

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  sources?: SourceChunk[]
  queryType?: string
  cacheHit?: boolean
  latency?: Record<string, number>
  timestamp: Date
}
