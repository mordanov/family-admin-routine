import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import DashboardPage from '../src/pages/Dashboard'
import { useAuthStore } from '../src/store/authStore'

const mockNavigate = vi.fn()

vi.mock('react-router-dom', async (importActual) => {
  const actual = await importActual()
  return { ...actual, useNavigate: () => mockNavigate }
})

vi.mock('../src/store/authStore', () => ({
  useAuthStore: vi.fn(),
}))

vi.mock('../src/api/backups', () => ({
  getSites:      vi.fn(),
  getBackups:    vi.fn(),
  createBackup:  vi.fn(),
  getJobStatus:  vi.fn(),
  restoreBackup: vi.fn(),
  deleteBackup:  vi.fn(),
  downloadBackup: vi.fn(),
  saveSettings:  vi.fn(),
}))

import {
  getSites,
  getBackups,
  createBackup,
  deleteBackup,
  getJobStatus,
  saveSettings,
} from '../src/api/backups'

const site = (name, volumes, last_backup = null) => ({
  name, volumes, last_backup, has_db: true,
  settings: { db: true, volumes: null, schedule: null, retention: 4 }, next_run: null,
})

const MOCK_SITES = [
  site('reminders-app', []),
  site('poetry-site', ['uploads'], '2026-01-15T10:00:00'),
  site('news-site', ['photos']),
  site('budget-site', ['uploads']),
  site('family-kitchen-recipes', ['uploads', 'documents']),
]

const MOCK_BACKUPS = [
  { filename: 'reminders-app_20260101_120000.zip', site: 'reminders-app', size_bytes: 2048, created_at: '2026-01-01T12:00:00' },
  { filename: 'poetry-site_20260115_100000.zip',   site: 'poetry-site',   size_bytes: 51200, created_at: '2026-01-15T10:00:00' },
]

const mockLogout = vi.fn()

const renderDashboard = () =>
  render(
    <MemoryRouter>
      <DashboardPage />
    </MemoryRouter>
  )

