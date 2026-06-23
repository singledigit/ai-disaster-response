<script setup>
import { computed } from 'vue'

const props = defineProps({
  phase: { type: String, default: 'queued' },
  status: { type: String, default: 'PENDING' },
})

const STAGES = [
  { key: 'triage',     nodes: [{ label: 'Triage',      kind: 'agent' }] },
  { key: 'geocode',    nodes: [{ label: 'Geocode',      kind: 'tool'  }] },
  { key: 'intel',      nodes: [
    { label: 'Weather',     kind: 'tool'  },
    { label: 'Population',  kind: 'tool'  },
    { label: 'History',     kind: 'agent' },
  ]},
  { key: 'resources',  nodes: [
    { label: 'Resources',   kind: 'tool'  },
    { label: 'Damage Est.', kind: 'agent' },
  ]},
  { key: 'planning',   nodes: [{ label: 'Planner',      kind: 'agent' }] },
  { key: 'finalizing', nodes: [
    { label: 'Logistics',   kind: 'agent' },
    { label: 'Comms',       kind: 'agent' },
  ]},
]

const ORDER = ['queued','triage','geocode','intel','resources','planning','finalizing','done']
const ALIAS = { clarify:'triage', 'clarify-timeout':'geocode', 'triage-resumed':'geocode' }

const cur = computed(() => {
  const p = ALIAS[props.phase] ?? props.phase
  const i = ORDER.indexOf(p)
  return i === -1 ? 0 : i
})

function st(key) {
  if (props.status === 'COMPLETE') return 'done'
  if (props.status === 'FAILED')   return ORDER.indexOf(key) < cur.value ? 'done' : 'idle'
  const i = ORDER.indexOf(key)
  if (i < cur.value)  return 'done'
  if (i === cur.value) return 'active'
  return 'idle'
}
</script>

<template>
  <div class="timeline card">
    <div class="tl-bar">
      <span class="tl-title">Response pipeline</span>
      <span v-if="status==='COMPLETE'" class="tl-pill done">COMPLETE</span>
      <span v-else-if="status==='FAILED'" class="tl-pill failed">FAILED</span>
      <span v-else-if="phase!=='queued'" class="tl-pill running">RUNNING</span>
    </div>

    <div class="pipe-scroll">
      <div class="pipe">
        <template v-for="(stage, si) in STAGES" :key="stage.key">
          <!-- Stage column -->
          <div class="pipe-stage" :class="st(stage.key)">
            <div class="pipe-chips">
              <div
                v-for="n in stage.nodes" :key="n.label"
                class="pipe-chip"
                :class="[n.kind, st(stage.key)]"
              >
                <span class="chip-dot" :class="[n.kind, st(stage.key)]">
                  <span v-if="st(stage.key)==='done'">✓</span>
                  <span v-else-if="st(stage.key)==='active'" class="chip-pulse" :class="n.kind" />
                </span>
                <div class="chip-body">
                  <span class="chip-kind" :class="n.kind">{{ n.kind }}</span>
                  <span class="chip-label">{{ n.label }}</span>
                </div>
              </div>
            </div>
          </div>

          <!-- Trace between stages -->
          <div v-if="si < STAGES.length - 1" class="pipe-trace" :class="st(stage.key)">→</div>
        </template>
      </div>
    </div>
  </div>
</template>
