<script>
    // One bar split by how long the machine was in each kind of state today.
    import { formatDuration } from '../data/format.js'
    import { stateInfo } from '../data/machines.js'

    /** @type {{ timeInState: Record<string, number> | undefined }} */
    let { timeInState } = $props()

    const KINDS = [
        { kind: 'running', label: 'Running' },
        { kind: 'idle', label: 'Idle' },
        { kind: 'sleep', label: 'Asleep' },
        { kind: 'offline', label: 'Offline' },
    ]

    let parts = $derived.by(() => {
        /** @type {Record<string, number>} */
        const seconds = {}
        for (const [state, time] of Object.entries(timeInState ?? {})) {
            const kind = stateInfo(state).kind === 'estop' ? 'offline' : stateInfo(state).kind
            seconds[kind] = (seconds[kind] ?? 0) + time
        }
        const total = Object.values(seconds).reduce((sum, time) => sum + time, 0)
        return KINDS.filter(({ kind }) => seconds[kind] > 0).map(({ kind, label }) => ({
            kind,
            label,
            seconds: seconds[kind],
            percent: (seconds[kind] / total) * 100,
        }))
    })
</script>

<div class="bar" role="img" aria-label={parts.map((part) => `${part.label} ${formatDuration(part.seconds)}`).join(', ') || 'No data today'}>
    {#each parts as part (part.kind)}
        <span class="part {part.kind}" style:width="{part.percent}%"></span>
    {/each}
</div>

{#if parts.length}
    <ul class="legend">
        {#each parts as part (part.kind)}
            <li><span class="swatch {part.kind}"></span>{part.label} {formatDuration(part.seconds)}</li>
        {/each}
    </ul>
{:else}
    <p class="empty">No data today yet</p>
{/if}

<style>
    .bar {
        display: flex;
        height: 14px;
        overflow: hidden;
        border-radius: 3px;
        background: var(--color-divider);
    }

    .legend {
        display: flex;
        flex-wrap: wrap;
        gap: 4px 16px;
        margin: 0;
        padding: 0;
        list-style: none;
        color: var(--color-text-faint);
        font-size: 13px;
    }

    .legend li {
        display: flex;
        align-items: center;
        gap: 6px;
    }

    .swatch {
        width: 10px;
        height: 10px;
        border-radius: 2px;
    }

    .empty {
        margin: 0;
        color: var(--color-text-faint);
        font-size: 13px;
    }

    .running {
        background: var(--color-bar-running);
    }

    .idle {
        background: var(--color-bar-idle);
    }

    .sleep {
        background: var(--color-bar-sleep);
    }

    .offline {
        background: var(--color-border-input);
    }
</style>
