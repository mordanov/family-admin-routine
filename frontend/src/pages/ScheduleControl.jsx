import React, { useState } from 'react'
import { removeSchedule, saveSchedule } from '../api/backups'

const DEFAULT = { every: 'daily', time: '03:00', weekday: 6, day: 1 }

// Auto-saves on every change. Times are UTC.
export default function ScheduleControl({ site, schedule, nextRun, onSaved, t }) {
  const [err, setErr] = useState('')
  const value = schedule ? schedule.every : 'off'

  const apply = async (spec) => {
    setErr('')
    try {
      if (spec) await saveSchedule(site, spec)
      else await removeSchedule(site)
      await onSaved()
    } catch (e) {
      setErr(e.response?.data?.detail?.[0]?.msg || e.response?.data?.detail || e.message)
    }
  }

  const change = (patch) => apply({ ...(schedule || DEFAULT), ...patch })
  const days = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']

  return (
    <div className="schedule">
      <div className="schedule-row">
        <label>{t('autoBackup')}</label>
        <select
          value={value}
          onChange={(e) => (e.target.value === 'off' ? apply(null) : change({ every: e.target.value }))}
        >
          <option value="off">{t('schedOff')}</option>
          <option value="daily">{t('schedDaily')}</option>
          <option value="weekly">{t('schedWeekly')}</option>
          <option value="monthly">{t('schedMonthly')}</option>
        </select>
        {schedule && (
          <input
            type="time"
            value={schedule.time}
            onChange={(e) => e.target.value && change({ time: e.target.value })}
          />
        )}
        {schedule?.every === 'weekly' && (
          <select value={schedule.weekday} onChange={(e) => change({ weekday: +e.target.value })}>
            {days.map((d, i) => <option key={d} value={i}>{t('day_' + d)}</option>)}
          </select>
        )}
        {schedule?.every === 'monthly' && (
          <select value={schedule.day} onChange={(e) => change({ day: +e.target.value })}>
            {Array.from({ length: 28 }, (_, i) => i + 1).map((d) => <option key={d} value={d}>{d}</option>)}
          </select>
        )}
        {schedule && <span className="schedule-utc">UTC</span>}
      </div>
      {nextRun && <div className="schedule-next">{t('nextBackup')} {new Date(nextRun).toLocaleString()}</div>}
      {err && <div className="schedule-err">{String(err)}</div>}
    </div>
  )
}
