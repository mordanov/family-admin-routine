import React, { useState } from 'react'
import { saveSettings } from '../api/backups'

const DEFAULT_SCHEDULE = { every: 'daily', time: '03:00', weekday: 6, day: 1 }
const DAYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']

// What to back up (database / volumes) and when. Used by the manual button and the scheduler alike.
// Every change saves immediately. Times are UTC.
export default function SiteBackupSettings({ site, onSaved, t }) {
  const [err, setErr] = useState('')
  const { settings, has_db: hasDb, volumes } = site
  const schedule = settings.schedule
  const selected = settings.volumes ?? volumes // null = all volumes

  const apply = async (patch) => {
    setErr('')
    try {
      await saveSettings(site.name, { ...settings, ...patch })
      await onSaved()
    } catch (e) {
      const d = e.response?.data?.detail
      setErr(Array.isArray(d) ? d[0]?.msg : d || e.message)
    }
  }

  const toggleVolume = (name) => {
    const next = selected.includes(name) ? selected.filter((v) => v !== name) : [...selected, name]
    apply({ volumes: next.length === volumes.length ? null : next })
  }
  const setSchedule = (patch) => apply({ schedule: { ...(schedule || DEFAULT_SCHEDULE), ...patch } })

  return (
    <div className="schedule">
      {(hasDb || volumes.length > 0) && (
        <div className="schedule-what">
          <span>{t('backupWhat')}</span>
          {hasDb && (
            <label>
              <input type="checkbox" checked={settings.db} onChange={() => apply({ db: !settings.db })} />
              {t('dbLabel')}
            </label>
          )}
          {volumes.map((v) => (
            <label key={v}>
              <input type="checkbox" checked={selected.includes(v)} onChange={() => toggleVolume(v)} />
              {v}
            </label>
          ))}
        </div>
      )}
      <div className="schedule-row">
        <label>{t('autoBackup')}</label>
        <select
          aria-label={t('autoBackup')}
          value={schedule ? schedule.every : 'off'}
          onChange={(e) => (e.target.value === 'off' ? apply({ schedule: null }) : setSchedule({ every: e.target.value }))}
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
            onChange={(e) => e.target.value && setSchedule({ time: e.target.value })}
          />
        )}
        {schedule?.every === 'weekly' && (
          <select value={schedule.weekday} onChange={(e) => setSchedule({ weekday: +e.target.value })}>
            {DAYS.map((d, i) => <option key={d} value={i}>{t('day_' + d)}</option>)}
          </select>
        )}
        {schedule?.every === 'monthly' && (
          <select value={schedule.day} onChange={(e) => setSchedule({ day: +e.target.value })}>
            {Array.from({ length: 28 }, (_, i) => i + 1).map((d) => <option key={d} value={d}>{d}</option>)}
          </select>
        )}
        {schedule && <span className="schedule-utc">UTC</span>}
      </div>
      <div className="schedule-row">
        <label htmlFor={`keep-${site.name}`}>{t('keepLast')}</label>
        <input
          id={`keep-${site.name}`}
          key={settings.retention}
          type="number"
          min="1"
          max="365"
          defaultValue={settings.retention}
          className="retention-input"
          onBlur={(e) => {
            const n = parseInt(e.target.value, 10)
            if (n !== settings.retention) apply({ retention: n })
          }}
        />
      </div>
      {site.next_run && <div className="schedule-next">{t('nextBackup')} {new Date(site.next_run).toLocaleString()}</div>}
      {err && <div className="schedule-err">{String(err)}</div>}
    </div>
  )
}
