<script setup>
import { computed } from 'vue'
import { marked } from 'marked'

marked.use({ breaks: true, gfm: true })

const props = defineProps({
  incident: { type: Object, required: true },
})

const triage = computed(() => props.incident.triage || null)
const geo = computed(() => props.incident.geo || null)
const weather = computed(() => props.incident.weather || null)
const population = computed(() => props.incident.population || null)
const history = computed(() => props.incident.history || null)
const resources = computed(() => props.incident.resources || null)
const damage = computed(() => props.incident.damage || null)

const money = (n) =>
  n == null ? '—' : '$' + Number(n).toLocaleString('en-US', { maximumFractionDigits: 0 })
const num = (n) => (n == null ? '—' : Number(n).toLocaleString('en-US'))
</script>

<template>
  <div class="intel-grid">
    <!-- Triage -->
    <div v-if="triage" class="card intel agent-card">
      <div class="intel-head"><span class="tag agent">agent</span> Triage</div>
      <div class="kv"><span>Type</span><strong class="cap">{{ triage.disasterType }}</strong></div>
      <div class="kv"><span>Severity</span><strong class="cap">{{ triage.severity }}</strong></div>
      <div class="kv"><span>Location</span><strong>{{ triage.location }}</strong></div>
      <p class="intel-note">{{ triage.summary }}</p>
    </div>

    <!-- Geo -->
    <div v-if="geo" class="card intel tool-card">
      <div class="intel-head"><span class="tag tool">tool</span> Geography</div>
      <div class="kv"><span>Place</span><strong>{{ geo.place || '—' }}</strong></div>
      <div class="kv"><span>County</span><strong>{{ geo.county || '—' }}</strong></div>
      <div class="kv"><span>State</span><strong>{{ geo.stateCode || '—' }}</strong></div>
      <p class="intel-note source">{{ geo.source }}</p>
    </div>

    <!-- Population -->
    <div v-if="population" class="card intel tool-card">
      <div class="intel-head"><span class="tag tool">tool</span> Population</div>
      <div class="kv"><span>Area pop.</span><strong>{{ num(population.basePopulation) }}</strong></div>
      <div class="kv hl"><span>Affected</span><strong>{{ num(population.affectedPopulation) }}</strong></div>
      <div v-if="population.affectedRadiusLabel" class="kv">
        <span>Impact radius</span><strong>{{ population.affectedRadiusLabel }}</strong>
      </div>
      <p class="intel-note">{{ population.notes }}</p>
      <p class="intel-note source">{{ population.source }}</p>
    </div>

    <!-- Weather -->
    <div v-if="weather" class="card intel tool-card">
      <div class="intel-head"><span class="tag tool">tool</span> Weather</div>
      <div class="kv"><span>Active alerts</span><strong>{{ weather.alertCount }}</strong></div>
      <p class="intel-note">{{ weather.summary }}</p>
      <ul v-if="weather.alerts && weather.alerts.length" class="alert-list">
        <li v-for="(a, i) in weather.alerts.slice(0, 4)" :key="i">
          <span class="sev" :class="(a.severity || '').toLowerCase()">{{ a.severity || '—' }}</span>
          {{ a.event }}
        </li>
      </ul>
      <p class="intel-note source">{{ weather.source }}</p>
    </div>

    <!-- History -->
    <div v-if="history" class="card intel agent-card wide">
      <div class="intel-head"><span class="tag agent">agent + tool</span> Historical risk</div>
      <div class="intel-note narrative markdown-body" v-html="marked.parse(history.narrative || '')" />
      <p class="intel-note source">{{ history.source }}</p>
    </div>

    <!-- Damage Estimate -->
    <div v-if="damage" class="card intel agent-card wide">
      <div class="intel-head"><span class="tag agent">agent</span> Damage Estimate</div>
      <div class="damage-cols">
        <div class="damage-stats">
          <div class="kv"><span>Structures at risk</span><strong>{{ num(damage.structuresAtRisk) }}</strong></div>
          <div class="kv"><span>Type</span><strong>{{ damage.structureDescription || '—' }}</strong></div>
          <div class="kv hl"><span>Damage range</span><strong>{{ money(damage.estimatedDamageLow) }} – {{ money(damage.estimatedDamageHigh) }}</strong></div>
          <div class="kv"><span>Displaced</span><strong>{{ num(damage.displacedPersons) }}</strong></div>
          <p class="intel-note source">Source: {{ damage.dataSource }}</p>
        </div>
        <div class="damage-notes">
          <p v-if="damage.infrastructureImpact" class="intel-note">{{ damage.infrastructureImpact }}</p>
          <p v-if="damage.notes" class="intel-note">{{ damage.notes }}</p>
        </div>
      </div>
    </div>

    <!-- Resources & cost -->
    <div v-if="resources" class="card intel tool-card wide">
      <div class="intel-head">
        <span class="tag tool">tool</span> Resources &amp; cost
        <span class="cost-badge">{{ money(resources.totalEstimatedCost) }}</span>
      </div>
      <table v-if="resources.lineItems && resources.lineItems.length" class="res-table">
        <thead>
          <tr><th>Resource</th><th>Need</th><th>Have</th><th>Procure</th><th>Cost</th></tr>
        </thead>
        <tbody>
          <tr v-for="li in resources.lineItems" :key="li.resource">
            <td>{{ li.resource }}</td>
            <td>{{ num(li.unitsNeeded) }}</td>
            <td>{{ num(li.unitsOnHand) }}</td>
            <td :class="{ gap: li.unitsToProcure > 0 }">{{ num(li.unitsToProcure) }}</td>
            <td>{{ money(li.lineCostUsd) }}</td>
          </tr>
        </tbody>
      </table>
      <p class="intel-note source">{{ resources.source }}</p>
    </div>
  </div>
</template>
