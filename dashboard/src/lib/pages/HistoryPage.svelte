<script>
    // Energy over time, per hour, day or month, with export to CSV (Figma 07).
    /** @import { HistoryRow, Machine, Savings, Settings } from '../data/types.js' */
    import { onMount } from 'svelte'
    import BarChart from '../components/BarChart.svelte'
    import PageHeader from '../components/PageHeader.svelte'
    import Segmented from '../components/Segmented.svelte'
    import { getJson } from '../data/api.js'
    import { compareText, formatEnergy, formatMoney, formatNumber, isoDay, startOfDay } from '../data/format.js'
    import { machineName } from '../data/machines.js'

    /** @type {{ machines: Machine[] }} */
    let { machines } = $props()

    const LOCALE = 'en-GB'
    const MAX_HOUR_BARS = 24 * 31

    let group = $state('day')
    let period = $state('month')
    let machineFilter = $state('all')
    let customStart = $state(isoDay(startOfDay(6)))
    let customEnd = $state(isoDay(new Date()))

    let rows = $state(/** @type {HistoryRow[]} */ ([]))
    let previousRows = $state(/** @type {HistoryRow[] | null} */ (null))
    let savings = $state(/** @type {Savings[]} */ ([]))
    let settings = $state(/** @type {Settings | null} */ (null))
    let isLoading = $state(true)
    let loadError = $state('')
    let requestNumber = 0

    let range = $derived.by(() => {
        const today = startOfDay(0)
        switch (period) {
            case 'today':
                return { start: today, end: today }
            case 'week':
                return { start: startOfDay(6), end: today }
            case 'last30':
                return { start: startOfDay(29), end: today }
            case 'year':
                return { start: new Date(today.getFullYear(), 0, 1), end: today }
            case 'custom': {
                const start = new Date(`${customStart}T00:00`)
                const end = new Date(`${customEnd}T00:00`)
                return end < start ? { start: end, end: start } : { start, end }
            }
            default:
                return { start: new Date(today.getFullYear(), today.getMonth(), 1), end: today }
        }
    })

    // The period before, to compare the savings with: the same days of last month or last year,
    // otherwise the same number of days just before
    let previousRange = $derived.by(() => {
        const { start, end } = range
        if (period === 'month') {
            const first = new Date(start.getFullYear(), start.getMonth() - 1, 1)
            const daysInMonth = new Date(start.getFullYear(), start.getMonth(), 0).getDate()
            return { start: first, end: new Date(first.getFullYear(), first.getMonth(), Math.min(end.getDate(), daysInMonth)) }
        }
        if (period === 'year') {
            return {
                start: new Date(start.getFullYear() - 1, start.getMonth(), start.getDate()),
                end: new Date(end.getFullYear() - 1, end.getMonth(), end.getDate()),
            }
        }
        const days = Math.round((end.getTime() - start.getTime()) / 86400000) + 1
        const previousEnd = new Date(start.getFullYear(), start.getMonth(), start.getDate() - 1)
        return { start: new Date(previousEnd.getFullYear(), previousEnd.getMonth(), previousEnd.getDate() - days + 1), end: previousEnd }
    })

    let machineQuery = $derived(machineFilter === 'all' ? '' : `&machine_id=${encodeURIComponent(machineFilter)}`)

    let query = $derived(
        `start=${isoDay(range.start)}&end=${isoDay(range.end)}&group=${group}` +
            (machineFilter === 'all' ? '' : `&machine_id=${encodeURIComponent(machineFilter)}`),
    )

    async function loadHistory() {
        const thisRequest = ++requestNumber
        isLoading = true
        try {
            const previousQuery = `start=${isoDay(previousRange.start)}&end=${isoDay(previousRange.end)}&group=month${machineQuery}`
            const [result, previous] = await Promise.all([
                getJson(`/history?${query}`),
                getJson(`/history?${previousQuery}`).catch(() => null),
            ])
            if (thisRequest !== requestNumber) return
            rows = result
            previousRows = previous
            loadError = ''
        } catch (error) {
            if (thisRequest !== requestNumber) return
            rows = []
            previousRows = null
            loadError = error instanceof Error ? error.message : 'The history could not be loaded'
        }
        isLoading = false
    }

    $effect(() => {
        query
        loadHistory()
    })

    onMount(async () => {
        try {
            ;[savings, settings] = await Promise.all([getJson('/savings'), getJson('/settings')])
        } catch {
            savings = []
        }
    })

    // Every hour, day or month in the range, also the empty ones, so gaps show in the chart
    let periodKeys = $derived.by(() => {
        /** @type {{ key: string, label: string, title: string }[]} */
        const keys = []
        const cursor = new Date(range.start)
        const last = new Date(range.end)
        if (group === 'month') {
            cursor.setDate(1)
            while (cursor <= last) {
                const key = isoDay(cursor).slice(0, 7)
                keys.push({
                    key,
                    label: cursor.toLocaleDateString(LOCALE, { month: 'short' }),
                    title: cursor.toLocaleDateString(LOCALE, { month: 'long', year: 'numeric' }),
                })
                cursor.setMonth(cursor.getMonth() + 1)
            }
        } else if (group === 'day') {
            while (cursor <= last) {
                keys.push({
                    key: isoDay(cursor),
                    label: String(cursor.getDate()),
                    title: cursor.toLocaleDateString(LOCALE, { weekday: 'short', day: 'numeric', month: 'short' }),
                })
                cursor.setDate(cursor.getDate() + 1)
            }
        } else {
            last.setDate(last.getDate() + 1)
            while (cursor < last && keys.length < MAX_HOUR_BARS) {
                const hour = String(cursor.getHours()).padStart(2, '0')
                keys.push({ key: `${isoDay(cursor)} ${hour}:00`, label: hour, title: `${isoDay(cursor)} ${hour}:00` })
                cursor.setHours(cursor.getHours() + 1)
            }
        }
        return keys
    })

    let bars = $derived.by(() => {
        /** @type {Record<string, { energy: number, wasted: number }>} */
        const byPeriod = {}
        for (const row of rows) {
            const totals = (byPeriod[row.period] ??= { energy: 0, wasted: 0 })
            totals.energy += row.energy_kwh
            totals.wasted += row.wasted_kwh
        }
        return periodKeys.map(({ key, label, title }) => {
            const totals = byPeriod[key] ?? { energy: 0, wasted: 0 }
            return { label, title, used: Math.max(0, totals.energy - totals.wasted), wasted: totals.wasted }
        })
    })

    let totals = $derived({
        energy: rows.reduce((sum, row) => sum + row.energy_kwh, 0),
        cost: rows.reduce((sum, row) => sum + row.cost_eur, 0),
        co2: rows.reduce((sum, row) => sum + row.co2_kg, 0),
        wasted: rows.reduce((sum, row) => sum + row.wasted_kwh, 0),
        savedKwh: rows.reduce((sum, row) => sum + row.saved_kwh, 0),
        savedEur: rows.reduce((sum, row) => sum + row.saved_eur, 0),
        savedCo2: rows.reduce((sum, row) => sum + row.saved_co2_kg, 0),
    })

    /** @param {{ start: Date, end: Date }} dates */
    function labelFor({ start, end }) {
        const endText = end.toLocaleDateString(LOCALE, { day: 'numeric', month: 'long' })
        if (start.getTime() === end.getTime()) return endText
        if (start.getMonth() === end.getMonth() && start.getFullYear() === end.getFullYear()) {
            return `${start.getDate()} to ${endText}`
        }
        return `${start.toLocaleDateString(LOCALE, { day: 'numeric', month: 'short' })} to ${end.toLocaleDateString(LOCALE, { day: 'numeric', month: 'short' })}`
    }

    let rangeLabel = $derived(labelFor(range))

    let savedComparison = $derived(
        previousRows
            ? compareText(
                  totals.savedKwh,
                  previousRows.reduce((sum, row) => sum + row.saved_kwh, 0),
                  labelFor(previousRange),
              )
            : null,
    )

    let chosenSavings = $derived(savings.filter((item) => machineFilter === 'all' || item.machine_id === machineFilter))
    let savingsPerYear = $derived(
        chosenSavings.some((item) => item.savings_eur_per_year !== null)
            ? chosenSavings.reduce((sum, item) => sum + (item.savings_eur_per_year ?? 0), 0)
            : null,
    )
    let savedPerDay = $derived(chosenSavings.reduce((sum, item) => sum + (item.saved_kwh_per_day ?? 0), 0))
    let co2SavedPerYear = $derived(settings ? savedPerDay * 365 * settings.co2_kg_per_kwh : null)

    let mostWaste = $derived.by(() => {
        /** @type {Record<string, number>} */
        const wasted = {}
        for (const row of rows) wasted[row.machine_id] = (wasted[row.machine_id] ?? 0) + row.wasted_kwh
        const highest = Math.max(0.0001, ...Object.values(wasted))
        return Object.entries(wasted)
            .sort((a, b) => b[1] - a[1])
            .map(([machineId, kwh]) => {
                const type = machines.find((machine) => machine.machine_id === machineId)?.machine_type
                return {
                    machineId,
                    label: `${machineName(machineId)}, ${type === 'furnace' ? 'hot idle' : 'idle'}`,
                    kwh,
                    percent: (kwh / highest) * 100,
                }
            })
    })

    let chartTitle = $derived(`Energy per ${group}`)
