<script setup>
import { ref } from 'vue'
import { signIn, completeNewPassword } from '../auth.js'

const emit = defineEmits(['authenticated'])

// Stages: 'login' | 'new-password'
const stage = ref('login')
const email = ref('')
const password = ref('')
const newPassword = ref('')
const confirmPassword = ref('')
const error = ref(null)
const loading = ref(false)
let pendingSession = null

async function handleLogin() {
  error.value = null
  if (!email.value || !password.value) { error.value = 'Email and password are required.'; return }
  loading.value = true
  try {
    const result = await signIn(email.value, password.value)
    if (result.done) {
      emit('authenticated')
    } else if (result.challenge === 'NEW_PASSWORD_REQUIRED') {
      pendingSession = result.session
      stage.value = 'new-password'
    }
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}

async function handleNewPassword() {
  error.value = null
  if (!newPassword.value) { error.value = 'New password is required.'; return }
  if (newPassword.value !== confirmPassword.value) { error.value = 'Passwords do not match.'; return }
  if (newPassword.value.length < 12) { error.value = 'Password must be at least 12 characters.'; return }
  loading.value = true
  try {
    await completeNewPassword(email.value, newPassword.value, pendingSession)
    emit('authenticated')
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="login-wrap">
    <div class="login-card">
      <div class="login-brand">
        <span class="logo">◈</span>
        <div>
          <h1>AId</h1>
          <p class="tagline">AI Driven disaster response planning</p>
        </div>
      </div>

      <!-- Login form -->
      <form v-if="stage === 'login'" @submit.prevent="handleLogin" class="login-form">
        <h2>Sign in</h2>
        <div class="field">
          <label>Email</label>
          <input v-model="email" type="email" autocomplete="email" placeholder="you@example.com" :disabled="loading" />
        </div>
        <div class="field">
          <label>Password</label>
          <input v-model="password" type="password" autocomplete="current-password" placeholder="••••••••••••" :disabled="loading" />
        </div>
        <p v-if="error" class="form-error">{{ error }}</p>
        <button type="submit" class="btn-primary" :disabled="loading">
          <span v-if="loading" class="spinner" /> {{ loading ? 'Signing in…' : 'Sign in' }}
        </button>
        <p class="login-note">Contact your administrator to create an account.</p>
      </form>

      <!-- New password required (first login) -->
      <form v-else @submit.prevent="handleNewPassword" class="login-form">
        <h2>Set new password</h2>
        <p class="login-note">Your administrator set a temporary password. Please choose a permanent one.</p>
        <div class="field">
          <label>New password</label>
          <input v-model="newPassword" type="password" autocomplete="new-password" placeholder="Min 12 chars, upper, lower, number, symbol" :disabled="loading" />
        </div>
        <div class="field">
          <label>Confirm password</label>
          <input v-model="confirmPassword" type="password" autocomplete="new-password" placeholder="Repeat new password" :disabled="loading" />
        </div>
        <p v-if="error" class="form-error">{{ error }}</p>
        <button type="submit" class="btn-primary" :disabled="loading">
          <span v-if="loading" class="spinner" /> {{ loading ? 'Setting password…' : 'Set password & continue' }}
        </button>
      </form>
    </div>
  </div>
</template>
