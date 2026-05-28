import { create } from 'zustand'
import { clearRememberCookies } from '../utils/cookies'

function initToken() {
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
    window.location.replace('/login')
  },
}))
