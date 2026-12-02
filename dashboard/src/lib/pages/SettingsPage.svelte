<script>
    // Energy price, CO₂ and the timers of every machine. Only for managers (Figma 08).
    /** @import { AuditEntry, Machine, Settings } from '../data/types.js' */
    import { onMount } from 'svelte'
    import PageHeader from '../components/PageHeader.svelte'
    import { getJson, putJson } from '../data/api.js'
    import { formatWhen } from '../data/format.js'
    import { machineName } from '../data/machines.js'

    /** @type {{ machines: Machine[] }} */
    let { machines } = $props()

    /**
     * The fields per machine type. `scale` turns the number on screen into what the backend stores,
     * for example minutes on screen and seconds in the backend.
     * A field with `hint` is an on/off switch, stored as 1 or 0.
     * @type {Record<string, { name: string, label: string, unit: string, scale: number, min: number, max: number, step: number, hint?: string }[]>}
     */
    const MACHINE_FIELDS = {
        conveyor: [
            { name: 'idle_after_s', label: 'Idle after', unit: 's', scale: 1, min: 1, max: 3600, step: 1 },
            { name: 'sleep_after_s', label: 'Eco sleep after', unit: 's', scale: 1, min: 1, max: 86400, step: 1 },
            { name: 'max_starts_per_hour', label: 'Max starts per hour', unit: 'starts', scale: 1, min: 1, max: 60, step: 1 },
            { name: 'jam_after_s', label: 'Jam alarm after', unit: 's', scale: 1, min: 1, max: 600, step: 1 },
            {
                name: 'ai_advice_on',
                label: 'AI sleep advice',
                hint: 'Shows a hint on the conveyor page when the belt can probably sleep.',
                unit: '',
                scale: 1,
                min: 0,
                max: 1,
                step: 1,
            },
            { name: 'ai_min_confidence_pct', label: 'Minimum confidence to show sleep advice', unit: '%', scale: 1, min: 50, max: 95, step: 1 },
        ],
        furnace: [
            { name: 'standby_after_s', label: 'Standby after', unit: 'min', scale: 60, min: 1, max: 1440, step: 1 },
            { name: 'standby_temp_c', label: 'Standby temperature', unit: '°C', scale: 1, min: 0, max: 400, step: 1 },
            { name: 'temp_alarm_margin_c', label: 'Temperature alarm', unit: '°C', scale: 1, min: 1, max: 100, step: 0.5 },
        ],
    }

    let energy = $state({ price_eur_per_kwh: 0, co2_kg_per_kwh: 0 })
    let savedEnergy = $state(/** @type {Settings | null} */ (null))
    let values = $state(/** @type {Record<string, Record<string, number>>} */ ({}))
    let savedValues = $state(/** @type {Record<string, Record<string, number>>} */ ({}))
    let lastChange = $state(/** @type {AuditEntry | null} */ (null))

    let isLoading = $state(true)
    let isSaving = $state(false)
    let message = $state(/** @type {{ tone: string, text: string } | null} */ (null))

    let editableMachines = $derived(machines.filter((machine) => MACHINE_FIELDS[machine.machine_type]))

    async function load() {
        isLoading = true
        try {
            const settings = await getJson('/settings')
            savedEnergy = settings
            energy = { ...settings }
            for (const machine of editableMachines) {
                const machineSettings = await getJson(`/machines/${machine.machine_id}/settings`)
                savedValues[machine.machine_id] = machineSettings
                values[machine.machine_id] = toScreen(machine.machine_type, machineSettings)
            }
            message = null
        } catch {
            message = { tone: 'danger', text: 'The settings could not be loaded' }
        }
        isLoading = false
        loadLastChange()
    }

    async function loadLastChange() {
        try {
            /** @type {AuditEntry[]} */
            const entries = await getJson('/audit-log?limit=200')
            lastChange = entries.find((entry) => entry.action.startsWith('change ')) ?? null
        } catch {
            lastChange = null
        }
    }

    /**
     * @param {string} machineType
     * @param {Record<string, number>} stored
     */
    function toScreen(machineType, stored) {
        /** @type {Record<string, number>} */
        const screen = {}
        for (const field of MACHINE_FIELDS[machineType]) screen[field.name] = stored[field.name] / field.scale
        return screen
    }

    /** Only the fields that are different from what is saved. @param {Machine} machine */
    function machineChanges(machine) {
        /** @type {Record<string, number>} */
        const changes = {}
        for (const field of MACHINE_FIELDS[machine.machine_type]) {
            const value = Math.round(values[machine.machine_id]?.[field.name] * field.scale * 100) / 100
            if (Number.isFinite(value) && value !== savedValues[machine.machine_id]?.[field.name]) changes[field.name] = value
        }
        return changes
    }

    function energyChanges() {
        /** @type {Record<string, number>} */
        const changes = {}
        for (const name of /** @type {const} */ (['price_eur_per_kwh', 'co2_kg_per_kwh'])) {
            if (Number.isFinite(energy[name]) && energy[name] !== savedEnergy?.[name]) changes[name] = energy[name]
        }
        return changes
    }

    let hasChanges = $derived(
        !isLoading &&
            (Object.keys(energyChanges()).length > 0 ||
                editableMachines.some((machine) => Object.keys(machineChanges(machine)).length > 0)),
    )

    /** @param {SubmitEvent} event */
    async function save(event) {
        event.preventDefault()
        isSaving = true
        message = null
        /** @type {string[]} */
        const problems = []
        let notSentToMachine = false

        const energyUpdate = energyChanges()
        if (Object.keys(energyUpdate).length) {
            try {
                savedEnergy = await putJson('/settings', energyUpdate)
            } catch (error) {
                problems.push(`Energy: ${error instanceof Error ? error.message : 'not saved'}`)
            }
        }

        for (const machine of editableMachines) {
            const update = machineChanges(machine)
            if (!Object.keys(update).length) continue
            try {
                const result = await putJson(`/machines/${machine.machine_id}/settings`, update)
                savedValues[machine.machine_id] = result.settings
                values[machine.machine_id] = toScreen(machine.machine_type, result.settings)
                if (!result.sent_to_machine) notSentToMachine = true
            } catch (error) {
                problems.push(`${machineName(machine.machine_id)}: ${error instanceof Error ? error.message : 'not saved'}`)
            }
        }

        if (problems.length) {
            message = { tone: 'danger', text: problems.join('. ') }
        } else if (notSentToMachine) {
            message = { tone: 'warning', text: 'Saved. A machine is not connected, it gets the new settings when it comes back.' }
        } else {
            message = { tone: 'good', text: 'Saved' }
        }
        isSaving = false
        loadLastChange()
    }

    onMount(load)
