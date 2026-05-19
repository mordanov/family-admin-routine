import axios from 'axios'

const api = axios.create({ baseURL: '/api' })

/** Decode the exp claim from a JWT without verifying the signature (UI-only). */
function getTokenExp(token) {
  try { return JSON.parse(atob(token.split('.')[1])).exp } catch { return 0 }
}

/** Redirect the browser to the auth service login page, preserving current URL. */
function redirectToAuth() {
  const authUrl = import.meta.env.VITE_AUTH_URL || 'http://localhost:3000'
  window.location.replace(
    `${authUrl}/auth/login?redirect_after=${encodeURIComponent(window.location.href)}`
  )
}

let redirecting = false

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('admin_routine_token')
  if (token) {
    // Proactively redirect before the request fires if the token expires in < 60 s
    if (getTokenExp(token) - Date.now() / 1000 < 60) {
      if (!redirecting) { redirecting = true; redirectToAuth() }
      return Promise.reject(new Error('token_expired'))
    }
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

api.interceptors.response.use(
  (r) => r,
  (err) => {
    if (err.response?.status === 401 && !redirecting) {
      redirecting = true
      localStorage.removeItem('admin_routine_token')
      localStorage.removeItem('admin_routine_user')
      redirectToAuth()
    }
    return Promise.reject(err)
  }
)

export default api
