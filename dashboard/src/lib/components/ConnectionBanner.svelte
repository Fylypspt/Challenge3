<script>
    // The dark bar when the live data has stopped, like Figma screen 12.
    import Icon from './Icon.svelte'
    import { clock } from '../data/clock.svelte.js'
    import { formatClockSeconds } from '../data/format.js'
    import { isConnectionLost, live } from '../data/live.svelte.js'
</script>

{#if isConnectionLost(clock.now)}
    <div class="banner" role="alert">
        <Icon name="wifi-off" size={20} />
        <strong>Connection lost, reconnecting...</strong>
        {#if live.lastMessageAt}
            <span>The values below are from {formatClockSeconds(live.lastMessageAt)} and are not live.</span>
        {/if}
    </div>
{/if}

<style>
    .banner {
        display: flex;
        align-items: center;
        flex-wrap: wrap;
        gap: 8px 12px;
        padding: 12px 16px;
        border-radius: var(--radius);
        background: var(--color-text-nav);
        color: #ffffff;
        font-size: 14px;
    }

    strong {
        font-size: 15px;
        font-weight: 600;
    }

    span {
        color: #d8dce0;
    }
</style>
