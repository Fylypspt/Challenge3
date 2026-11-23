<script>
    import Icon from './Icon.svelte'
    import { stateInfo } from '../data/machines.js'

    /** @type {{ state: string }} */
    let { state } = $props()

    let info = $derived(stateInfo(state))
</script>

<span class="badge {info.kind}">
    {#if info.kind === 'sleep'}
        <Icon name="moon" size={14} />
    {:else}
        <span class="dot"></span>
    {/if}
    {info.label}
</span>

<style>
    .badge {
        display: inline-flex;
        align-items: center;
        gap: 8px;
        padding: 5px 12px 5px 10px;
        border-radius: var(--radius-small);
        font-size: 14px;
        font-weight: 600;
        white-space: nowrap;
    }

    .dot {
        width: 8px;
        height: 8px;
        border-radius: 50%;
        background: currentColor;
    }

    .running {
        background: var(--color-state-running-background);
        color: var(--color-state-running-text);
    }

    .idle {
        background: var(--color-state-idle-background);
        color: var(--color-state-idle-text);
    }

    .sleep {
        background: var(--color-state-sleep-background);
        color: var(--color-state-sleep-text);
    }

    .offline {
        border: 1px dashed var(--color-border-input);
        background: var(--color-background);
        color: var(--color-text-muted);
    }

    .estop {
        background: var(--color-danger);
        color: #ffffff;
    }
</style>
