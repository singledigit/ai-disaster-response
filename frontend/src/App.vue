<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { API_BASE_URL } from './config.js'
import { isAuthenticated, getIdToken, signOut } from './auth.js'
import { subscribe } from './appsync.js'
import LoginForm from './components/LoginForm.vue'
import Timeline from './components/Timeline.vue'
import IntelGrid from './components/IntelGrid.vue'
import ActionPlan from './components/ActionPlan.vue'
import LogisticsPlan from './components/LogisticsPlan.vue'
import CommunicationsDraft from './components/CommunicationsDraft.vue'

const EXAMPLES = [
  'We have had a tornado in downtown Fort Worth, TX',
  'Major flooding has hit Baton Rouge, Louisiana overnight',
  'A wildfire is spreading near Paradise, California',
  'A catastrophic hurricane made landfall at Miami, Florida',
]

const lightMode  = ref(localStorage.getItem('theme') === 'light')
function toggleTheme() {
  lightMode.value = !lightMode.value
  const t = lightMode.value ? 'light' : 'dark'
  document.documentElement.setAttribute('data-theme', lightMode.value ? 'light' : '')
  localStorage.setItem('theme', t)
}
onMounted(() => {
  if (lightMode.value) document.documentElement.setAttribute('data-theme', 'light')
})

const authed     = ref(isAuthenticated())
const report     = ref(EXAMPLES[0])
const incident   = ref(null)
const error      = ref(null)
const submitting = ref(false)

// Clarification state
const clarifyQuestions  = ref([])   // [{id, question}]
const clarifyCallbackId = ref(null)
const clarifyAnswers    = ref({})
const clarifySubmitting = ref(false)

let unsubscribe = null
const seenEventIds = new Set()

const status       = computed(() => incident.value?.status || 'IDLE')
const isRunning    = computed(() => ['PENDING', 'RUNNING'].includes(status.value))
const isDone       = computed(() => status.value === 'COMPLETE')
const isFailed     = computed(() => status.value === 'FAILED')
const isClarifying = computed(() => incident.value?.phase === 'clarify' && clarifyCallbackId.value)

function stopSubscription() {
  if (unsubscribe) { unsubscribe(); unsubscribe = null }
}

function handleMessage(payload) {
  if (payload.eventId) {
    if (seenEventIds.has(payload.eventId)) return
    seenEventIds.add(payload.eventId)
  }
  incident.value = { ...incident.value, ...payload }

  if (payload.phase === 'clarify' && payload.callbackId) {
    clarifyQuestions.value  = payload.questions || []
    clarifyCallbackId.value = payload.callbackId
    clarifyAnswers.value    = {}
  }

  if (payload.status === 'COMPLETE' || payload.status === 'FAILED') {
    stopSubscription()
  }
}

async function submitClarification() {
  if (!clarifyCallbackId.value) return
  clarifySubmitting.value = true
  try {
    const res = await fetch(`${API_BASE_URL}/incidents/${incident.value.incidentId}/respond`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${getIdToken()}`,
      },
      body: JSON.stringify({
        callbackId: clarifyCallbackId.value,
        answers: clarifyAnswers.value,
      }),
    })
    if (res.status === 401) { handleSignOut(); return }
    if (!res.ok) throw new Error(`Respond failed (${res.status})`)
    // Clear clarify UI — orchestrator will push next phase event shortly
    clarifyCallbackId.value = null
    clarifyQuestions.value  = []
    incident.value = { ...incident.value, phase: 'triage-resumed' }
  } catch (e) {
    error.value = e.message
  } finally {
    clarifySubmitting.value = false
  }
}

async function submit() {
  error.value = null
  incident.value = null
  seenEventIds.clear()
  stopSubscription()

  if (!report.value.trim()) { error.value = 'Please describe the incident.'; return }
  if (!API_BASE_URL)        { error.value = 'API base URL not configured.'; return }

  submitting.value = true
  try {
    // Client generates incidentId — subscribe BEFORE posting so no events are missed
    const incidentId = crypto.randomUUID()
    incident.value   = { incidentId, status: 'PENDING', phase: 'queued' }

    unsubscribe = subscribe(`incidents/${incidentId}`, handleMessage)

    // POST directly to API Gateway → durable orchestrator (async, no intake Lambda)
    const res = await fetch(`${API_BASE_URL}/incidents`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${getIdToken()}`,
        // Pass incidentId so API Gateway can set DurableExecutionName header
        'x-incident-id': `incident-${incidentId}`,
      },
      body: JSON.stringify({ incidentId, report: report.value.trim() }),
    })

    if (res.status === 401) { handleSignOut(); return }
    if (!res.ok) throw new Error(`Intake failed (${res.status})`)

  } catch (e) {
    error.value = e.message
    stopSubscription()
    incident.value = null
  } finally {
    submitting.value = false
  }
}

