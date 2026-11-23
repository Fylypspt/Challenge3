<script>
    // The main screen: today's totals for the whole factory and a card per machine.
    /** @import { DaySummary, HistoryRow, Machine, Settings } from '../data/types.js' */
    import { onMount } from 'svelte'
    import ConnectionBanner from '../components/ConnectionBanner.svelte'
    import Icon from '../components/Icon.svelte'
    import MachineCard from '../components/MachineCard.svelte'
    import PageHeader from '../components/PageHeader.svelte'
    import { getJson } from '../data/api.js'
    import { clock } from '../data/clock.svelte.js'
    import { formatClock, formatDate, formatEnergy, formatMoney, formatNumber, isoDay } from '../data/format.js'
    import { isConnectionLost, live } from '../data/live.svelte.js'
    import { machineName } from '../data/machines.js'

    /** @type {{ machines: Machine[], isLoadingMachines: boolean }} */
    let { machines, isLoadingMachines } = $props()

    const REFRESH_TOTALS_MS = 30 * 1000

    let now = $derived(clock.now)
    let isLost = $derived(isConnectionLost(clock.now))
    /** @type {DaySummary[]} */
    let todayRows = $state([])
    /** @type {HistoryRow[] | null} */
    let yesterdayRows = $state(null)
    /** @type {Settings | null} */
    let settings = $state(null)
    let totalsError = $state('')

    async function loadToday() {
        try {
            todayRows = await getJson('/today')
            totalsError = ''
        } catch {
            totalsError = "Today's totals could not be loaded, trying again in 30 seconds"
        }
    }

    async function loadYesterday() {
        const yesterday = new Date()
        yesterday.setDate(yesterday.getDate() - 1)
        const day = isoDay(yesterday)
        try {
            yesterdayRows = await getJson(`/history?start=${day}&end=${day}&group=hour`)
        } catch {
            yesterdayRows = null
        }
    }

    async function loadSettings() {
        try {
            settings = await getJson('/settings')
        } catch {
            settings = null
        }
    }

    onMount(() => {
        loadToday()
        loadYesterday()
        loadSettings()
        const refresh = setInterval(loadToday, REFRESH_TOTALS_MS)
        return () => clearInterval(refresh)
    })

    /** @param {(row: DaySummary) => number} pick */
    function sum(pick) {
        return todayRows.reduce((total, row) => total + pick(row), 0)
    }

    let totals = $derived({
        energy: sum((row) => row.energy_kwh),
        cost: sum((row) => row.cost_eur),
        co2: sum((row) => row.co2_kg),
        wasted: sum((row) => row.wasted_kwh),
        saved: sum((row) => row.saved_kwh),
    })

    // Energy yesterday up to this time of day, so the comparison is fair
    let yesterdaySoFarKwh = $derived.by(() => {
        if (!yesterdayRows) return null
        const nowDate = new Date(now)
        const hourNow = nowDate.getHours()
        const partOfHour = nowDate.getMinutes() / 60
        let total = 0
        for (const row of yesterdayRows) {
            const hour = Number(row.period.slice(11, 13))
            if (hour < hourNow) total += row.energy_kwh
            else if (hour === hourNow) total += row.energy_kwh * partOfHour
        }
        return total
    })

    let percentChange = $derived(
        yesterdaySoFarKwh ? Math.round(((totals.energy - yesterdaySoFarKwh) / yesterdaySoFarKwh) * 100) : null,
    )

    let comparison = $derived.by(() => {
        if (percentChange === null) return 'No data from yesterday'
        if (percentChange === 0) return 'The same as yesterday'
        return `${Math.abs(percentChange)}% ${percentChange < 0 ? 'less' : 'more'} than yesterday`
    })

    let costComparison = $derived.by(() => {
        if (yesterdaySoFarKwh === null || !yesterdaySoFarKwh || !settings) return 'No data from yesterday'
        const difference = (totals.energy - yesterdaySoFarKwh) * settings.price_eur_per_kwh
        if (Math.abs(difference) < 0.005) return 'The same as yesterday'
        return `€ ${formatMoney(Math.abs(difference))} ${difference < 0 ? 'less' : 'more'} than yesterday`
    })

    let wastedShare = $derived(totals.energy > 0 ? Math.round((totals.wasted / totals.energy) * 100) : null)

    let openAlerts = $derived(Object.values(live.alerts).sort((a, b) => b.id - a.id))

    /** @param {string} machineId */
    function todayFor(machineId) {
        return todayRows.find((row) => row.machine_id === machineId)
    }
