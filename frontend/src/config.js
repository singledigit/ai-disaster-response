// Runtime config — values from frontend/.env.local (see .env.local.example).

export const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || ''

export const COGNITO_REGION =
  import.meta.env.VITE_COGNITO_REGION || 'us-west-2'

export const COGNITO_USER_POOL_ID =
  import.meta.env.VITE_COGNITO_USER_POOL_ID || ''

export const COGNITO_CLIENT_ID =
  import.meta.env.VITE_COGNITO_CLIENT_ID || ''

// AppSync Events endpoints (host only, no protocol prefix needed for HTTP;
// realtime endpoint used by appsync.js WebSocket client)
export const APPSYNC_HTTP_ENDPOINT =
  import.meta.env.VITE_APPSYNC_HTTP_ENDPOINT || ''

export const APPSYNC_REALTIME_ENDPOINT =
  import.meta.env.VITE_APPSYNC_REALTIME_ENDPOINT || ''
