<script>
    // The main screen: savings this month, today's totals for the whole factory and a card per machine.
    /** @import { DaySummary, HistoryRow, Machine, Settings } from '../data/types.js' */
    import { onMount } from 'svelte'
    import ConnectionBanner from '../components/ConnectionBanner.svelte'
    import Icon from '../components/Icon.svelte'
    import MachineCard from '../components/MachineCard.svelte'
    import PageHeader from '../components/PageHeader.svelte'
    import { getJson } from '../data/api.js'
    import { clock } from '../data/clock.svelte.js'
    import { compareText, formatClock, formatDate, formatEnergy, formatMoney, formatNumber, isoDay } from '../data/format.js'
    import { isConnectionLost, live } from '../data/live.svelte.js'
    import { machineName } from '../data/machines.js'

    /** @type {{ machines: Machine[], isLoadingMachines: boolean }} */
    let { machines, isLoadingMachines } = $props()

    const REFRESH_TOTALS_MS = 30 * 1000
    // The month totals take a second or two to calculate and change slowly
    const REFRESH_MONTH_MS = 5 * 60 * 1000

    let now = $derived(clock.now)
    let isLost = $derived(isConnectionLost(clock.now))
    /** @type {DaySummary[]} */
    let todayRows = $state([])
    /** @type {HistoryRow[] | null} */
    let yesterdayRows = $state(null)
    /** @type {Settings | null} */
    let settings = $state(null)
    let totalsError = $state('')
    /** @type {HistoryRow[] | null} */
    let monthRows = $state(null)
    /** @type {HistoryRow[] | null} */
    let lastMonthRows = $state(null)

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

    // This month so far, and the same days of last month to compare with
    let monthStart = $derived(new Date(new Date(now).getFullYear(), new Date(now).getMonth(), 1))
    let lastMonthStart = $derived(new Date(monthStart.getFullYear(), monthStart.getMonth() - 1, 1))
    let lastMonthName = $derived(lastMonthStart.toLocaleDateString('en-GB', { month: 'long' }))

    async function loadMonth() {
        const today = new Date()
        const thisMonth = new Date(today.getFullYear(), today.getMonth(), 1)
        const lastMonth = new Date(today.getFullYear(), today.getMonth() - 1, 1)
        const daysInLastMonth = new Date(today.getFullYear(), today.getMonth(), 0).getDate()
        const lastMonthEnd = new Date(lastMonth.getFullYear(), lastMonth.getMonth(), Math.min(today.getDate(), daysInLastMonth))
        try {
            ;[monthRows, lastMonthRows] = await Promise.all([
                getJson(`/history?start=${isoDay(thisMonth)}&end=${isoDay(today)}&group=month`),
                getJson(`/history?start=${isoDay(lastMonth)}&end=${isoDay(lastMonthEnd)}&group=month`),
            ])
        } catch {
            monthRows = null
            lastMonthRows = null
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
        loadMonth()
        const refresh = setInterval(loadToday, REFRESH_TOTALS_MS)
        const refreshMonth = setInterval(loadMonth, REFRESH_MONTH_MS)
        return () => {
            clearInterval(refresh)
            clearInterval(refreshMonth)
        }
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

    /** @param {HistoryRow[] | null} rows */
    function savedIn(rows) {
        if (!rows) return null
        return {
            kwh: rows.reduce((total, row) => total + row.saved_kwh, 0),
            eur: rows.reduce((total, row) => total + row.saved_eur, 0),
            co2: rows.reduce((total, row) => total + row.saved_co2_kg, 0),
        }
    }

    let savedThisMonth = $derived(savedIn(monthRows))
    let savedLastMonth = $derived(savedIn(lastMonthRows))
    let monthComparison = $derived(
        savedThisMonth && savedLastMonth ? compareText(savedThisMonth.kwh, savedLastMonth.kwh, `in ${lastMonthName}`) : null,
    )

    /** @param {string} today */
    function savingNote(today) {
        return monthComparison ? `${today} today, ${monthComparison}` : `${today} today`
    }

    /** @param {number} kg */
    function formatKg(kg) {
        return formatNumber(kg, kg < 1 ? 2 : kg < 100 ? 1 : 0)
    }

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

    <section class="savings" aria-label="Saved this month">
        <div class="tile">
            <p class="tile-label">Costs saved this month</p>
            <p class="tile-value text-saved">
                <span class="unit">€</span> {savedThisMonth ? formatMoney(savedThisMonth.eur) : '–'}
            </p>
            <p class="tile-note">
                {settings ? savingNote(`€ ${formatMoney(totals.saved * settings.price_eur_per_kwh)}`) : 'By eco sleep and standby'}
            </p>
        </div>
        <div class="tile">
            <p class="tile-label">CO₂ saved this month</p>
            <p class="tile-value text-saved">
                {savedThisMonth ? formatKg(savedThisMonth.co2) : '–'} <span class="unit">kg</span>
            </p>
            <p class="tile-note">
                {settings ? savingNote(`${formatKg(totals.saved * settings.co2_kg_per_kwh)} kg`) : 'By eco sleep and standby'}
            </p>
        </div>
        <div class="tile">
            <p class="tile-label">Energy saved this month</p>
            <p class="tile-value text-saved">
                {savedThisMonth ? formatEnergy(savedThisMonth.kwh) : '–'} <span class="unit">kWh</span>
            </p>
            <p class="tile-note">{savingNote(`${formatEnergy(totals.saved)} kWh`)}</p>
        </div>
    </section>

    <section class="today" class:stale={isLost} aria-label="Today for the whole factory">
        <div class="stat">
            <p class="stat-label">Energy today</p>
            <p class="stat-line"><strong>{formatEnergy(totals.energy)} kWh</strong> <span class="stat-note">{comparison}</span></p>
        </div>
        <div class="stat">
            <p class="stat-label">Cost today</p>
            <p class="stat-line"><strong>€ {formatMoney(totals.cost)}</strong> <span class="stat-note">{costComparison}</span></p>
        </div>
        <div class="stat">
            <p class="stat-label">CO₂ today</p>
            <p class="stat-line"><strong>{formatKg(totals.co2)} kg</strong> <span class="stat-note">{comparison}</span></p>
        </div>
        <div class="stat">
            <p class="stat-label">Wasted today</p>
            <p class="stat-line">
                <strong class="text-wasted">{formatEnergy(totals.wasted)} kWh</strong>
                <span class="stat-note">{wastedShare === null ? 'No energy used yet' : `${wastedShare}% of all energy`}</span>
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

    .savings {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 16px;
    }

    .today {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 16px;
        padding: 12px 20px;
        border: 1px solid var(--color-border);
        border-radius: var(--radius-card);
        background: var(--color-background);
    }

    .stat {
        display: flex;
        flex-direction: column;
        gap: 2px;
        min-width: 0;
    }

    .stat-label {
        color: var(--color-text-muted);
        font-size: 13px;
        font-weight: 500;
    }

    .stat-line {
        display: flex;
        flex-wrap: wrap;
        align-items: baseline;
        column-gap: 8px;
    }

    .stat-line strong {
        font-size: 18px;
        font-weight: 600;
        font-variant-numeric: tabular-nums;
        white-space: nowrap;
    }

    .stat-note {
        color: var(--color-text-faint);
        font-size: 13px;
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

    /* Like the 1024 design: the today strip keeps only the numbers */
    @media (max-width: 1100px) {
        .stat-note {
            display: none;
        }
    }

    @media (max-width: 800px) {
        .savings {
            grid-template-columns: 1fr;
        }

        .today {
            grid-template-columns: repeat(2, minmax(0, 1fr));
        }

        .machines {
            grid-template-columns: 1fr;
        }
    }
</style>
