<script>
    // One machine on the overview: state, power now, the last 10 minutes and today's numbers.
    /** @import { DaySummary } from '../data/types.js' */
    import { onMount, untrack } from 'svelte'
    import Icon from './Icon.svelte'
    import MachineState from './MachineState.svelte'
    import Sparkline from './Sparkline.svelte'
    import StateBar from './StateBar.svelte'
    import { getJson } from '../data/api.js'
    import { formatEnergy, formatMoney, formatPower } from '../data/format.js'
    import { live } from '../data/live.svelte.js'
    import { aiAdviceOf, machineName, stateInfo, stateMessage, stateOf } from '../data/machines.js'

    /**
     * @type {{
     *   machineId: string,
     *   machineType: string,
     *   today: DaySummary | undefined,
     *   now: number,
     * }}
     */
    let { machineId, machineType, today, now } = $props()

    const WINDOW_MS = 10 * 60 * 1000

    /** @type {{ time: number, power: number }[]} */
    let points = $state([])
    /** @type {number | null} */
    let firstSeenSince = $state(null)
    let isAtLeast = $state(false)

    let status = $derived(live.statuses[machineId])
    let state = $derived(stateOf(status))
    let kind = $derived(stateInfo(state).kind)
    let since = $derived(live.stateSince[machineId] ?? firstSeenSince)
    let seconds = $derived(since === null ? null : (now - since) / 1000)
    let message = $derived(stateMessage(state, seconds, isAtLeast && !live.stateSince[machineId]))
    let advice = $derived(aiAdviceOf(status))

    onMount(async () => {
        try {
            /** @type {{ ts: string, state: string, power_w: number }[]} */
            const readings = await getJson(`/machines/${machineId}/recent?minutes=10`)
            const fromDatabase = readings.map((reading) => ({ time: Date.parse(reading.ts), power: reading.power_w }))
            const lastTime = fromDatabase.at(-1)?.time ?? 0
            points = [...fromDatabase, ...points.filter((point) => point.time > lastTime)]
            findStateStart(readings)
        } catch {
            // The line fills up from the live data instead
        }
    })

    /** Looks back to see since when the machine is in its current state. @param {{ ts: string, state: string }[]} readings */
    function findStateStart(readings) {
        const last = readings.at(-1)
        if (!last) return
        let index = readings.length - 1
        while (index > 0 && readings[index - 1].state === last.state) index--
        firstSeenSince = Date.parse(readings[index].ts)
        isAtLeast = index === 0
    }

    // Adds every new live reading to the line
    $effect(() => {
        const time = status?.ts ? Date.parse(status.ts) : null
        const power = status?.power_w
        if (time === null || power == null) return
        untrack(() => {
            if (points.length && (points.at(-1)?.time ?? 0) >= time) return
            points = [...points.filter((point) => point.time > time - WINDOW_MS), { time, power }]
        })
    })
</script>

<article class="card">
    <header>
        <Icon name={machineType === 'furnace' ? 'furnace' : machineType === 'hydraulic_press' ? 'settings' : machineType === 'water_pump' ? 'power' : 'conveyor'} />
        <h2>{machineName(machineId)}</h2>
        <MachineState {state} />
    </header>

    <div class="power">
        <div>
            <p class="label">Power now</p>
            <p class="big-number">
                {state === 'offline' ? '–' : formatPower(status?.power_w)}
                <span class="unit">W</span>
            </p>
        </div>
        <div class="sparkline">
            <Sparkline {points} {now} windowMs={WINDOW_MS} />
            <p class="small">last 10 min</p>
        </div>
    </div>

    <div class="status-line">
        <p class="message {kind}">{message}</p>
        {#if advice?.is_advised}
            <span class="advised"><Icon name="ai" size={14} />Sleep advised</span>
        {/if}
    </div>

    <dl class="today">
        <div>
            <dt>Energy today</dt>
            <dd>{formatEnergy(today?.energy_kwh)} kWh</dd>
        </div>
        <div>
            <dt>Cost today</dt>
            <dd>€ {formatMoney(today?.cost_eur)}</dd>
        </div>
        <div>
            <dt>Wasted today</dt>
            <dd class="wasted">{formatEnergy(today?.wasted_kwh)} kWh</dd>
        </div>
        <div>
            <dt>Saved today</dt>
            <dd class="saved">{formatEnergy(today?.saved_kwh)} kWh</dd>
        </div>
    </dl>

    <div class="states">
        <p class="label">Time in each state today</p>
        <StateBar timeInState={today?.time_in_state_s} />
    </div>

    <a class="button" href="#/machines/{machineId}">Open {machineName(machineId)}</a>
</article>

<style>
    .card {
        display: flex;
        flex-direction: column;
        gap: 12px;
        min-width: 0;
        padding: 20px;
        border: 1px solid var(--color-border);
        border-radius: var(--radius-card);
        background: var(--color-background);
    }

    header {
        display: flex;
        align-items: center;
        gap: 12px;
        color: var(--color-text-nav);
    }

    h2 {
        flex: 1;
        margin: 0;
        color: var(--color-text);
        font-size: 20px;
        font-weight: 600;
    }

    p {
        margin: 0;
    }

    .power {
        display: flex;
        align-items: flex-end;
        justify-content: space-between;
        gap: 16px;
    }

    .label {
        color: var(--color-text-muted);
        font-size: 13px;
        font-weight: 500;
    }

    .big-number {
        font-size: 40px;
        font-weight: 600;
        font-variant-numeric: tabular-nums;
    }

    .unit {
        color: var(--color-text-muted);
        font-size: 18px;
        font-weight: 500;
    }

    .sparkline {
        display: flex;
        flex-direction: column;
        gap: 4px;
    }

    .small {
        color: var(--color-text-faint);
        font-size: 13px;
    }

    .message {
        color: var(--color-text-muted);
        font-size: 14px;
        font-weight: 500;
    }

    .status-line {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 8px 12px;
    }

    .advised {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 4px 10px;
        border-radius: 4px;
        background: var(--color-state-sleep-background);
        color: var(--color-state-sleep-text);
        font-size: 14px;
        font-weight: 600;
    }

    .message.idle {
        color: var(--color-wasted);
    }

    .message.sleep {
        color: var(--color-state-sleep-text);
    }

    .message.estop {
        color: var(--color-danger);
    }

    .today {
        display: grid;
        grid-template-columns: repeat(4, 1fr);
        gap: 12px;
        margin: 0;
        padding-top: 16px;
        border-top: 1px solid var(--color-divider);
    }

    dt {
        color: var(--color-text-muted);
        font-size: 13px;
    }

    dd {
        margin: 2px 0 0;
        font-size: 18px;
        font-weight: 600;
        font-variant-numeric: tabular-nums;
    }

    .wasted {
        color: var(--color-wasted);
    }

    .saved {
        color: var(--color-saved);
    }

    .states {
        display: flex;
        flex-direction: column;
        gap: 8px;
    }

    .button {
        display: flex;
        align-items: center;
        justify-content: center;
        height: var(--height-button);
        margin-top: auto;
        border: 1px solid var(--color-border-input);
        border-radius: var(--radius);
        color: var(--color-text);
        font-size: 17px;
        font-weight: 600;
        text-decoration: none;
    }

    .button:hover {
        background: var(--color-sidebar);
    }

    .button:focus-visible {
        outline: 2px solid var(--color-primary);
        outline-offset: 2px;
    }

    @media (max-width: 1100px) {
        .today {
            grid-template-columns: repeat(2, 1fr);
        }
    }
</style>
