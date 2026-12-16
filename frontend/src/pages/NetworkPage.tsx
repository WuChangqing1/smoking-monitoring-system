import { useEffect, useRef, useState } from 'react'
import {
  analyze,
  clock,
  download,
  snapshot,
  summary,
  type Host,
} from '../api/measure'
import Chart, {
  baseGrid,
  baseTooltip,
  baseXAxis,
  baseYAxis,
  areaGradient,
} from '../components/Chart'
import {
  IconChart,
  IconClock,
  IconDevice,
  IconRadar,
} from '../components/icons'
import './NetworkPage.css'

const fmt = (n?: number | null, d = 1) =>
  n == null
    ? '—'
    : Number(n.toFixed(d)).toLocaleString('en-US', { maximumFractionDigits: 3 })
const palette = ['#07835b', '#4276c5', '#d97706', '#8054b9']
const routes: Record<string, string> = {
  '/api/realtime': '实时工况',
  '/api/system/status': '系统状态',
  '/api/alarms': '报警列表',
  '/api/meta': '平台信息',
  '/api/devices': '设备台账',
}

function trend(
  times: number[],
  series: { name: string; data: (number | null)[] }[],
) {
  return {
    animation: false,
    color: palette,
    tooltip: baseTooltip(),
    grid: baseGrid({ top: 35, left: 4, right: 18 }),
    legend: {
      right: 0,
      top: 0,
      icon: 'roundRect',
      itemHeight: 4,
      itemWidth: 14,
      textStyle: { color: '#51646c' },
    },
    xAxis: baseXAxis({
      type: 'time',
      axisLabel: {
        formatter: clock,
        hideOverlap: true,
        color: '#64747b',
        fontSize: 11,
      },
    }),
    yAxis: baseYAxis({ min: 0, axisLabel: { color: '#64747b', fontSize: 11 } }),
    series: series.map((s, i) => ({
      type: 'line',
      name: s.name,
      showSymbol: times.length < 6,
      symbolSize: 5,
      data: s.data.map((v, j) => [times[j], v]),
      areaStyle: { color: areaGradient(palette[i], 0.16) },
      lineStyle: { width: 2 },
    })),
  }
}

function MediaTest() {
  const ref = useRef<HTMLVideoElement>(null)
  const start = useRef(0)
  const [info, setInfo] = useState('按需加载 10 秒样片，记录首次播放耗时。')
  function test() {
    const v = ref.current!
    start.current = performance.now()
    setInfo('等待播放…')
    v.src = './transfer-test.mp4?trial=' + Date.now()
    v.play().catch(() =>
      setInfo('播放未开始，请检查浏览器视频支持或手动播放。'),
    )
  }
  return (
    <section className="nm-box nm-media">
      <div>
        <h3>视频加载实验</h3>
        <p>展示版录像回放，非现场直播</p>
        <button onClick={test}>开始测试</button>
        <p role="status">{info}</p>
      </div>
      <video
        ref={ref}
        controls
        playsInline
        muted
        preload="none"
        poster="./images/main-monitor-fallback.png"
        onPlaying={() => {
          if (start.current) {
            setInfo(
              '首次播放耗时 ' +
                Math.round(performance.now() - start.current) +
                ' ms',
            )
            start.current = 0
          }
        }}
        onError={() => setInfo('视频加载失败，请检查样片与格式。')}
      />
    </section>
  )
}

