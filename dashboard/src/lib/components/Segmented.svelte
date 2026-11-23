<script>
    // A row of buttons where one is chosen, like "Open / Solved / All".

    /**
     * @type {{
     *   label: string,
     *   options: { value: string, label: string }[],
     *   value: string,
     * }}
     */
    let { label, options, value = $bindable() } = $props()
</script>

<div class="segmented" role="group" aria-label={label}>
    {#each options as option (option.value)}
        <button
            type="button"
            class:chosen={value === option.value}
            aria-pressed={value === option.value}
            onclick={() => (value = option.value)}
        >
            {option.label}
        </button>
    {/each}
</div>

<style>
    .segmented {
        display: inline-flex;
        gap: 4px;
        padding: 4px;
        border-radius: var(--radius-card);
        background: var(--color-divider);
    }

    button {
        height: 40px;
        padding: 0 16px;
        border: none;
        border-radius: var(--radius);
        background: none;
        color: var(--color-text-muted);
        font: inherit;
        font-size: 15px;
        font-weight: 500;
        cursor: pointer;
    }

    button:hover {
        color: var(--color-text);
    }

    button.chosen {
        background: var(--color-background);
        color: var(--color-text);
        font-weight: 600;
        box-shadow: 0 1px 2px rgb(0 0 0 / 0.08);
    }

    button:focus-visible {
        outline: 2px solid var(--color-primary);
        outline-offset: 1px;
    }
</style>
