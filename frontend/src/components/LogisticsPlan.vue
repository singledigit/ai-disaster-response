<script setup>
defineProps({
  logistics: { type: Object, required: true },
})
</script>

<template>
  <div class="card logistics-plan">
    <div class="plan-head">
      <span class="tag agent">logistics agent</span>
      <h2>Operational Logistics</h2>
    </div>
    <p class="plan-overview">{{ logistics.logisticsSummary }}</p>

    <div class="logistics-grid">
      <!-- Staging Areas -->
      <div v-if="logistics.stagingAreas && logistics.stagingAreas.length" class="logistics-block">
        <h4>Staging Areas</h4>
        <div v-for="(s, i) in logistics.stagingAreas" :key="i" class="staging-item">
          <div class="staging-name">{{ s.name }} <span class="staging-type">{{ s.type }}</span></div>
          <div class="staging-purpose">{{ s.purpose }}</div>
          <div v-if="s.note" class="staging-note">{{ s.note }}</div>
        </div>
      </div>

      <!-- Coordination Sequence -->
      <div v-if="logistics.coordinationSequence && logistics.coordinationSequence.length" class="logistics-block">
        <h4>Coordination Sequence</h4>
        <ol class="coord-list">
          <li v-for="(step, i) in logistics.coordinationSequence" :key="i">{{ step }}</li>
        </ol>
      </div>
    </div>

    <!-- Access Routes -->
    <div v-if="logistics.accessRoutes" class="routes-block">
      <h4>Access Routes</h4>
      <div class="route-row"><span class="route-label">Primary</span>{{ logistics.accessRoutes.primary }}</div>
      <div v-if="logistics.accessRoutes.alternate" class="route-row"><span class="route-label">Alternate</span>{{ logistics.accessRoutes.alternate }}</div>
      <div v-if="logistics.accessRoutes.avoidZones" class="route-row avoid"><span class="route-label">Avoid</span>{{ logistics.accessRoutes.avoidZones }}</div>
    </div>

    <!-- Shelter Locations -->
    <div v-if="logistics.shelterLocations && logistics.shelterLocations.length" class="logistics-block shelters">
      <h4>Candidate Shelter Locations</h4>
      <ul>
        <li v-for="(s, i) in logistics.shelterLocations" :key="i">{{ s }}</li>
      </ul>
    </div>

    <!-- Supply Chain -->
    <div v-if="logistics.supplyChainNotes" class="supply-note">
      <span class="supply-icon">⟳</span> {{ logistics.supplyChainNotes }}
    </div>
  </div>
</template>
