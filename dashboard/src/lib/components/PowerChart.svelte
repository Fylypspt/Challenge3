<script>
    // Power over the last minutes, with colored bands where the machine was idle or asleep.
    import { formatClock, formatNumber, niceCeiling } from '../data/format.js'
    import { stateInfo } from '../data/machines.js'

    /**
     * @type {{
     *   points: { time: number, power: number, state: string }[],
     *   now: number,
     *   windowMs?: number,
     *   height?: number,
     * }}
     */
    let { points, now, windowMs = 10 * 60 * 1000, height = 260 } = $props()

    const MARGIN = { top: 8, right: 8, bottom: 26, left: 62 }
    const Y_TICKS = 5
    const X_TICKS = 6

    let width = $state(600)

    let start = $derived(now - windowMs)
    let visible = $derived(points.filter((point) => point.time >= start))
    let plotWidth = $derived(Math.max(10, width - MARGIN.left - MARGIN.right))
    let plotHeight = $derived(height - MARGIN.top - MARGIN.bottom)
    let top = $derived(niceCeiling(Math.max(1, ...visible.map((point) => point.power)) * 1.1))

    /** @param {number} time */
    const x = (time) => MARGIN.left + Math.max(0, Math.min(1, (time - start) / windowMs)) * plotWidth
    /** @param {number} power */
    const y = (power) => MARGIN.top + plotHeight - (power / top) * plotHeight

    let line = $derived(
        visible.map((point, index) => `${index === 0 ? 'M' : 'L'}${x(point.time).toFixed(1)},${y(point.power).toFixed(1)}`).join(' '),
    )

    // One band for every stretch where the machine was idle or asleep
    let bands = $derived.by(() => {
        /** @type {{ kind: string, from: number, to: number }[]} */
        const result = []
        visible.forEach((point, index) => {
            const kind = stateInfo(point.state).kind
            if (kind !== 'idle' && kind !== 'sleep') return
            const to = visible[index + 1]?.time ?? now
            const last = result.at(-1)
            if (last && last.kind === kind && last.to >= point.time - 1500) {
                last.to = to
            } else {
                result.push({ kind, from: point.time, to })
            }
        })
        return result
    })

    let yTicks = $derived(Array.from({ length: Y_TICKS + 1 }, (_, index) => (top / Y_TICKS) * index))
    let xTicks = $derived(Array.from({ length: X_TICKS }, (_, index) => start + (windowMs / (X_TICKS - 1)) * index))
</script>

<div class="chart" bind:clientWidth={width}>
    <svg {width} {height} role="img" aria-label="Power in the last {Math.round(windowMs / 60000)} minutes">
        {#each bands as band, index (index)}
            <rect
                class="band {band.kind}"
                x={x(band.from)}
                y={MARGIN.top}
                width={Math.max(1, x(band.to) - x(band.from))}
                height={plotHeight}
            />
        {/each}

        {#each yTicks as tick (tick)}
            <line class="grid" class:base={tick === 0} x1={MARGIN.left} x2={MARGIN.left + plotWidth} y1={y(tick)} y2={y(tick)} />
            <text class="axis" x={MARGIN.left - 10} y={y(tick)} text-anchor="end" dominant-baseline="middle">
                {formatNumber(tick)} W
            </text>
        {/each}

        {#each xTicks as tick, index (index)}
            <text
                class="axis"
                x={x(tick)}
                y={height - 6}
                text-anchor={index === 0 ? 'start' : index === X_TICKS - 1 ? 'end' : 'middle'}
            >
                {formatClock(tick)}
            </text>
        {/each}

        {#if visible.length > 1}
            <path class="line" d={line} />
        {:else}
            <text class="axis" x={MARGIN.left + plotWidth / 2} y={MARGIN.top + plotHeight / 2} text-anchor="middle">
                Waiting for data...
            </text>
        {/if}
    </svg>
</div>

<style>
    .chart {
        width: 100%;
    }

    svg {
        display: block;
    }

    .band.idle {
        fill: rgb(196 122 22 / 0.18);
    }

    .band.sleep {
        fill: rgb(91 143 203 / 0.18);
    }

    .grid {
        stroke: var(--color-divider);
        stroke-width: 1;
    }

    .grid.base {
        stroke: var(--color-border);
    }

    .axis {
        fill: var(--color-text-faint);
        font-size: 13px;
        font-variant-numeric: tabular-nums;
    }

    .line {
        fill: none;
        stroke: var(--color-text-nav);
        stroke-width: 2;
        stroke-linejoin: round;
    }
</style>
