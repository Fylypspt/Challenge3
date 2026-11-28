<script>
    // The red bar with the newest open alert. Shown on every page except the alerts page itself.
    import Icon from './Icon.svelte'
    import { formatClock } from '../data/format.js'
    import { live } from '../data/live.svelte.js'
    import { machineName } from '../data/machines.js'

    let openAlerts = $derived(Object.values(live.alerts).sort((a, b) => b.id - a.id))
</script>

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

<style>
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
</style>
