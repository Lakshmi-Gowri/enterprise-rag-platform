import { useQuery } from '@tanstack/react-query'
import { documentsApi, healthApi, queryApi } from '@/services/api'
import type { DocumentListResponse, QueryLogRead } from '@/types'
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip,
  ResponsiveContainer, LineChart, Line,
} from 'recharts'
import {
  FileText, MessageSquare, CheckCircle2, Zap,
  Activity, Clock, Database,
} from 'lucide-react'
import { Link } from 'react-router-dom'

function StatCard({
  icon: Icon, label, value, sub, color,
}: {
  icon: React.ElementType; label: string; value: string | number; sub?: string; color: string
}) {
  return (
    <div className="bg-white rounded-xl border border-gray-200 p-5">
      <div className="flex items-center justify-between mb-3">
        <span className="text-sm font-medium text-gray-500">{label}</span>
        <div className={`p-2 rounded-lg ${color}`}>
          <Icon size={16} className="text-white" />
        </div>
      </div>
      <p className="text-2xl font-bold text-gray-900">{value}</p>
      {sub && <p className="text-xs text-gray-400 mt-1">{sub}</p>}
    </div>
  )
}

export default function Dashboard() {
  const { data: docs } = useQuery<DocumentListResponse>({
    queryKey: ['documents', 1],
    queryFn: async () => (await documentsApi.list(1, 100)).data,
  })
  const { data: history } = useQuery<QueryLogRead[]>({
    queryKey: ['query-history'],
    queryFn: async () => (await queryApi.history(100)).data,
  })
  const { data: health } = useQuery({
    queryKey: ['health'],
    queryFn: async () => (await healthApi.readiness()).data,
    refetchInterval: 30_000,
  })

  const completed = docs?.items.filter((d) => d.status === 'completed').length ?? 0
  const totalChunks = docs?.items.reduce((s, d) => s + d.chunk_count, 0) ?? 0
  const cacheHitRate = history?.length
    ? Math.round((history.filter((q) => q.cache_hit).length / history.length) * 100)
    : 0
  const avgLatency = history?.length
    ? Math.round(
        history.filter((q) => q.total_latency_ms).reduce((s, q) => s + (q.total_latency_ms || 0), 0) /
          history.filter((q) => q.total_latency_ms).length
      )
    : 0

  // Build chart data (last 10 queries)
  const recent = [...(history || [])].slice(0, 10).reverse()
  const latencyData = recent.map((q, i) => ({
    n: i + 1,
    latency: Math.round(q.total_latency_ms || 0),
    faithfulness: q.faithfulness_score ? Math.round(q.faithfulness_score * 100) : null,
  }))

  return (
    <div className="p-8 max-w-6xl mx-auto">
      <div className="mb-6">
        <h1 className="text-2xl font-bold text-gray-900">Dashboard</h1>
        <p className="text-gray-500 text-sm mt-0.5">
          System overview · All inference runs locally via Ollama
        </p>
      </div>

      {/* Stats */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
        <StatCard icon={FileText} label="Documents" value={docs?.total ?? 0} sub={`${completed} ready`} color="bg-blue-500" />
        <StatCard icon={Database} label="Chunks Indexed" value={totalChunks.toLocaleString()} sub="Qdrant vectors" color="bg-purple-500" />
        <StatCard icon={MessageSquare} label="Total Queries" value={history?.length ?? 0} sub="Last 100 shown" color="bg-green-500" />
        <StatCard icon={Zap} label="Cache Hit Rate" value={`${cacheHitRate}%`} sub={`Avg ${avgLatency}ms latency`} color="bg-orange-500" />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 mb-6">
        {/* Latency chart */}
        <div className="lg:col-span-2 bg-white rounded-xl border border-gray-200 p-5">
          <h2 className="text-sm font-semibold text-gray-700 mb-4 flex items-center gap-2">
            <Clock size={14} /> Query Latency (last 10 queries, ms)
          </h2>
          {latencyData.length > 0 ? (
            <ResponsiveContainer width="100%" height={180}>
              <BarChart data={latencyData} barSize={24}>
                <CartesianGrid strokeDasharray="3 3" stroke="#f0f0f0" />
                <XAxis dataKey="n" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip contentStyle={{ fontSize: 12 }} />
                <Bar dataKey="latency" fill="#3b82f6" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <p className="text-gray-400 text-sm py-10 text-center">No queries yet</p>
          )}
        </div>

        {/* Health status */}
        <div className="bg-white rounded-xl border border-gray-200 p-5">
          <h2 className="text-sm font-semibold text-gray-700 mb-4 flex items-center gap-2">
            <Activity size={14} /> Service Health
          </h2>
          {health?.checks ? (
            <ul className="space-y-2.5">
              {Object.entries(health.checks).map(([service, status]) => (
                <li key={service} className="flex items-center justify-between">
                  <span className="text-sm text-gray-600 capitalize">{service}</span>
                  <span className={`text-xs font-medium px-2 py-0.5 rounded-full ${
                    status === 'ok' ? 'bg-green-50 text-green-600' :
                    status === 'unavailable' ? 'bg-yellow-50 text-yellow-600' :
                    'bg-red-50 text-red-600'
                  }`}>
                    {status as string}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-gray-400 text-sm">Loading…</p>
          )}
        </div>
      </div>

      {/* Quick actions */}
      <div className="grid grid-cols-2 gap-4">
        <Link
          to="/documents"
          className="flex items-center gap-3 bg-white border border-gray-200 rounded-xl p-4 hover:border-blue-300 hover:shadow-sm transition-all group"
        >
          <div className="p-2.5 bg-blue-50 rounded-lg group-hover:bg-blue-100 transition-colors">
            <FileText size={18} className="text-blue-600" />
          </div>
          <div>
            <p className="font-medium text-sm text-gray-900">Upload Documents</p>
            <p className="text-xs text-gray-400">PDF, DOCX, TXT with OCR support</p>
          </div>
        </Link>
        <Link
          to="/chat"
          className="flex items-center gap-3 bg-white border border-gray-200 rounded-xl p-4 hover:border-green-300 hover:shadow-sm transition-all group"
        >
          <div className="p-2.5 bg-green-50 rounded-lg group-hover:bg-green-100 transition-colors">
            <MessageSquare size={18} className="text-green-600" />
          </div>
          <div>
            <p className="font-medium text-sm text-gray-900">Start Chatting</p>
            <p className="text-xs text-gray-400">Hybrid retrieval + local LLM</p>
          </div>
        </Link>
      </div>
    </div>
  )
}
