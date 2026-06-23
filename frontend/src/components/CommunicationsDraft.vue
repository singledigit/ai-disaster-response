<script setup>
import { ref } from 'vue'

defineProps({
  communications: { type: Object, required: true },
})

const activeTab = ref('press')
</script>

<template>
  <div class="card comms-draft">
    <div class="plan-head">
      <span class="tag agent">communications agent</span>
      <h2>Public Communications</h2>
    </div>
    <p class="plan-overview">{{ communications.communicationsSummary }}</p>

    <div class="comms-tabs">
      <button
        v-if="communications.evacuationOrder"
        class="comms-tab"
        :class="{ active: activeTab === 'evac' }"
        @click="activeTab = 'evac'"
      >Evacuation Order</button>
      <button
        v-if="communications.shelterInPlaceNotice"
        class="comms-tab"
        :class="{ active: activeTab === 'sip' }"
        @click="activeTab = 'sip'"
      >Shelter-in-Place</button>
      <button
        class="comms-tab"
        :class="{ active: activeTab === 'press' }"
        @click="activeTab = 'press'"
      >Press Release</button>
      <button
        class="comms-tab"
        :class="{ active: activeTab === 'social' }"
        @click="activeTab = 'social'"
      >Social Media</button>
      <button
        v-if="communications.declarationRequestSummary"
        class="comms-tab"
        :class="{ active: activeTab === 'decl' }"
        @click="activeTab = 'decl'"
      >Declaration Request</button>
    </div>

    <div class="comms-body">
      <pre v-if="activeTab === 'evac' && communications.evacuationOrder" class="comms-text">{{ communications.evacuationOrder }}</pre>
      <pre v-if="activeTab === 'sip' && communications.shelterInPlaceNotice" class="comms-text">{{ communications.shelterInPlaceNotice }}</pre>
      <pre v-if="activeTab === 'press'" class="comms-text">{{ communications.pressRelease }}</pre>
      <div v-if="activeTab === 'social'" class="social-posts">
        <div class="social-post">
          <div class="social-platform">X / Twitter <span class="char-count">{{ (communications.socialMedia?.twitter || '').length }}/280</span></div>
          <p class="comms-text social-text">{{ communications.socialMedia?.twitter }}</p>
        </div>
        <div class="social-post">
          <div class="social-platform">Facebook <span class="char-count">{{ (communications.socialMedia?.facebook || '').length }}/500</span></div>
          <p class="comms-text social-text">{{ communications.socialMedia?.facebook }}</p>
        </div>
      </div>
      <pre v-if="activeTab === 'decl' && communications.declarationRequestSummary" class="comms-text">{{ communications.declarationRequestSummary }}</pre>
    </div>
  </div>
</template>
