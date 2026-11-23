// One clock for the whole dashboard, it ticks every second.

export const clock = $state({ now: Date.now() })

setInterval(() => {
  clock.now = Date.now()
}, 1000)
