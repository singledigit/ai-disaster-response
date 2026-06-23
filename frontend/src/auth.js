/**
 * Cognito auth via the low-level InitiateAuth / RespondToAuthChallenge APIs.
 * No Amplify dependency — raw fetch against the Cognito endpoint.
 * Handles NEW_PASSWORD_REQUIRED challenge (forced on first admin-created login).
 */
import { COGNITO_REGION, COGNITO_CLIENT_ID } from './config.js'

const ENDPOINT = `https://cognito-idp.${COGNITO_REGION}.amazonaws.com/`

async function cognitoPost(target, body) {
  const res = await fetch(ENDPOINT, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/x-amz-json-1.1',
      'X-Amz-Target': target,
    },
    body: JSON.stringify(body),
  })
  const data = await res.json()
  if (!res.ok) {
    const msg = data.message || data.__type || 'Authentication error'
    throw new Error(msg)
  }
  return data
}

const SESSION_KEY = 'df_rescue_tokens'

export function getTokens() {
  try { return JSON.parse(sessionStorage.getItem(SESSION_KEY)) } catch { return null }
}

export function getIdToken() {
  return getTokens()?.IdToken || null
}

export function saveTokens(tokens) {
  sessionStorage.setItem(SESSION_KEY, JSON.stringify(tokens))
}

export function clearTokens() {
  sessionStorage.removeItem(SESSION_KEY)
}

export function isAuthenticated() {
  return !!getIdToken()
}

/** Standard username+password sign-in. Returns { done: true } or
 *  { challenge: 'NEW_PASSWORD_REQUIRED', session, email } */
export async function signIn(email, password) {
  const data = await cognitoPost('AWSCognitoIdentityProviderService.InitiateAuth', {
    AuthFlow: 'USER_PASSWORD_AUTH',
    ClientId: COGNITO_CLIENT_ID,
    AuthParameters: { USERNAME: email, PASSWORD: password },
  })

  if (data.AuthenticationResult) {
    saveTokens(data.AuthenticationResult)
    return { done: true }
  }

  if (data.ChallengeName === 'NEW_PASSWORD_REQUIRED') {
    return { challenge: 'NEW_PASSWORD_REQUIRED', session: data.Session, email }
  }

  throw new Error(`Unexpected challenge: ${data.ChallengeName}`)
}

/** Complete the NEW_PASSWORD_REQUIRED challenge with a new password. */
export async function completeNewPassword(email, newPassword, session) {
  const data = await cognitoPost(
    'AWSCognitoIdentityProviderService.RespondToAuthChallenge',
    {
      ChallengeName: 'NEW_PASSWORD_REQUIRED',
      ClientId: COGNITO_CLIENT_ID,
      ChallengeResponses: { USERNAME: email, NEW_PASSWORD: newPassword },
      Session: session,
    }
  )
  if (data.AuthenticationResult) {
    saveTokens(data.AuthenticationResult)
    return { done: true }
  }
  throw new Error('Password change failed')
}

export function signOut() {
  clearTokens()
}
