import axios from 'axios'

const api = axios.create({ baseURL: '/api' })

/** Decode the exp claim from a JWT without verifying the signature (UI-only). */
function getTokenExp(token) {
  try { return JSON.parse(atob(token.split('.')[1])).exp } catch { return 0 }
}

function redirectToLogin() {
  localStorage.removeItem('admin_routine_token')
  localStorage.removeItem('admin_routine_user')
  window.location.replace('/login')
}

let redirecting = false

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('admin_routine_token')
  if (token) {
    if (getTokenExp(token) - Date.now() / 1000 < 60) {
      if (!redirecting) { redirecting = true; redirectToLogin() }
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
      redirectToLogin()
    }
    return Promise.reject(err)
  }
)

export default api