</script>

<div class="page overview">
    <PageHeader title="Overview" subtitle="{formatDate(now)}, today since midnight" isLivePage />

    <ConnectionBanner />

    {#if openAlerts.length}
        {@const alert = openAlerts[0]}
        <a class="alert" href="#/alerts">
            <Icon name="warning" size={20} />
            <strong>{machineName(alert.machine_id)}: {alert.message}</strong>
            <span>since {formatClock(alert.started_at)}</span>
            {#if openAlerts.length > 1}
                <span>and {openAlerts.length - 1} more</span>
            {/if}
            <span class="spacer"></span>
            <strong>View {openAlerts.length > 1 ? 'alerts' : 'alert'}</strong>
        </a>
    {/if}

    {#if totalsError}
        <p class="error" role="alert">{totalsError}</p>
    {/if}

    <section class="tiles" class:stale={isLost} aria-label="Today for the whole factory">
        <div class="tile">
            <p class="tile-label">Energy today</p>
            <p class="tile-value">{formatEnergy(totals.energy)} <span class="unit">kWh</span></p>
            <p class="tile-note">{comparison}</p>
        </div>
        <div class="tile">
            <p class="tile-label">Cost today</p>
            <p class="tile-value"><span class="unit">€</span> {formatMoney(totals.cost)}</p>
            <p class="tile-note">{costComparison}</p>
        </div>
        <div class="tile">
            <p class="tile-label">CO₂ today</p>
            <p class="tile-value">{formatNumber(totals.co2, totals.co2 < 1 ? 2 : 1)} <span class="unit">kg</span></p>
            <p class="tile-note">{comparison}</p>
        </div>
        <div class="tile">
            <p class="tile-label">Wasted today</p>
            <p class="tile-value text-wasted">{formatEnergy(totals.wasted)} <span class="unit">kWh</span></p>
            <p class="tile-note">{wastedShare === null ? 'No energy used yet' : `${wastedShare}% of all energy`}</p>
        </div>
        <div class="tile">
            <p class="tile-label">Saved today</p>
            <p class="tile-value text-saved">{formatEnergy(totals.saved)} <span class="unit">kWh</span></p>
            <p class="tile-note">
                {settings ? `€ ${formatMoney(totals.saved * settings.price_eur_per_kwh)} saved` : 'By eco sleep and standby'}
            </p>
        </div>
    </section>

    {#if isLoadingMachines}
        <p class="tile-note">Loading machines...</p>
    {:else if machines.length === 0}
        <section class="empty">
            <h2>No machines yet</h2>
            <p>When a machine sends its first data, it shows up here.</p>
        </section>
    {:else}
        <section class="machines" class:stale={isLost} aria-label="Machines">
            {#each machines as machine (machine.machine_id)}
                <MachineCard
                    machineId={machine.machine_id}
                    machineType={machine.machine_type}
                    today={todayFor(machine.machine_id)}
                    {now}
                />
            {/each}
        </section>
    {/if}
</div>

<style>
    p {
        margin: 0;
    }

    .alert {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 12px;
        padding: 12px 16px;
        border: 1px solid var(--color-danger-border);
        border-radius: var(--radius);
        background: var(--color-danger-background);
        color: var(--color-danger);
        font-size: 14px;
        text-decoration: none;
    }

    .alert strong {
        font-size: 15px;
        font-weight: 600;
    }

    .alert .spacer {
        flex: 1;
    }

    .alert:focus-visible {
        outline: 2px solid var(--color-danger);
        outline-offset: 2px;
    }

    .error {
        color: var(--color-danger);
        font-size: 14px;
    }

    .tiles {
        display: grid;
        grid-template-columns: repeat(5, 1fr);
        gap: 16px;
    }

    .machines {
        display: grid;
        grid-template-columns: repeat(2, 1fr);
        gap: 16px;
    }

    .empty {
        padding: 40px;
        border: 1px dashed var(--color-border-input);
        border-radius: var(--radius-card);
        text-align: center;
    }

    .empty h2 {
        margin: 0 0 8px;
        font-size: 20px;
        font-weight: 600;
    }

    .empty p {
        color: var(--color-text-muted);
    }

    @media (max-width: 1100px) {
        .tiles {
            grid-template-columns: repeat(3, 1fr);
        }
    }

    @media (max-width: 800px) {
        .tiles {
            grid-template-columns: repeat(2, 1fr);
        }

        .machines {
            grid-template-columns: 1fr;
        }
    }
</style>
