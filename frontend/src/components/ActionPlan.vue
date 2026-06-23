<script setup>
defineProps({
  plan: { type: Object, required: true },
})
</script>

<template>
  <div class="card action-plan">
    <div class="plan-head">
      <span class="tag agent">planner agent</span>
      <h2>{{ plan.headline }}</h2>
    </div>
    <p class="plan-overview">{{ plan.situationOverview }}</p>

    <div class="phases">
      <div v-for="(ph, i) in plan.phases" :key="i" class="phase">
        <div class="phase-name">{{ ph.name }}</div>
        <ul>
          <li v-for="(a, j) in ph.actions" :key="j">{{ a }}</li>
        </ul>
      </div>
    </div>

    <div class="plan-cols">
      <div v-if="plan.priorityResources && plan.priorityResources.length" class="plan-block">
        <h4>Priority resources</h4>
        <ul>
          <li v-for="(r, i) in plan.priorityResources" :key="i">{{ r }}</li>
        </ul>
      </div>
      <div v-if="plan.risksAndCaveats && plan.risksAndCaveats.length" class="plan-block">
        <h4>Risks &amp; caveats</h4>
        <ul>
          <li v-for="(r, i) in plan.risksAndCaveats" :key="i">{{ r }}</li>
        </ul>
      </div>
    </div>

    <div v-if="plan.costSummary" class="cost-summary">
      <span class="cost-icon">$</span> {{ plan.costSummary }}
    </div>
  </div>
</template>
