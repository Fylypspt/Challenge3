<script>
    // All alerts, open and solved, with filters (Figma 06).
    /** @import { Alert, Machine } from '../data/types.js' */
    import Icon from '../components/Icon.svelte'
    import PageHeader from '../components/PageHeader.svelte'
    import Segmented from '../components/Segmented.svelte'
    import { getJson } from '../data/api.js'
    import { formatWhen, isToday, startOfDay } from '../data/format.js'
    import { live } from '../data/live.svelte.js'
    import { alertSeverity, machineName } from '../data/machines.js'

    /** @type {{ machines: Machine[] }} */
    let { machines } = $props()

    const PERIODS = [
        { value: 'today', label: 'Today', daysBack: 0 },
        { value: 'week', label: 'Last 7 days', daysBack: 6 },
        { value: 'month', label: 'Last 30 days', daysBack: 29 },
        { value: 'all', label: 'Everything', daysBack: null },
    ]

    let alerts = $state(/** @type {Alert[]} */ ([]))
    let isLoading = $state(true)
    let loadError = $state('')

    let statusFilter = $state('all')
    let machineFilter = $state('all')
    let periodFilter = $state('today')

    async function loadAlerts() {
        try {
            alerts = await getJson('/alerts?limit=1000')
            loadError = ''
        } catch {
            loadError = 'The alerts could not be loaded'
        }
        isLoading = false
    }

    // Load again whenever an alert opens or closes on the live stream
    $effect(() => {
        Object.keys(live.alerts).join()
        loadAlerts()
    })

    let periodStart = $derived.by(() => {
        const daysBack = PERIODS.find((period) => period.value === periodFilter)?.daysBack
        return daysBack == null ? 0 : startOfDay(daysBack).getTime()
    })

    let shown = $derived(
        alerts.filter((alert) => {
            if (statusFilter === 'open' && alert.solved_at) return false
            if (statusFilter === 'solved' && !alert.solved_at) return false
            if (machineFilter !== 'all' && alert.machine_id !== machineFilter) return false
            // Open alerts always show, even when they started before the chosen period
            return !alert.solved_at || Date.parse(alert.started_at) >= periodStart
        }),
    )

    let openCount = $derived(alerts.filter((alert) => !alert.solved_at).length)
    let solvedTodayCount = $derived(alerts.filter((alert) => alert.solved_at && isToday(alert.solved_at)).length)
</script>

<div class="page">
    <PageHeader title="Alerts" subtitle="{openCount} open, {solvedTodayCount} solved today" showAlerts={false} />

    <div class="filters">
        <Segmented
            label="Show"
            bind:value={statusFilter}
            options={[
                { value: 'open', label: 'Open' },
                { value: 'solved', label: 'Solved' },
                { value: 'all', label: 'All' },
            ]}
        />
        <label class="visually-hidden" for="alert-machine">Machine</label>
        <select id="alert-machine" class="select" bind:value={machineFilter}>
            <option value="all">All machines</option>
            {#each machines as machine (machine.machine_id)}
                <option value={machine.machine_id}>{machineName(machine.machine_id)}</option>
            {/each}
        </select>
        <label class="visually-hidden" for="alert-period">Period</label>
        <select id="alert-period" class="select" bind:value={periodFilter}>
            {#each PERIODS as period (period.value)}
                <option value={period.value}>{period.label}</option>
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
                    <th>Severity</th>
                    <th>Alert</th>
                    <th>Machine</th>
                    <th>Started</th>
                    <th>Solved</th>
                    <th>Status</th>
                </tr>
            </thead>
            <tbody>
                {#each shown as alert (alert.id)}
                    {@const severity = alertSeverity(alert.type)}
                    <tr class:open={!alert.solved_at && severity === 'alarm'}>
                        <td>
                            <span class="severity {severity}">
                                <Icon name="warning" size={18} />
                                {severity === 'alarm' ? 'Alarm' : 'Warning'}
                            </span>
                        </td>
                        <td class="message">{alert.message}</td>
                        <td>{machineName(alert.machine_id)}</td>
                        <td class="time">{formatWhen(alert.started_at)}</td>
                        <td class="time">{alert.solved_at ? formatWhen(alert.solved_at) : '—'}</td>
                        <td>
                            {#if alert.solved_at}
                                <span class="pill">Solved</span>
                            {:else}
                                <span class="pill pill-danger">Open</span>
                            {/if}
                        </td>
                    </tr>
                {:else}
                    <tr>
                        <td class="empty-row" colspan="6">{isLoading ? 'Loading alerts...' : 'No alerts for these filters'}</td>
                    </tr>
                {/each}
            </tbody>
        </table>
    </div>
</div>

<style>
    tr.open td {
        background: #fff5f5;
    }

    .severity {
        display: inline-flex;
        align-items: center;
        gap: 8px;
        font-weight: 600;
        white-space: nowrap;
    }

    .severity.alarm {
        color: var(--color-danger);
    }

    .severity.warning {
        color: var(--color-wasted);
    }

    .message {
        min-width: 240px;
    }

    .time {
        white-space: nowrap;
        font-variant-numeric: tabular-nums;
    }
</style>
