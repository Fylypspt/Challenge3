<script>
    // One bar per furnace zone. The dark line is the setpoint, the grey band is the allowed range.
    import { formatNumber } from '../data/format.js'

    /** @type {{ temps: number[] | null | undefined, setpoint: number | null | undefined, margin: number }} */
    let { temps, setpoint, margin } = $props()

    const SPREAD_C = 40
    const TICKS = 5

    // Without a setpoint (the ESP32 can send only temperatures) the scale is centered on the average zone
    let center = $derived(setpoint ?? (temps?.length ? temps.reduce((sum, temp) => sum + temp, 0) / temps.length : 190))
    let low = $derived(Math.round(center) - SPREAD_C)
    let high = $derived(Math.round(center) + SPREAD_C)
    let ticks = $derived(Array.from({ length: TICKS }, (_, index) => low + ((high - low) / (TICKS - 1)) * index))

    /** Place on the scale from 0 to 100%. @param {number} value */
    const percent = (value) => Math.max(0, Math.min(100, ((value - low) / (high - low)) * 100))
</script>

{#if !temps?.length}
    <p class="empty">No temperatures yet</p>
{:else}
    <div class="zones">
        {#each temps as temp, index (index)}
            {@const difference = setpoint == null ? null : temp - setpoint}
            {@const isOutside = difference !== null && Math.abs(difference) > margin}
            <div class="zone">
                <span class="name">Zone {index + 1}</span>
                <div class="graph" role="img" aria-label="Zone {index + 1}: {formatNumber(temp, 1)} °C">
                    <span class="track"></span>
                    {#if setpoint != null}
                        <span
                            class="allowed"
                            style:left="{percent(setpoint - margin)}%"
                            style:width="{percent(setpoint + margin) - percent(setpoint - margin)}%"
                        ></span>
                    {/if}
                    <span class="value" class:outside={isOutside} style:width="{percent(temp)}%"></span>
                    {#if setpoint != null}
                        <span class="setpoint" style:left="{percent(setpoint)}%"></span>
                    {/if}
                </div>
                <span class="temp" class:outside={isOutside}>{formatNumber(temp, 1)} °C</span>
                <span class="difference" class:outside={isOutside}>
                    {#if difference !== null}
                        {difference >= 0 ? '+' : '−'}{formatNumber(Math.abs(difference), 1)}
                    {/if}
                </span>
            </div>
        {/each}
        <div class="zone scale" aria-hidden="true">
            <span class="name"></span>
            <div class="ticks">
                {#each ticks as tick, index (index)}
                    <span>{formatNumber(tick)}{index === TICKS - 1 ? ' °C' : ''}</span>
                {/each}
            </div>
            <span class="temp"></span>
            <span class="difference"></span>
        </div>
    </div>
{/if}

<style>
    .zones {
        display: flex;
        flex-direction: column;
        gap: 14px;
    }

    .zone {
        display: grid;
        grid-template-columns: 70px 1fr 96px 52px;
        align-items: center;
        gap: 16px;
    }

    .name {
        font-size: 15px;
        font-weight: 600;
    }

    .graph {
        position: relative;
        height: 28px;
    }

    .graph span {
        position: absolute;
    }

    .track {
        top: 4px;
        left: 0;
        right: 0;
        height: 20px;
        border-radius: 3px;
        background: var(--color-sidebar);
    }

    .allowed {
        top: 4px;
        height: 20px;
        background: var(--color-border);
    }

    .value {
        top: 10px;
        left: 0;
        height: 8px;
        border-radius: 2px;
        background: var(--color-text-nav);
    }

    .value.outside {
        background: var(--color-danger);
    }

    .setpoint {
        top: 0;
        width: 2px;
        height: 28px;
        margin-left: -1px;
        background: var(--color-text);
    }

    .temp {
        font-size: 18px;
        font-weight: 600;
        text-align: right;
        font-variant-numeric: tabular-nums;
    }

    .difference {
        color: var(--color-text-muted);
        font-size: 14px;
        text-align: right;
        font-variant-numeric: tabular-nums;
    }

    .outside {
        color: var(--color-danger);
        font-weight: 600;
    }

    .ticks {
        display: flex;
        justify-content: space-between;
        color: var(--color-text-faint);
        font-size: 13px;
    }

    .empty {
        margin: 0;
        color: var(--color-text-muted);
    }
</style>
