<script>
    // Bars of energy per hour, day or month: grey is used for production, orange on top is wasted.
    import { formatEnergy, formatNumber, niceCeiling } from '../data/format.js'

    /**
     * @type {{
     *   bars: { label: string, title: string, used: number, wasted: number }[],
     *   height?: number,
     * }}
     */
    let { bars, height = 300 } = $props()

    const MARGIN = { top: 8, right: 4, bottom: 26 }
    // About the width of one character of the 13 px axis text, to make room for the longest label
    const CHARACTER_WIDTH = 7.5
    const Y_TICKS = 7
    const MAX_LABELS = 16

    let width = $state(600)

    let top = $derived(niceCeiling(Math.max(0.001, ...bars.map((bar) => bar.used + bar.wasted)) * 1.05))
    let yTicks = $derived(Array.from({ length: Y_TICKS + 1 }, (_, index) => (top / Y_TICKS) * index))
    let yLabels = $derived(yTicks.map((tick) => `${formatNumber(tick, top < 7 ? 1 : 0)} kWh`))
    let left = $derived(Math.max(48, Math.ceil(Math.max(...yLabels.map((label) => label.length)) * CHARACTER_WIDTH) + 12))
    let plotWidth = $derived(Math.max(10, width - left - MARGIN.right))
    let plotHeight = $derived(height - MARGIN.top - MARGIN.bottom)
    let slot = $derived(plotWidth / Math.max(1, bars.length))
    let barWidth = $derived(Math.max(1, Math.min(36, slot * 0.6)))
    let labelEvery = $derived(Math.ceil(bars.length / MAX_LABELS))

    /** @param {number} value */
    const y = (value) => MARGIN.top + plotHeight - (value / top) * plotHeight
    /** @param {number} index */
    const center = (index) => left + slot * index + slot / 2
</script>

<div class="chart" bind:clientWidth={width}>
    <svg {width} {height} role="img" aria-label="Energy per period, used for production and wasted">
        {#each yTicks as tick, index (tick)}
            <line class="grid" class:base={tick === 0} x1={left} x2={left + plotWidth} y1={y(tick)} y2={y(tick)} />
            <text class="axis" x={left - 10} y={y(tick)} text-anchor="end" dominant-baseline="middle">
                {yLabels[index]}
            </text>
        {/each}

        {#each bars as bar, index (index)}
            <g>
                <title>{bar.title}: {formatEnergy(bar.used + bar.wasted)} kWh, of which {formatEnergy(bar.wasted)} kWh wasted</title>
                <rect class="used" x={center(index) - barWidth / 2} y={y(bar.used)} width={barWidth} height={Math.max(0, y(0) - y(bar.used))} />
                <rect
                    class="wasted"
                    x={center(index) - barWidth / 2}
                    y={y(bar.used + bar.wasted)}
                    width={barWidth}
                    height={Math.max(0, y(bar.used) - y(bar.used + bar.wasted))}
                />
            </g>
            {#if index % labelEvery === 0}
                <text class="axis" x={center(index)} y={height - 6} text-anchor="middle">{bar.label}</text>
            {/if}
        {/each}

        {#if bars.length === 0}
            <text class="axis" x={left + plotWidth / 2} y={MARGIN.top + plotHeight / 2} text-anchor="middle">
                No data for this period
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

    .grid {
        stroke: var(--color-divider);
    }

    .grid.base {
        stroke: var(--color-border);
    }

    .axis {
        fill: var(--color-text-faint);
        font-size: 13px;
        font-variant-numeric: tabular-nums;
    }

    .used {
        fill: var(--color-bar-running);
    }

    .wasted {
        fill: var(--color-bar-idle);
    }
</style>
