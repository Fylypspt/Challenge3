<script>
    // Who did what and when: sleep and wake commands and changed settings. Only for managers (Figma 09).
    /** @import { AuditEntry, Machine } from '../data/types.js' */
    import { onMount } from 'svelte'
    import PageHeader from '../components/PageHeader.svelte'
    import { getJson } from '../data/api.js'
    import { formatWhen, isoDay, startOfDay } from '../data/format.js'
    import { machineName, sleepName } from '../data/machines.js'

    /** @type {{ machines: Machine[] }} */
    let { machines } = $props()

    const PERIODS = [
        { value: 'today', label: 'Today', daysBack: 0 },
        { value: 'week', label: 'Last 7 days', daysBack: 6 },
        { value: 'month', label: 'Last 30 days', daysBack: 29 },
        { value: 'all', label: 'Everything', daysBack: null },
    ]

    /** @type {Record<string, string>} */
    const SETTING_NAMES = {
        price_eur_per_kwh: 'electricity price',
        co2_kg_per_kwh: 'CO₂ per kWh',
        idle_after_s: 'idle after (s)',
        sleep_after_s: 'eco sleep after (s)',
        max_starts_per_hour: 'max starts per hour',
        jam_after_s: 'jam alarm after (s)',
        standby_after_s: 'standby after (s)',
        standby_temp_c: 'standby temperature (°C)',
        temp_alarm_margin_c: 'temperature alarm (°C)',
        ai_min_confidence_pct: 'minimum confidence for sleep advice (%)',
    }

    let entries = $state(/** @type {AuditEntry[]} */ ([]))
    let isLoading = $state(true)
    let loadError = $state('')

    let periodFilter = $state('today')
    let userFilter = $state('all')
    let machineFilter = $state('all')

    onMount(async () => {
        try {
            entries = await getJson('/audit-log?limit=1000')
        } catch {
            loadError = 'The audit log could not be loaded'
        }
        isLoading = false
    })

    let users = $derived([...new Set(entries.map((entry) => entry.username))].sort())

    let periodStart = $derived.by(() => {
        const daysBack = PERIODS.find((period) => period.value === periodFilter)?.daysBack
        return daysBack == null ? 0 : startOfDay(daysBack).getTime()
    })

    let shown = $derived(
        entries.filter(
            (entry) =>
                Date.parse(entry.ts) >= periodStart &&
                (userFilter === 'all' || entry.username === userFilter) &&
                (machineFilter === 'all' || entry.machine_id === machineFilter),
        ),
    )

    /** "sleep" on a furnace becomes "Standby", "change price_eur_per_kwh to 0.2" becomes readable. @param {AuditEntry} entry */
    function describe(entry) {
        const type = machines.find((machine) => machine.machine_id === entry.machine_id)?.machine_type ?? ''
        if (entry.action === 'sleep') return sleepName(type)
        if (entry.action === 'sleep via AI advice') return `${sleepName(type)}, via AI advice`
        if (entry.action === 'wake') return 'Wake up'
        const change = entry.action.match(/^change (\w+) to (.+)$/)
        if (change?.[1] === 'ai_advice_on') return `Turned AI sleep advice ${Number(change[2]) ? 'on' : 'off'}`
        if (change) return `Changed ${SETTING_NAMES[change[1]] ?? change[1]} to ${change[2]}`
        return entry.action
    }

    /** @param {string} result */
    function resultTone(result) {
        if (result === 'Confirmed' || result === 'Saved') return 'pill-good'
        if (result.startsWith('Not confirmed')) return 'pill-warning'
        if (result.startsWith('Failed') || result.startsWith('Blocked')) return 'pill-danger'
        return ''
    }

    /** @param {string} machineId */
    function machineLabel(machineId) {
        return machineId === 'all' ? '—' : machineName(machineId)
    }

    // Makes a CSV file in the browser, so no extra backend path is needed
    function exportCsv() {
        /** @param {string} value */
        const cell = (value) => `"${value.replaceAll('"', '""')}"`
        const lines = [
            ['time', 'user', 'action', 'machine', 'result'].join(','),
            ...shown.map((entry) =>
                [entry.ts, entry.username, describe(entry), machineLabel(entry.machine_id), entry.result].map(cell).join(','),
            ),
        ]
        const file = new Blob([lines.join('\n')], { type: 'text/csv' })
        const link = document.createElement('a')
        link.href = URL.createObjectURL(file)
        link.download = `greenfactory-audit-log-${isoDay(new Date())}.csv`
        link.click()
        URL.revokeObjectURL(link.href)
    }
</script>

<div class="page">
    <PageHeader title="Audit log">
        {#snippet actions()}
            <button type="button" class="button" onclick={exportCsv} disabled={shown.length === 0}>Export CSV</button>
        {/snippet}
    </PageHeader>

    <div class="filters">
        <label class="visually-hidden" for="audit-period">Period</label>
        <select id="audit-period" class="select" bind:value={periodFilter}>
            {#each PERIODS as period (period.value)}
                <option value={period.value}>{period.label}</option>
            {/each}
        </select>
        <label class="visually-hidden" for="audit-user">User</label>
        <select id="audit-user" class="select" bind:value={userFilter}>
            <option value="all">All users</option>
            {#each users as user (user)}
                <option value={user}>{user}</option>
            {/each}
        </select>
        <label class="visually-hidden" for="audit-machine">Machine</label>
        <select id="audit-machine" class="select" bind:value={machineFilter}>
            <option value="all">All machines</option>
            {#each machines as machine (machine.machine_id)}
                <option value={machine.machine_id}>{machineName(machine.machine_id)}</option>
            {/each}
        </select>
    </div>

    {#if loadError}
        <p class="text-danger" role="alert">{loadError}</p>
    {/if}

    <div class="table-wrap">
        <table class="table">
            <thead>
                <tr>
                    <th>Time</th>
                    <th>User</th>
                    <th>Action</th>
                    <th>Machine</th>
                    <th>Result</th>
                </tr>
            </thead>
            <tbody>
                {#each shown as entry (entry.id)}
                    <tr>
                        <td class="time">{formatWhen(entry.ts)}</td>
                        <td class="user">{entry.username}</td>
                        <td>{describe(entry)}</td>
                        <td>{machineLabel(entry.machine_id)}</td>
                        <td><span class="pill {resultTone(entry.result)}">{entry.result}</span></td>
                    </tr>
                {:else}
                    <tr>
                        <td class="empty-row" colspan="5">{isLoading ? 'Loading...' : 'Nothing happened in this period'}</td>
                    </tr>
                {/each}
            </tbody>
        </table>
    </div>
</div>

<style>
    .time {
        font-weight: 600;
        white-space: nowrap;
        font-variant-numeric: tabular-nums;
    }

    .user {
        font-weight: 600;
    }
</style>
