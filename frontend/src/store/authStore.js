import { create } from 'zustand'
import { clearRememberCookies } from '../utils/cookies'

/**
 * Read the access token on startup:
 *  1. Check URL fragment (#access_token=...) — set by auth service after login
 *  2. Fall back to localStorage
 */
function initToken() {
  if (typeof window !== 'undefined') {
    const hash = new URLSearchParams((window.location.hash ?? '').slice(1))
    const fragmentToken = hash.get('access_token')
    if (fragmentToken) {
      localStorage.setItem('admin_routine_token', fragmentToken)
      window.history.replaceState(null, '', window.location.pathname + window.location.search)
      return fragmentToken
    }
  }
  return localStorage.getItem('admin_routine_token')
}

/** Decode JWT payload without verifying signature (for UI use only). */
function decodeToken(token) {
  try { return JSON.parse(atob(token.split('.')[1])) } catch { return null }
}

const _token = initToken()
const _username = localStorage.getItem('admin_routine_user')

export const useAuthStore = create((set) => ({
  token: _token,
  username: _username,
  // decoded sub/grants from JWT
  user: _token ? decodeToken(_token) : null,

  login: (token, username) => {
    localStorage.setItem('admin_routine_token', token)
    localStorage.setItem('admin_routine_user', username)
    set({ token, username, user: decodeToken(token) })
  },

  setToken: (token) => {
    localStorage.setItem('admin_routine_token', token)
    set({ token, user: decodeToken(token) })
  },

  logout: () => {
    localStorage.removeItem('admin_routine_token')
    localStorage.removeItem('admin_routine_user')
    clearRememberCookies()
    set({ token: null, username: null, user: null })
    const authUrl = import.meta.env.VITE_AUTH_URL || 'http://localhost:3000'
    window.location.replace(`${authUrl}/auth/login`)
  },
}))