</script>

<form class="page" onsubmit={save}>
    <PageHeader title="Settings">
        {#snippet actions()}
            {#if lastChange}
                <p class="last-change">Last changed by {lastChange.username}, {formatWhen(lastChange.ts)}</p>
            {/if}
            <button type="submit" class="button button-primary" disabled={!hasChanges || isSaving}>
                {isSaving ? 'Saving...' : 'Save changes'}
            </button>
        {/snippet}
    </PageHeader>

    {#if message}
        <p class="message {message.tone}" role="status">{message.text}</p>
    {/if}

    <div class="panel">
        <fieldset disabled={isLoading}>
            <legend class="panel-title">Energy</legend>
            <div class="fields">
                <label class="field">
                    <span>Electricity price</span>
                    <span class="input-with-unit">
                        <input class="input" type="number" min="0.01" max="5" step="0.01" required bind:value={energy.price_eur_per_kwh} />
                        <span class="input-unit">€ per kWh</span>
                    </span>
                </label>
                <label class="field">
                    <span>CO₂ per kWh</span>
                    <span class="input-with-unit">
                        <input class="input" type="number" min="0" max="2" step="0.01" required bind:value={energy.co2_kg_per_kwh} />
                        <span class="input-unit">kg per kWh</span>
                    </span>
                </label>
            </div>
        </fieldset>
    </div>

    <div class="machines">
        {#each editableMachines as machine (machine.machine_id)}
            <div class="panel">
                <fieldset disabled={isLoading || !values[machine.machine_id]}>
                    <legend class="panel-title">{machineName(machine.machine_id)}</legend>
                    {#if values[machine.machine_id]}
                        <div class="fields">
                            {#each MACHINE_FIELDS[machine.machine_type] as field (field.name)}
                                {#if field.hint}
                                    <label class="switch-row">
                                        <span class="switch-text">
                                            <span class="switch-label">{field.label}</span>
                                            <span class="switch-hint">{field.hint}</span>
                                        </span>
                                        <input
                                            class="switch"
                                            type="checkbox"
                                            role="switch"
                                            checked={values[machine.machine_id][field.name] === 1}
                                            onchange={(event) => (values[machine.machine_id][field.name] = event.currentTarget.checked ? 1 : 0)}
                                        />
                                    </label>
                                {:else}
                                    <label class="field">
                                        <span>{field.label}</span>
                                        <span class="input-with-unit">
                                            <input
                                                class="input"
                                                type="number"
                                                min={field.min}
                                                max={field.max}
                                                step={field.step}
                                                required
                                                bind:value={values[machine.machine_id][field.name]}
                                            />
                                            <span class="input-unit">{field.unit}</span>
                                        </span>
                                    </label>
                                {/if}
                            {/each}
                        </div>
                    {/if}
                </fieldset>
            </div>
        {:else}
            {#if !isLoading}
                <p class="last-change">No machines to set up yet.</p>
            {/if}
        {/each}
    </div>
</form>

<style>
    p {
        margin: 0;
    }

    .last-change {
        color: var(--color-text-muted);
        font-size: 13px;
    }

    .message {
        padding: 12px 14px;
        border-radius: var(--radius);
        font-size: 14px;
        font-weight: 500;
    }

    .message.good {
        background: #e3f0ea;
        color: var(--color-primary);
    }

    .message.warning {
        background: var(--color-state-idle-background);
        color: var(--color-state-idle-text);
    }

    .message.danger {
        background: var(--color-danger-background);
        color: var(--color-danger);
    }

    /* The panel draws the border, so the legend has no fieldset border to cut through */
    fieldset {
        display: flex;
        flex-direction: column;
        gap: 14px;
        min-width: 0;
        margin: 0;
        padding: 0;
        border: 0;
    }

    legend {
        float: left;
        width: 100%;
        padding: 0;
    }

    .machines {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 16px;
        align-items: start;
    }

    .fields {
        display: grid;
        grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
        gap: 16px;
        clear: both;
    }

    .field {
        display: flex;
        flex-direction: column;
        gap: 6px;
        font-size: 14px;
        font-weight: 500;
    }

    .switch-row {
        display: flex;
        grid-column: 1 / -1;
        align-items: center;
        gap: 12px;
        margin-top: 8px;
        padding: 14px;
        border-radius: var(--radius);
        background: var(--color-sidebar);
        cursor: pointer;
    }

    .switch-text {
        display: flex;
        flex: 1;
        flex-direction: column;
        gap: 2px;
    }

    .switch-label {
        font-size: 15px;
        font-weight: 600;
    }

    .switch-hint {
        color: var(--color-text-muted);
        font-size: 13px;
    }

    .switch {
        position: relative;
        flex-shrink: 0;
        width: 52px;
        height: 30px;
        margin: 0;
        border-radius: 15px;
        background: var(--color-text-faint);
        cursor: pointer;
        appearance: none;
        transition: background-color 150ms ease-out;
    }

    .switch::after {
        position: absolute;
        top: 3px;
        left: 3px;
        width: 24px;
        height: 24px;
        border-radius: 50%;
        background: #ffffff;
        content: '';
        transition: transform 150ms ease-out;
    }

    .switch:checked {
        background: var(--color-primary);
    }

    .switch:checked::after {
        transform: translateX(22px);
    }

    .switch:focus-visible {
        outline: 2px solid var(--color-primary);
        outline-offset: 2px;
    }

    @media (prefers-reduced-motion: reduce) {
        .switch,
        .switch::after {
            transition: none;
        }
    }

    /* The box around the field and its unit, so the number arrows sit right next to the unit */
    .input-with-unit {
        display: flex;
        align-items: center;
        gap: 10px;
        height: var(--height-input);
        padding: 0 14px 0 16px;
        border: 1px solid var(--color-border-input);
        border-radius: var(--radius);
        background: var(--color-background);
    }

    .input-with-unit:focus-within {
        outline: 2px solid var(--color-primary);
        outline-offset: 2px;
    }

    .input-with-unit .input {
        flex: 1;
        min-width: 0;
        height: 100%;
        padding: 0;
        border: 0;
        background: transparent;
        font-variant-numeric: tabular-nums;
    }

    .input-with-unit .input:focus-visible {
        outline: none;
    }

    .input-unit {
        flex-shrink: 0;
        color: var(--color-text-muted);
        font-size: 14px;
        font-weight: 400;
        white-space: nowrap;
    }

    @media (max-width: 1100px) {
        .machines {
            grid-template-columns: 1fr;
        }
    }
</style>
