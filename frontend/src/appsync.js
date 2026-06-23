/**
 * AppSync Events WebSocket client.
 *
 * Connects to the AppSync real-time endpoint using Cognito JWT auth,
 * subscribes to a channel, and calls onMessage for each event received.
 *
 * Protocol:
 *   wss://<realtime-endpoint>/event/realtime
 *   subprotocols: ["aws-appsync-event-ws", "header-<base64url(authHeader)>"]
 *
 * Auth header for Cognito:
 *   { Authorization: <IdToken>, host: <http-endpoint-host> }
 */
import { getIdToken } from './auth.js'
import { APPSYNC_REALTIME_ENDPOINT, APPSYNC_HTTP_ENDPOINT } from './config.js'

function b64url(obj) {
  return btoa(JSON.stringify(obj))
    .replace(/\+/g, '-')
    .replace(/\//g, '_')
    .replace(/=+$/, '')
}

/**
 * Subscribe to an AppSync Events channel.
 *
 * @param {string} channel  - e.g. "incidents/abc-123"
 * @param {function} onMessage - called with parsed event payload object
 * @returns {function} unsubscribe — call to close the WebSocket
 */
export function subscribe(channel, onMessage) {
  const token = getIdToken()
  if (!token) throw new Error('Not authenticated')

  // Extract just the hostname from the HTTP endpoint URL
  const httpHost = APPSYNC_HTTP_ENDPOINT.replace(/^https?:\/\//, '').replace(/\/.*$/, '')
  const realtimeUrl = `wss://${APPSYNC_REALTIME_ENDPOINT.replace(/^wss?:\/\//, '')}/event/realtime`

  const authHeader = b64url({ Authorization: token, host: httpHost })
  const ws = new WebSocket(realtimeUrl, ['aws-appsync-event-ws', `header-${authHeader}`])

  let subscriptionId = null
  let connected = false

  ws.onopen = () => {
    // Send connection_init — AppSync will ack with connection_ack
    ws.send(JSON.stringify({ type: 'connection_init' }))
  }

  ws.onmessage = (evt) => {
    const msg = JSON.parse(evt.data)
    switch (msg.type) {
      case 'connection_ack':
        connected = true
        // Register subscription
        subscriptionId = crypto.randomUUID()
        ws.send(JSON.stringify({
          type: 'subscribe',
          id: subscriptionId,
          channel,
          authorization: { Authorization: token, host: httpHost },
        }))
        break

      case 'subscribe_success':
        break  // subscribed

      case 'subscribe_error':
        console.error('AppSync subscribe error:', msg)
        break

      case 'data':
        if (msg.event) {
          try {
            const payload = typeof msg.event === 'string' ? JSON.parse(msg.event) : msg.event
            onMessage(payload)
          } catch (e) {
            console.error('AppSync message parse error:', e)
          }
        }
        break

      case 'ka':
        break  // keep-alive, ignore

      case 'connection_error':
        console.error('AppSync connection error:', msg)
        break
    }
  }

  ws.onerror = (e) => console.error('AppSync WebSocket error:', e)

  return () => {
    if (subscriptionId && connected) {
      try {
        ws.send(JSON.stringify({ type: 'unsubscribe', id: subscriptionId }))
      } catch (_) { /* ignore if already closing */ }
    }
    ws.close()
  }
}