describe('DashboardPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    useAuthStore.mockReturnValue({ username: 'admin1', logout: mockLogout })
    getSites.mockResolvedValue(MOCK_SITES)
    getBackups.mockResolvedValue(MOCK_BACKUPS)
  })

  // ── Initial render ─────────────────────────────────────────────────────────

  it('shows the app title in the header', async () => {
    renderDashboard()
    await waitFor(() => expect(screen.getByText(/admin routine/i)).toBeInTheDocument())
  })

  it('shows the logged-in username', async () => {
    renderDashboard()
    await waitFor(() => expect(screen.getByText(/admin1/i)).toBeInTheDocument())
  })

  it('renders a site card for each site', async () => {
    renderDashboard()
    // Use getAllByText — site names appear in the card, filter dropdown, and badge
    await waitFor(() => {
      expect(screen.getAllByText(/reminders/i).length).toBeGreaterThan(0)
      expect(screen.getAllByText(/poetry/i).length).toBeGreaterThan(0)
      expect(screen.getAllByText(/news/i).length).toBeGreaterThan(0)
      expect(screen.getAllByText(/budget/i).length).toBeGreaterThan(0)
      expect(screen.getAllByText(/recipes/i).length).toBeGreaterThan(0)
    })
  })

  it('shows last backup date when available', async () => {
    renderDashboard()
    await waitFor(() => {
      // poetry-site has a last_backup set
      expect(screen.queryAllByText(/1\/15\/2026|15.01.2026|2026-01-15/i).length).toBeGreaterThan(0)
    })
  })

  it('renders backup rows in the table', async () => {
    renderDashboard()
    await waitFor(() => {
      expect(screen.getByText('reminders-app_20260101_120000.zip')).toBeInTheDocument()
      expect(screen.getByText('poetry-site_20260115_100000.zip')).toBeInTheDocument()
    })
  })

  it('renders download buttons for each backup', async () => {
    renderDashboard()
    await waitFor(() => {
      const buttons = screen.getAllByRole('button', { name: /download/i })
      expect(buttons.length).toBe(2)
    })
  })

  it('renders restore and delete buttons', async () => {
    renderDashboard()
    await waitFor(() => {
      expect(screen.getAllByRole('button', { name: /restore/i })).toHaveLength(2)
      expect(screen.getAllByRole('button', { name: /delete/i })).toHaveLength(2)
    })
  })

  // ── Backup creation ────────────────────────────────────────────────────────

  it('calls createBackup with the site name when button clicked', async () => {
    createBackup.mockResolvedValue({ job_id: 'job-123' })
    getJobStatus.mockResolvedValue({ status: 'done', message: 'Backup complete.', site: 'reminders-app', filename: 'x.zip' })
    renderDashboard()

    await waitFor(() => screen.getAllByRole('button', { name: /create backup/i }))
    const buttons = screen.getAllByRole('button', { name: /create backup/i })
    await userEvent.click(buttons[0])

    await waitFor(() => expect(createBackup).toHaveBeenCalledTimes(1))
  })

  it('shows pending indicator immediately after backup is triggered', async () => {
    createBackup.mockResolvedValue({ job_id: 'job-999' })
    // getJobStatus is polled every 2s — won't fire during the test, so we
    // only verify the immediate "Queued…" state that is set synchronously.
    renderDashboard()

    await waitFor(() => screen.getAllByRole('button', { name: /create backup/i }))
    const buttons = screen.getAllByRole('button', { name: /create backup/i })
    await userEvent.click(buttons[0])

    // Jobs bar appears immediately with the initial pending message
    await waitFor(() =>
      expect(screen.getByText(/queued/i)).toBeInTheDocument()
    )
  })

  // ── Delete backup ──────────────────────────────────────────────────────────

  it('calls deleteBackup and refreshes list after confirm', async () => {
    deleteBackup.mockResolvedValue({ ok: true })
    window.confirm = vi.fn().mockReturnValue(true)
    renderDashboard()

    await waitFor(() => screen.getAllByRole('button', { name: /delete/i }))
    await userEvent.click(screen.getAllByRole('button', { name: /delete/i })[0])

    await waitFor(() => expect(deleteBackup).toHaveBeenCalledTimes(1))
    expect(getSites).toHaveBeenCalledTimes(2) // initial + after delete
  })

  it('does not call deleteBackup when confirm is cancelled', async () => {
    window.confirm = vi.fn().mockReturnValue(false)
    renderDashboard()

    await waitFor(() => screen.getAllByRole('button', { name: /delete/i }))
    await userEvent.click(screen.getAllByRole('button', { name: /delete/i })[0])

    expect(deleteBackup).not.toHaveBeenCalled()
  })

  // ── Filter ─────────────────────────────────────────────────────────────────

  it('filters backup list by selected site', async () => {
    renderDashboard()
    await waitFor(() => screen.getByLabelText(/filter/i))

    const select = screen.getByLabelText(/filter/i)
    await userEvent.selectOptions(select, 'reminders-app')

    await waitFor(() => {
      expect(screen.getByText('reminders-app_20260101_120000.zip')).toBeInTheDocument()
      expect(screen.queryByText('poetry-site_20260115_100000.zip')).not.toBeInTheDocument()
    })
  })

  // ── Sign out ───────────────────────────────────────────────────────────────

  it('calls logout and navigates to /login on sign out', async () => {
    renderDashboard()
    await waitFor(() => screen.getByRole('button', { name: /sign out/i }))
    await userEvent.click(screen.getByRole('button', { name: /sign out/i }))

    expect(mockLogout).toHaveBeenCalled()
    expect(mockNavigate).toHaveBeenCalledWith('/login')
  })

  // ── Empty state ────────────────────────────────────────────────────────────

  it('shows empty-state message when no backups exist', async () => {
    getBackups.mockResolvedValue([])
    renderDashboard()
    await waitFor(() =>
      expect(screen.getByText(/no backups yet/i)).toBeInTheDocument()
    )
  })

  describe('per-site backup settings', () => {
    beforeEach(() => {
      useAuthStore.mockReturnValue({ username: 'admin1', logout: mockLogout })
      getSites.mockResolvedValue(MOCK_SITES)
      getBackups.mockResolvedValue([])
      saveSettings.mockResolvedValue({})
    })

    it('saves the selection when the database checkbox is toggled', async () => {
      renderDashboard()
      const boxes = await screen.findAllByRole('checkbox', { name: /database/i })
      await userEvent.click(boxes[0])
      expect(saveSettings).toHaveBeenCalledWith('reminders-app', expect.objectContaining({ db: false }))
    })

    it('sends an explicit volume list once a volume is unchecked', async () => {
      renderDashboard()
      const documents = await screen.findByRole('checkbox', { name: 'documents' })
      await userEvent.click(documents)
      expect(saveSettings).toHaveBeenCalledWith('family-kitchen-recipes', expect.objectContaining({ volumes: ['uploads'] }))
    })

    it('saves a schedule when a frequency is chosen', async () => {
      renderDashboard()
      const selects = await screen.findAllByRole('combobox', { name: /auto backup/i })
      await userEvent.selectOptions(selects[0], 'weekly')
      expect(saveSettings).toHaveBeenCalledWith('reminders-app', expect.objectContaining({ schedule: expect.objectContaining({ every: 'weekly' }) }))
    })
  })

  describe('backups table', () => {
    // 12 poetry-site backups (day 01..12) plus one newer-looking name from another site.
    const many = [
      ...Array.from({ length: 12 }, (_, i) => ({
        filename: `poetry-site_202601${String(i + 1).padStart(2, '0')}_100000.zip`,
        site: 'poetry-site', size_bytes: 1024, created_at: `2026-01-${String(i + 1).padStart(2, '0')}T10:00:00`,
      })),
      { filename: 'zzz-site_20251201_100000.zip', site: 'news-site', size_bytes: 1, created_at: '2025-12-01T10:00:00' },
    ]
    beforeEach(() => {
      useAuthStore.mockReturnValue({ username: 'admin1', logout: mockLogout })
      getSites.mockResolvedValue(MOCK_SITES)
      getBackups.mockResolvedValue(many)
    })
    const filenames = () => screen.getAllByRole('row').slice(1).map((r) => within(r).getAllByRole('cell')[0].textContent)

    it('sorts by created date, newest first, and shows 10 rows per page', async () => {
      renderDashboard()
      await screen.findByText(/page 1 of 2/i)
      const names = filenames()
      expect(names).toHaveLength(10)
      expect(names[0]).toBe('poetry-site_20260112_100000.zip')
      expect(names[9]).toBe('poetry-site_20260103_100000.zip')
    })

    it('pages forward and back', async () => {
      renderDashboard()
      await userEvent.click(await screen.findByRole('button', { name: /next/i }))
      expect(screen.getByText(/page 2 of 2/i)).toBeInTheDocument()
      expect(filenames()).toEqual(['poetry-site_20260102_100000.zip', 'poetry-site_20260101_100000.zip', 'zzz-site_20251201_100000.zip'])
      expect(screen.getByRole('button', { name: /next/i })).toBeDisabled()
      await userEvent.click(screen.getByRole('button', { name: /prev/i }))
      expect(screen.getByText(/page 1 of 2/i)).toBeInTheDocument()
    })

    it('hides the pager when everything fits on one page', async () => {
      getBackups.mockResolvedValue(many.slice(0, 3))
      renderDashboard()
      await screen.findByText('poetry-site_20260101_100000.zip')
      expect(screen.queryByText(/page 1 of/i)).not.toBeInTheDocument()
    })

    it('shows when each backup expires (default retention 4)', async () => {
      renderDashboard()
      await screen.findByText(/page 1 of 2/i)
      const cell = (name) => within(screen.getByText(name).closest('tr')).getByText(/backup/i)
      expect(cell('poetry-site_20260112_100000.zip')).toHaveTextContent('After 4 more backups')
      expect(cell('poetry-site_20260109_100000.zip')).toHaveTextContent('At next backup')  // 4th newest
      expect(cell('poetry-site_20260103_100000.zip')).toHaveTextContent('At next backup')  // beyond retention
    })
  })

  it('saves the retention value on blur', async () => {
    useAuthStore.mockReturnValue({ username: 'admin1', logout: mockLogout })
    getSites.mockResolvedValue(MOCK_SITES.map((x) => ({ ...x, settings: { ...x.settings, retention: 4 } })))
    getBackups.mockResolvedValue([])
    saveSettings.mockResolvedValue({})
    renderDashboard()
    const inputs = await screen.findAllByLabelText(/keep last/i)
    await userEvent.clear(inputs[1])
    await userEvent.type(inputs[1], '7')
    await userEvent.tab()
    expect(saveSettings).toHaveBeenCalledWith('poetry-site', expect.objectContaining({ retention: 7 }))
  })
})
