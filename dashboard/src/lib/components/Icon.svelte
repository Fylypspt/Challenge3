<script>
    // The icons from Figma, in src/assets/icons. They take the text color of where they are placed.
    const files = import.meta.glob('../../assets/icons/*.svg', { query: '?raw', import: 'default', eager: true })

    /** @type {{ name: string, size?: number }} */
    let { name, size = 24 } = $props()

    let svg = $derived(String(files[`../../assets/icons/${name}.svg`] ?? ''))
</script>

<span class="icon" style:width="{size}px" style:height="{size}px" aria-hidden="true">
    {@html svg}
</span>

<style>
    .icon {
        display: inline-flex;
        flex-shrink: 0;
    }

    .icon :global(svg) {
        width: 100%;
        height: 100%;
    }
</style>