function clearIncident() {
  stopSubscription()
  incident.value          = null
  error.value             = null
  clarifyQuestions.value  = []
  clarifyCallbackId.value = null
  clarifyAnswers.value    = {}
  seenEventIds.clear()
}

function handleSignOut() {
  stopSubscription()
  signOut()
  authed.value   = false
  incident.value = null
}

onUnmounted(stopSubscription)
</script>

<template>
  <div class="app">
    <LoginForm v-if="!authed" @authenticated="authed = true" />

    <template v-else>
      <header class="hero">
        <div class="hero-inner">
          <div class="brand">
            <span class="logo">◈</span>
            <div>
              <h1>AId</h1>
              <p class="tagline">AI Driven disaster response planning</p>
            </div>
          </div>
          <div class="hero-right">
            <div class="arch-note">
              <span class="pill pill-agent">Agent</span>
              <span class="pill pill-tool">Tool</span>
            </div>
            <button class="btn-theme" @click="toggleTheme" :title="lightMode ? 'Switch to dark mode' : 'Switch to light mode'">
              {{ lightMode ? '🌙' : '☀️' }}
            </button>
            <button class="btn-signout" @click="handleSignOut">Sign out</button>
          </div>
        </div>
      </header>

      <main class="container">
        <section class="intake card">
          <label class="field-label">Incident report</label>
          <textarea
            v-model="report"
            rows="3"
            placeholder="Describe the disaster, e.g. 'We have had a tornado in downtown Fort Worth, TX'"
            :disabled="isRunning"
          />
          <div class="examples">
            <button
              v-for="ex in EXAMPLES"
              :key="ex"
              class="chip"
              :disabled="isRunning"
              @click="report = ex"
            >{{ ex }}</button>
          </div>
          <div class="actions">
            <button class="btn-primary" :disabled="submitting || isRunning" @click="submit">
              <span v-if="isRunning" class="spinner" />
              {{ isRunning ? 'Planning response…' : 'Generate Action Plan' }}
            </button>
            <button v-if="isDone || isFailed" class="btn-secondary" @click="clearIncident">
              New Incident
            </button>
            <span v-if="incident?.incidentId" class="incident-id">
              incident {{ incident.incidentId.slice(0, 8) }}
            </span>
          </div>
          <p v-if="error" class="error">{{ error }}</p>
        </section>

        <!-- Clarification form — shown when triage needs more info -->
        <section v-if="isClarifying" class="card clarify">
          <div class="clarify-head">
            <span class="tag agent">triage</span>
            <strong>A few quick questions before we proceed</strong>
          </div>
          <div v-for="q in clarifyQuestions" :key="q.id" class="clarify-field">
            <label :for="'clarify-' + q.id">{{ q.question }}</label>
            <input
              :id="'clarify-' + q.id"
              v-model="clarifyAnswers[q.id]"
              type="text"
              :placeholder="q.id === 'location' ? 'e.g. downtown Los Angeles, CA' : ''"
            />
          </div>
          <button
            class="btn-primary"
            :disabled="clarifySubmitting"
            @click="submitClarification"
          >
            <span v-if="clarifySubmitting" class="spinner" />
            {{ clarifySubmitting ? 'Sending…' : 'Continue' }}
          </button>
          <p class="intel-note muted">You have ~10 minutes to respond before the workflow proceeds with best-effort triage.</p>
        </section>

        <section v-if="incident && incident.status !== 'PENDING'" class="results">
          <Timeline :phase="incident.phase" :status="status" />
          <IntelGrid :incident="incident" />
          <ActionPlan v-if="incident.plan" :plan="incident.plan" />
          <LogisticsPlan v-if="incident.logistics" :logistics="incident.logistics" />
          <CommunicationsDraft v-if="incident.communications" :communications="incident.communications" />
          <div v-if="isFailed" class="card failed">
            <h3>Orchestration failed</h3>
            <pre>{{ incident.errorInfo }}</pre>
            <p class="muted">The workflow recorded the failure point and stopped safely.</p>
          </div>
        </section>

        <footer class="footer">
          <p>
            Real data: Census geocoding · NWS weather alerts · Census ACS population · OpenFEMA history.
            Mock data: resource ratios, inventory &amp; unit costs.
          </p>
        </footer>
      </main>
    </template>
  </div>
</template>
