/**
 * 视频监控页。
 *
 * 当前提交环境未接入现场视频流：
 *   Camera 01 显示固定监控图（主监控点，带机位标识）；
 *   Camera 02~04 显示待接入占位，不冒充已有画面。
 */

import Panel from '../components/Panel'
import MonitorVideo, { cameraVideoSrc } from '../components/MonitorVideo'
import { Badge, MetricList, MetricRow } from '../components/Badge'
import { IconVideo } from '../components/icons'
import type { PlatformMeta } from '../types'
import './VideoPage.css'

interface VideoPageProps {
  meta: PlatformMeta | null
}

interface PointSlot {
  camera: string
  point: string
  position: number
  deviceId: string
  deviceIp: string
  hasStream: boolean
}

/**
 * 4 个监控点。Camera 01 为主监控点，当前显示固定监控图；
 * Camera 02~04 尚未接入现场视频流，显示待接入占位。
 *
 * 注意：机位编号与点位号是两套编号 —— 主监控画面是 Camera 01，
 * 对应点位 2（制丝线 2 号输送段）；Camera 02 对应点位 1。
 * 该映射与后端 devices.py 的 CAMERA_NUMBER 保持一致。
 */
/** 具备雷达 + 视觉的点位数（Camera 01~03），用于概览统计 */
const RADAR_VISION_COUNT = 3

const POINTS: PointSlot[] = [
  {
    camera: 'Camera 01',
    point: '制丝线 2 号工位',
    position: 2,
    deviceId: 'RAD-02',
    deviceIp: '192.168.1.198',
    hasStream: true,
  },
  {
    camera: 'Camera 02',
    point: '制丝线 1 号工位',
    position: 1,
    deviceId: 'RAD-01',
    deviceIp: '192.168.1.197',
    /* 当前未接入现场视频流，显示待接入占位 */
    hasStream: false,
  },
  {
    camera: 'Camera 03',
    point: '制丝线 3 号工位',
    position: 3,
    deviceId: 'RAD-03',
    deviceIp: '192.168.1.199',
    hasStream: false,
  },
  {
    camera: 'Camera 04',
    point: '叶线输送段',
    position: 4,
    deviceId: 'CAM-04',
    deviceIp: '192.168.1.204',
    hasStream: false,
  },
]

export default function VideoPage({ meta }: VideoPageProps) {
  const main = POINTS[0]
  const timestamp = new Date().toLocaleString('zh-CN', { hour12: false })

  return (
    <div className="video-page">
      <div className="video-page__layout">
        <Panel
          tone="primary"
          flush
          title={`主监控画面 · ${main.camera}`}
          icon={<IconVideo size={14} />}
          description={`${main.point} · 设备 ${main.deviceId} · ${main.deviceIp}`}
          extra={
            /* 主监控点使用已配置的固定画面 */
            <Badge tone="normal" dot>
              已接入
            </Badge>
          }
        >
          <div className="video-page__main-wrap">
            <MonitorVideo cameraLabel={main.camera} timestamp={timestamp} hasStream />
          </div>
        </Panel>

        <div className="video-page__side">
          <Panel title="监控点概览" icon={<IconVideo size={14} />}>
            <MetricList>
              <MetricRow
                label="监控点位"
                value={POINTS.length}
                unit="个"
                hint="本平台规划接入的监控点位数量"
              />
              <MetricRow
                label="已接入画面"
                value={POINTS.filter((point) => point.hasStream).length}
                unit="路"
                tone="normal"
                /* 现场视频流尚未接入，各点位均未取到实时画面 */
                hint="主监控点使用固定画面"
              />
              <MetricRow
                label="规划带异常检测"
                value={RADAR_VISION_COUNT}
                unit="路"
                hint="同时具备雷达与视觉的点位"
              />
              <MetricRow label="摄像机" value={meta?.devices.camera ?? 15} unit="台" hint="现场已部署数量" />
              <MetricRow label="激光雷达" value={meta?.devices.radar ?? 3} unit="台" hint="现场已部署数量" />
              <MetricRow
                label="视频编码"
                value="H.265"
                tone="info"
                hint="海康威视 DS-2CD2242CX8-L，400 万像素，25 fps"
              />
            </MetricList>
          </Panel>
        </div>
      </div>

      {/* ---- 多监控点缩略区 ---- */}
      <div className="grid grid--4 video-page__grid">
        {POINTS.slice(1).map((slot) => (
          <Panel
            key={slot.camera}
            flush
            title={slot.camera}
            icon={<IconVideo size={14} />}
          >
            <div className="video-page__thumb">
              <MonitorVideo
                cameraLabel={slot.camera}
                showTimestamp={false}
                hasStream={slot.hasStream}
                placeholderText={`${slot.camera} 待接入`}
                videoSrc={cameraVideoSrc(slot.camera)}
              />
            </div>
            <div className="video-page__thumb-meta">
              <span>{slot.point}</span>
              <span className="mono">{slot.deviceId}</span>
            </div>
          </Panel>
        ))}
      </div>
    </div>
  )
}
