<script>
    // The top of every page: title, and on live pages the live indicator and the clock.
    // Below it the newest open alert, so a new alert shows on every page.
    import AlertBanner from './AlertBanner.svelte'
    import Icon from './Icon.svelte'
    import { clock } from '../data/clock.svelte.js'
    import { formatClock, formatDuration } from '../data/format.js'
    import { isConnectionLost, live } from '../data/live.svelte.js'

    /**
     * @type {{
     *   title: string,
     *   subtitle?: string,
     *   backHref?: string,
     *   isLivePage?: boolean,
     *   machineId?: string,
     *   badge?: import('svelte').Snippet,
     *   actions?: import('svelte').Snippet,
     *   showAlerts?: boolean,
     * }}
     */
    let { title, subtitle = '', backHref, isLivePage = false, machineId, badge, actions, showAlerts = true } = $props()

    // Machines send every second, so a gap longer than this means no data is coming in right now
    const FRESH_FOR_MS = 3000

    // On a machine page only that machine counts, otherwise the other machine keeps it looking live
    let lastUpdateAt = $derived(machineId ? (live.lastSeenAt[machineId] ?? null) : live.lastMessageAt)
    let isMachineOffline = $derived(machineId !== undefined && live.statuses[machineId]?.state === 'offline')
    let isLost = $derived(isConnectionLost(clock.now))
    let isReceiving = $derived(!isMachineOffline && lastUpdateAt !== null && clock.now - lastUpdateAt <= FRESH_FOR_MS)
    let sinceUpdate = $derived(lastUpdateAt === null ? null : formatDuration((clock.now - lastUpdateAt) / 1000))
</script>

<header>
    {#if backHref}
        <a class="back" href={backHref} aria-label="Back to the overview">
            <Icon name="back" size={22} />
        </a>
    {/if}

    <div class="title">
        <div class="title-row">
            <h1>{title}</h1>
            {@render badge?.()}
        </div>
        {#if subtitle}
            <p class="subtitle">{subtitle}</p>
        {/if}
    </div>

    {#if isLivePage}
        <p class="live" role="status">
            {#if isLost}
                <span class="dot off"></span>
                Not live
            {:else if isMachineOffline}
                <span class="dot off"></span>
                {sinceUpdate === null ? 'Offline' : `Offline, last update ${sinceUpdate} ago`}
            {:else if live.isConnected && isReceiving}
                <span class="dot pulse"></span>
                Live
            {:else if live.isConnected && sinceUpdate !== null}
                <span class="dot off"></span>
                Not updated for {sinceUpdate}
            {:else if live.isConnected}
                <span class="dot off"></span>
                Waiting for data...
            {:else}
                <span class="dot off"></span>
                Connecting...
            {/if}
        </p>
        <p class="clock">{formatClock(clock.now)}</p>
    {/if}

    {@render actions?.()}
</header>

{#if showAlerts}
    <AlertBanner />
{/if}

<style>
    header {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 12px 16px;
    }

    .back {
        display: flex;
        align-items: center;
        justify-content: center;
        width: 52px;
        height: 52px;
        border: 1px solid var(--color-border);
        border-radius: var(--radius);
        color: var(--color-text-nav);
    }

    .back:hover {
        background: var(--color-sidebar);
    }

    .back:focus-visible {
        outline: 2px solid var(--color-primary);
        outline-offset: 2px;
    }

    .title {
        flex: 1;
        min-width: 0;
    }

    .title-row {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 12px;
    }

    h1 {
        margin: 0;
        font-size: 26px;
        font-weight: 600;
    }

    p {
        margin: 0;
    }

    .subtitle {
        margin-top: 2px;
        color: var(--color-text-muted);
        font-size: 14px;
    }

    .live {
        display: flex;
        align-items: center;
        gap: 8px;
        padding: 8px 12px;
        border: 1px solid var(--color-border);
        border-radius: var(--radius);
        color: var(--color-text-muted);
        font-size: 13px;
        font-weight: 500;
        font-variant-numeric: tabular-nums;
    }

    .dot {
        width: 8px;
        height: 8px;
        border-radius: 50%;
        background: var(--color-primary);
    }

    .dot.off {
        background: var(--color-text-faint);
    }

    .dot.pulse {
        animation: pulse 2s ease-in-out infinite;
    }

    @keyframes pulse {
        0%,
        100% {
            box-shadow: 0 0 0 0 color-mix(in srgb, var(--color-primary) 45%, transparent);
        }

        50% {
            box-shadow: 0 0 0 5px color-mix(in srgb, var(--color-primary) 0%, transparent);
        }
    }

    @media (prefers-reduced-motion: reduce) {
        .dot.pulse {
            animation: none;
        }
    }

    .clock {
        color: var(--color-text-muted);
        font-size: 15px;
        font-weight: 600;
    }
</style>