export default function NetworkPage() {
  const [period, setPeriod] = useState(5)
  const [paused, setPaused] = useState(false)
  const [frame, setFrame] = useState(() => ({
    now: Date.now(),
    items: snapshot(),
  }))
  const [hosts, setHosts] = useState<Host[]>([])
  const [mode, setMode] = useState('读取中')
  useEffect(() => {
    if (paused) return
    const update = () => setFrame({ now: Date.now(), items: snapshot() })
    update()
    const timer = setInterval(update, 1000)
    let closed = false,
      busy = false
    async function poll() {
      if (busy) return
      busy = true
      try {
        const res = await fetch('./network.json', {
          cache: 'no-store',
          signal: AbortSignal.timeout(8000),
        })
        const data = await res.json()
        if (!res.ok || !Array.isArray(data) || !data.length) throw Error()
        if (!closed) {
          setHosts(data)
          setMode(data[0].archive ? '实验回放' : '主机实测')
        }
      } catch {
        if (!closed) setMode('采样不可用')
      } finally {
        busy = false
      }
    }
    poll()
    const hostTimer = setInterval(poll, 5000)
    return () => {
      closed = true
      clearInterval(timer)
      clearInterval(hostTimer)
    }
  }, [paused])
  const items = frame.items.filter((x) => frame.now - x.time <= period * 60000)
  const stats = summary(items)
  const last = hosts[hosts.length - 1]
  const host = hosts.filter((h) => last.ts - h.ts <= period * 60)
  const health = analyze(host)
  const stale =
    mode === '主机实测' && last && frame.now - last.ts * 1000 > 25000
  const errors = items.filter((x) => x.result !== 'OK' || x.ms >= 1000)
  const notices = [
    ...errors.map(
      (x) =>
        clock(x.time) +
        ' ' +
        x.route +
        ' ' +
        (x.result === 'OK'
          ? fmt(x.ms) + ' ms'
          : x.result + ' ' + (x.code || '')),
    ),
    ...health.notices,
  ]
  const ok = items.filter((x) => x.result === 'OK')
  const metrics = [
    {
      name: '请求成功率',
      value: fmt(stats.success, 2),
      unit: '%',
      detail: items.length + ' 次请求，失败 ' + stats.failures + ' 次',
      icon: IconRadar,
    },
    {
      name: 'P95 响应耗时',
      value: fmt(stats.p95),
      unit: 'ms',
      detail: '平均 ' + fmt(stats.avg) + ' ms',
      icon: IconClock,
    },
    {
      name: 'TCP 连接数',
      value: fmt(last?.connections),
      unit: '条',
      detail: last ? clock(last.ts * 1000) + ' 主机快照' : '等待主机样本',
      icon: IconDevice,
    },
    {
      name: '窗口重传占比',
      value: fmt(health.ratio, 3),
      unit: '%',
      detail: host.length + ' 条主机样本',
      icon: IconChart,
    },
  ]
  const online = location.port === '18083'
  return (
    <div className="nm">
      <div className="nm-tools">
        <div className="nm-actions">
          {[1, 5, 15].map((n) => (
            <button
              key={n}
              aria-pressed={period === n}
              onClick={() => setPeriod(n)}
            >
              近 {n} 分钟
            </button>
          ))}
        </div>
        <div className="nm-actions">
          <button onClick={() => setPaused(!paused)}>
            {paused ? '继续刷新' : '暂停刷新'}
          </button>
          <button disabled={!host.length} onClick={() => download('tcp', host)}>
            导出主机
          </button>
          <button
            className="nm-primary"
            disabled={!items.length}
            onClick={() => download('http', items)}
          >
            导出请求
          </button>
        </div>
      </div>
      <div className="nm-flow nm-box">
        <strong>通信路径</strong>
        <span>浏览器</span>
        <b>{location.protocol === 'https:' ? 'HTTPS' : 'HTTP'} →</b>
        {location.port !== '18084' && (
          <>
            <span>{online ? 'Nginx :18083' : '本地代理'}</span>
            <b>HTTP →</b>
          </>
        )}
        <span>FastAPI :18084</span>
        <em className={stale || mode !== '主机实测' ? 'nm-amber' : ''}>
          {stale ? '主机数据过期' : mode}
          {paused ? ' / 显示已暂停' : ''}
        </em>
      </div>
      <div className="nm-cards">
        {metrics.map((m, i) => (
          <section className="nm-box" key={m.name}>
            <h3>
              <span style={{ color: palette[i], display: 'flex' }}>
                <m.icon size={19} />
              </span>
              {m.name}
            </h3>
            <strong>{m.value}</strong> {m.unit}
            <p>{m.detail}</p>
          </section>
        ))}
      </div>
      <div className="nm-grid">
        <section className="nm-box">
          <h3>
            业务接口响应耗时 <small>ms</small>
          </h3>
          {ok.length ? (
            <Chart
              height={203}
              option={trend(
                ok.map((x) => x.time),
                [{ name: '成功请求', data: ok.map((x) => x.ms) }],
              )}
            />
          ) : (
            <p>等待成功请求</p>
          )}
        </section>
        <section className="nm-box">
          <h3>
            接口统计 <small>当前标签页</small>
          </h3>
          <div className="nm-row">
            <span>接口</span>
            <span>次数</span>
            <span>成功率</span>
            <span>P95 / ms</span>
          </div>
          <div className="nm-list">
            {Array.from(new Set(items.map((x) => x.route))).map((route) => {
              const group = items.filter((x) => x.route === route),
                s = summary(group)
              return (
                <div className="nm-row" key={route}>
                  <span title={route}>{routes[route] || route}</span>
                  <span>{group.length}</span>
                  <span>{fmt(s.success)}%</span>
                  <span>{fmt(s.p95)}</span>
                </div>
              )
            })}
          </div>
        </section>
        <section className="nm-box">
          <h3>
            主机网卡流量 <small>KiB/s</small>
          </h3>
          {host.length ? (
            <Chart
              height={203}
              option={trend(
                host.map((x) => x.ts * 1000),
                [
                  { name: '接收', data: host.map((x) => x.rx) },
                  { name: '发送', data: host.map((x) => x.tx) },
                ],
              )}
            />
          ) : (
            <p>暂无有效主机数据</p>
          )}
        </section>
        <section className="nm-box">
          <h3>
            通信异常 <small>{notices.length} 条</small>
          </h3>
          <p>记录失败请求、耗时达到 1 秒的请求及持续重传。</p>
          <div className="nm-list">
            {notices.length ? (
              notices
                .slice()
                .reverse()
                .map((n, i) => (
                  <div className="nm-event" key={i}>
                    {n}
                  </div>
                ))
            ) : (
              <div className="nm-clear">
                {!items.length || !host.length || stale || mode === '采样不可用'
                  ? '等待完整数据'
                  : '当前窗口未触发告警'}
              </div>
            )}
          </div>
        </section>
      </div>
      <MediaTest />
      <details className="nm-box">
        <summary>采样范围与指标说明</summary>
        <p>
          接口数据来自本标签页加载以来最近 4000 次业务请求。成功要求 HTTP 2xx 且
          JSON 可解析。耗时从发起请求到解析完成，P95 取成功耗时升序排列的第
          ⌈0.95n⌉ 项。暂停仅冻结展示。
        </p>
        <p>
          主机数据按最新样本向前取窗，每 5
          秒采集。网卡速率覆盖整台服务器默认网卡，TCP
          统计包含回环流量。重传占比为重传增量之和除以发送增量之和，不能直接等同于丢包率。每次发送至少
          100 段并连续 3 次重传占比达到 2%
          时记录告警。实验回放使用存档，与当前浏览器时间无关。
        </p>
      </details>
    </div>
  )
}
