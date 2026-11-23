<script>
    /** @type {{ title: string }} */
    let { title } = $props()
</script>

<h1>{title}</h1>
<p>This page does not exist.</p>
<a href="#/overview">Back to the overview</a>

<style>
    h1 {
        margin: 0 0 8px;
        font-size: 26px;
        font-weight: 600;
    }

    p {
        color: var(--color-text-muted);
    }

    a {
        color: var(--color-primary);
        font-weight: 600;
    }
</style>
