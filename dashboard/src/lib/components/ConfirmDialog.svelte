<script>
    // A pop-up that asks "are you sure?" before something important, like Figma screen 10.
    import Icon from './Icon.svelte'

    /**
     * @type {{
     *   isOpen: boolean,
     *   title: string,
     *   icon?: string,
     *   confirmLabel: string,
     *   onConfirm: () => void,
     *   onCancel: () => void,
     *   children: import('svelte').Snippet,
     * }}
     */
    let { isOpen, title, icon = 'moon', confirmLabel, onConfirm, onCancel, children } = $props()

    /** @type {HTMLDialogElement | undefined} */
    let dialog = $state()

    $effect(() => {
        if (!dialog) return
        if (isOpen && !dialog.open) dialog.showModal()
        if (!isOpen && dialog.open) dialog.close()
    })
</script>

<dialog
    bind:this={dialog}
    aria-labelledby="dialog-title"
    oncancel={(event) => {
        event.preventDefault()
        onCancel()
    }}
>
    <span class="icon"><Icon name={icon} size={22} /></span>
    <h2 id="dialog-title">{title}</h2>
    <div class="body">
        {@render children()}
    </div>
    <div class="buttons">
        <button type="button" class="button" onclick={onCancel}>Cancel</button>
        <button type="button" class="button button-primary" onclick={onConfirm}>{confirmLabel}</button>
    </div>
</dialog>

<style>
    dialog {
        width: min(400px, calc(100vw - 32px));
        padding: 26px;
        border: none;
        border-radius: 10px;
        box-shadow: 0 20px 50px rgb(0 0 0 / 0.2);
    }

    dialog::backdrop {
        background: rgb(28 32 36 / 0.35);
    }

    .icon {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        width: 44px;
        height: 44px;
        border-radius: 50%;
        background: var(--color-state-sleep-background);
        color: var(--color-state-sleep-text);
    }

    h2 {
        margin: 16px 0 8px;
        font-size: 20px;
        font-weight: 600;
    }

    .body {
        display: flex;
        flex-direction: column;
        gap: 12px;
        color: var(--color-text-muted);
        font-size: 14px;
        line-height: 1.45;
    }

    .buttons {
        display: grid;
        grid-template-columns: 1fr 1fr;
        gap: 10px;
        margin-top: 20px;
    }

    .buttons .button {
        height: 48px;
        font-size: 15px;
    }
</style>
