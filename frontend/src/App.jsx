import React from 'react'
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { useAuthStore } from './store/authStore'
import DashboardPage from './pages/Dashboard'

function RequireAuth({ children }) {
  const { token } = useAuthStore()
  if (!token) {
    const authUrl = import.meta.env.VITE_AUTH_URL || 'http://localhost:3000'
    window.location.replace(
      `${authUrl}/auth/login?redirect_after=${encodeURIComponent(window.location.href)}`
    )
    return null
  }
  return children
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route
          path="/"
          element={
            <RequireAuth>
              <DashboardPage />
            </RequireAuth>
          }
        />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  )
}