</script>

<div class="page">
    <PageHeader title="History">
        {#snippet actions()}
            <a class="button" href="/history.csv?{query}" download>Export CSV</a>
        {/snippet}
    </PageHeader>

    <div class="filters">
        <Segmented
            label="Group by"
            bind:value={group}
            options={[
                { value: 'hour', label: 'Per hour' },
                { value: 'day', label: 'Per day' },
                { value: 'month', label: 'Per month' },
            ]}
        />
        <label class="visually-hidden" for="history-period">Period</label>
        <select id="history-period" class="select" bind:value={period}>
            <option value="today">Today</option>
            <option value="week">Last 7 days</option>
            <option value="month">This month</option>
            <option value="last30">Last 30 days</option>
            <option value="year">This year</option>
            <option value="custom">Choose dates</option>
        </select>
        {#if period === 'custom'}
            <label class="date">From <input class="input" type="date" bind:value={customStart} max={customEnd} /></label>
            <label class="date">to <input class="input" type="date" bind:value={customEnd} min={customStart} /></label>
        {/if}
        <label class="visually-hidden" for="history-machine">Machine</label>
        <select id="history-machine" class="select" bind:value={machineFilter}>
            <option value="all">All machines</option>
            {#each machines as machine (machine.machine_id)}
                <option value={machine.machine_id}>{machineName(machine.machine_id)}</option>
            {/each}
        </select>
    </div>

    {#if loadError}
        <p class="text-danger" role="alert">{loadError}</p>
    {/if}

    <section class="tiles" class:stale={isLoading} aria-label="Totals for {rangeLabel}">
        <div class="tile">
            <p class="tile-label">Costs saved</p>
            <p class="tile-value text-saved"><span class="unit">€</span> {formatMoney(totals.savedEur)}</p>
            <p class="tile-note">{savedComparison ?? rangeLabel}</p>
        </div>
        <div class="tile">
            <p class="tile-label">CO₂ saved</p>
            <p class="tile-value text-saved">
                {formatNumber(totals.savedCo2, totals.savedCo2 < 1 ? 2 : totals.savedCo2 < 100 ? 1 : 0)} <span class="unit">kg</span>
            </p>
            <p class="tile-note">{settings ? `${formatNumber(settings.co2_kg_per_kwh, 2)} kg per kWh saved` : ''}</p>
        </div>
        <div class="tile">
            <p class="tile-label">Energy saved</p>
            <p class="tile-value text-saved">{formatEnergy(totals.savedKwh)} <span class="unit">kWh</span></p>
            <p class="tile-note">Eco sleep and standby</p>
        </div>
        <div class="tile">
            <p class="tile-label">Wasted</p>
            <p class="tile-value text-wasted">{formatEnergy(totals.wasted)} <span class="unit">kWh</span></p>
            <p class="tile-note">
                {totals.energy > 0 ? `${Math.round((totals.wasted / totals.energy) * 100)}% of all energy` : 'No energy used'}
            </p>
        </div>
    </section>

    <div class="body">
        <section class="panel" class:stale={isLoading}>
            <div class="panel-header">
                <h2 class="panel-title chart-title">{chartTitle}</h2>
                <span class="used-total">{formatEnergy(totals.energy)} kWh used, € {formatMoney(totals.cost)}</span>
                <span class="legend"><span class="key used"></span>Used for production</span>
                <span class="legend"><span class="key wasted"></span>Wasted</span>
            </div>
            <BarChart {bars} />
        </section>

        <div class="right">
            <section class="panel">
                <h2 class="panel-title">Expected savings per year</h2>
                {#if savingsPerYear === null}
                    <p class="note">Not enough data yet. This needs at least one full day of data.</p>
                {:else}
                    <p class="big text-saved"><span class="unit">€</span> {formatNumber(savingsPerYear)}</p>
                    <p class="note">
                        {formatEnergy(savedPerDay)} kWh saved on an average day × 365 days{settings
                            ? ` × € ${formatMoney(settings.price_eur_per_kwh)}`
                            : ''}
                    </p>
                    {#if co2SavedPerYear !== null && settings}
                        <p class="co2-saved">
                            <span class="co2-value text-saved">{formatNumber(co2SavedPerYear, co2SavedPerYear < 10 ? 1 : 0)} kg</span>
                            CO₂ less per year
                        </p>
                        <p class="note">
                            {formatEnergy(savedPerDay * 365)} kWh per year × {formatNumber(settings.co2_kg_per_kwh, 2)} kg per kWh
                        </p>
                    {/if}
                {/if}
            </section>

            <section class="panel">
                <h2 class="panel-title">Most waste</h2>
                {#each mostWaste as item (item.machineId)}
                    <div class="waste">
                        <div class="waste-row">
                            <span>{item.label}</span>
                            <strong class="text-wasted">{formatEnergy(item.kwh)} kWh</strong>
                        </div>
                        <div class="waste-bar"><span style:width="{item.percent}%"></span></div>
                    </div>
                {:else}
                    <p class="note">No waste in this period</p>
                {/each}
            </section>
        </div>
    </div>
</div>

<style>
    p {
        margin: 0;
    }

    /* The used total sits right after the title, the legend stays on the right */
    .chart-title {
        flex: none;
    }

    .used-total {
        margin-right: auto;
        color: var(--color-text-faint);
        font-size: 13px;
        font-variant-numeric: tabular-nums;
    }

    .date {
        display: flex;
        align-items: center;
        gap: 8px;
        color: var(--color-text-muted);
        font-size: 14px;
    }

    .date .input {
        height: 48px;
        font-size: 15px;
    }

    .tiles {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 16px;
    }

    .body {
        display: grid;
        grid-template-columns: minmax(0, 1fr) 300px;
        gap: 16px;
        align-items: start;
    }

    .right {
        display: flex;
        flex-direction: column;
        gap: 16px;
    }

    .legend {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        color: var(--color-text-muted);
        font-size: 13px;
    }

    .key {
        width: 12px;
        height: 12px;
        border-radius: 2px;
    }

    .key.used {
        background: var(--color-bar-running);
    }

    .key.wasted {
        background: var(--color-bar-idle);
    }

    .big {
        font-size: 32px;
        font-weight: 600;
    }

    .co2-saved {
        color: var(--color-text-muted);
        font-size: 14px;
    }

    .co2-value {
        font-size: 20px;
        font-weight: 600;
    }

    .note {
        color: var(--color-text-muted);
        font-size: 13px;
        line-height: 1.4;
    }

    .waste {
        display: flex;
        flex-direction: column;
        gap: 6px;
    }

    .waste-row {
        display: flex;
        justify-content: space-between;
        gap: 12px;
        font-size: 14px;
    }

    .waste-bar {
        height: 6px;
        border-radius: 3px;
        background: var(--color-divider);
    }

    .waste-bar span {
        display: block;
        height: 100%;
        border-radius: 3px;
        background: var(--color-bar-idle);
    }

    @media (max-width: 1100px) {
        .tiles {
            grid-template-columns: repeat(2, minmax(0, 1fr));
        }

        .body {
            grid-template-columns: 1fr;
        }
    }
</style>
