/** Record only timing and route. No request bodies, credentials or query strings. */
export type Entry = {
  time: number
  route: string
  ms: number
  code: number
  result: string
}
export type Host = {
  ts: number
  online: boolean
  rx: number | null
  tx: number | null
  connections: number | null
  sent: number | null
  resent: number | null
  ratio: number | null
}
const buffer: Entry[] = []

export function record(
  path: string,
  start: number,
  code: number,
  ok: boolean,
  timeout: boolean,
) {
  const route = path.split('?')[0].replace(/\/\d+$/, '/:id')
  const result = ok
    ? 'OK'
    : timeout
      ? 'Timeout'
      : !code
        ? 'Network'
        : code >= 400
          ? 'HTTP'
          : 'Decode'
  buffer.push({
    time: Date.now(),
    route,
    ms: Math.round((performance.now() - start) * 10) / 10,
    code,
    result,
  })
  if (buffer.length > 4000) buffer.splice(0, buffer.length - 4000)
}

export const snapshot = () => buffer.slice()

export function summary(items: Entry[]) {
  const sorted = items
    .filter((x) => x.result === 'OK')
    .map((x) => x.ms)
    .sort((a, b) => a - b)
  return {
    success: items.length ? (100 * sorted.length) / items.length : null,
    failures: items.length - sorted.length,
    p95: sorted[Math.ceil(sorted.length * 0.95) - 1] ?? null,
    avg: sorted.length
      ? sorted.reduce((s, n) => s + n, 0) / sorted.length
      : null,
  }
}

export function analyze(hosts: Host[]) {
  let sent = 0,
    resent = 0,
    run = 0
  const notices: string[] = []
  hosts.forEach((h, i) => {
    if (i && h.ts - hosts[i - 1].ts > 13) {
      run = 0
      notices.push(clock(h.ts * 1000) + ' 采样中断')
    }
    if (h.online && h.sent != null && h.resent != null) {
      sent += h.sent
      resent += h.resent
    }
    run = h.online && (h.sent ?? 0) >= 100 && (h.ratio ?? 0) >= 2 ? run + 1 : 0
    if (run === 3) notices.push(clock(h.ts * 1000) + ' 连续三次重传占比达到 2%')
    if (!h.online) notices.push(clock(h.ts * 1000) + ' 主机采集失败')
  })
  return { ratio: sent ? (100 * resent) / sent : null, notices }
}

export const clock = (t: number) => new Date(t).toTimeString().slice(0, 8)

export function download(name: string, rows: (Entry | Host)[]) {
  if (!rows.length) return
  const fields = Object.keys(rows[0])
  const lines = rows.map((r) =>
    fields.map((k) => r[k as keyof typeof r] ?? '').join(','),
  )
  const a = document.createElement('a')
  a.href = URL.createObjectURL(
    new Blob([[fields.join(','), ...lines].join('\r\n')], { type: 'text/csv' }),
  )
  a.download = name + '.csv'
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 2000)
}
