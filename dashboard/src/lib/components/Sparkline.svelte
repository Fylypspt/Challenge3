<script>
    // A small line of the power in the last minutes. Higher line = more power.

    /** @type {{ points: { time: number, power: number }[], now: number, windowMs?: number }} */
    let { points, now, windowMs = 10 * 60 * 1000 } = $props()

    const WIDTH = 170
    const HEIGHT = 40
    const PADDING = 2

    let path = $derived.by(() => {
        const start = now - windowMs
        const visible = points.filter((point) => point.time >= start)
        if (visible.length < 2) return ''
        const highest = Math.max(1, ...visible.map((point) => point.power))
        return visible
            .map((point, index) => {
                const x = Math.min(WIDTH, ((point.time - start) / windowMs) * WIDTH)
                const y = HEIGHT - PADDING - (point.power / highest) * (HEIGHT - 2 * PADDING)
                return `${index === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`
            })
            .join(' ')
    })
</script>

<svg width={WIDTH} height={HEIGHT} viewBox="0 0 {WIDTH} {HEIGHT}" role="img" aria-label="Power in the last 10 minutes">
    {#if path}
        <path d={path} />
    {:else}
        <text x={WIDTH / 2} y={HEIGHT / 2} text-anchor="middle" dominant-baseline="middle">No data yet</text>
    {/if}
</svg>

<style>
    svg {
        display: block;
        overflow: visible;
    }

    path {
        fill: none;
        stroke: var(--color-text-nav);
        stroke-width: 1.5;
        stroke-linejoin: round;
    }

    text {
        fill: var(--color-text-faint);
        font-size: 12px;
    }
</style>
