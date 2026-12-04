<script>
    // The detail page of one machine (Figma 04, 05, 10 and 11): live numbers, chart, control buttons and today.
    /** @import { MachineToday, Reading } from '../data/types.js' */
    import { onMount, untrack } from 'svelte'
    import ConfirmDialog from '../components/ConfirmDialog.svelte'
    import ConnectionBanner from '../components/ConnectionBanner.svelte'
    import Icon from '../components/Icon.svelte'
    import MachineState from '../components/MachineState.svelte'
    import PageHeader from '../components/PageHeader.svelte'
    import PowerChart from '../components/PowerChart.svelte'
    import StateBar from '../components/StateBar.svelte'
    import ZoneTemperatures from '../components/ZoneTemperatures.svelte'
    import { getJson, postJson } from '../data/api.js'
    import { clock } from '../data/clock.svelte.js'
    import { formatClock, formatEnergy, formatMoney, formatNumber, formatPower } from '../data/format.js'
    import { isConnectionLost, live } from '../data/live.svelte.js'
    import { aiAdviceOf, machineName, sleepName, stateInfo, stateMessage, stateOf } from '../data/machines.js'

    /** @type {{ machineId: string, machineType: string }} */
    let { machineId, machineType } = $props()

    const CHART_WINDOW_MS = 10 * 60 * 1000
    const DETAILS_EVERY_MS = 5 * 1000
    const LAST_HOUR_EVERY_MS = 30 * 1000
    const COMMAND_TIMEOUT_MS = 6 * 1000
    // How long "Eco sleep is on" or "awake" stays after the machine confirmed it
    const DONE_MESSAGE_MS = 10 * 1000

    let isFurnace = $derived(machineType === 'furnace')
    let isHydraulicPress = $derived(machineType === 'hydraulic_press')
    let isWaterPump = $derived(machineType === 'water_pump')
    let isNewMachine = $derived(isHydraulicPress || isWaterPump)
    let name = $derived(machineName(machineId))
    let sleepLabel = $derived(sleepName(machineType))

    let details = $state(/** @type {MachineToday | null} */ (null))
    let settings = $state(/** @type {Record<string, number>} */ ({}))
    let points = $state(/** @type {{ time: number, power: number, state: string }[]} */ ([]))
    let startsThisHour = $state(/** @type {number | null} */ (null))
    let firstSeenSince = $state(/** @type {number | null} */ (null))
    let isAtLeast = $state(false)
    let loadError = $state('')

    let isConfirmOpen = $state(false)
    // True when the sleep button was pressed while the AI advised it, so the audit log can show that
    let isSleepFromAdvice = $state(false)
    let command = $state(/** @type {{ action: string, sentAt: number, doneAt: number | null } | null} */ (null))
    let commandError = $state('')

    let status = $derived(live.statuses[machineId])
    let state = $derived(stateOf(status))
    let kind = $derived(stateInfo(state).kind)
    let isEstop = $derived(state === 'estop')
    let isOffline = $derived(state === 'offline')
    let isAsleep = $derived(kind === 'sleep')
    let isLost = $derived(isConnectionLost(clock.now))
    let advice = $derived(isLost ? null : aiAdviceOf(status))
    // A belt that sleeps has to start again later, so no sleep when the starts for this hour are used up
    let isStartLimitReached = $derived(
        !isFurnace && startsThisHour !== null && settings.max_starts_per_hour != null && startsThisHour >= settings.max_starts_per_hour,
    )
    let canSleep = $derived(
        !isEstop && !isOffline && !isAsleep && !isLost && !isStartLimitReached &&
        (!isNewMachine || (settings.allow_sleep === 1 && !(isHydraulicPress && state === 'pressing')))
    )
    let canWake = $derived(isAsleep && !isEstop && !isOffline && !isLost)

    let since = $derived(live.stateSince[machineId] ?? firstSeenSince)
    let subtitle = $derived(
        isEstop && since
            ? `Emergency stop pressed at ${formatClock(since)}`
            : stateMessage(state, since === null ? null : (clock.now - since) / 1000, isAtLeast && !live.stateSince[machineId]),
    )

    // Remembers when the machine confirmed the command, so a later change (like the emergency stop)
    // doesn't turn it into a "did not answer" warning
    $effect(() => {
        if (!command || command.doneAt !== null) return
        const isDone = command.action === 'sleep' ? kind === 'sleep' : kind !== 'sleep' && kind !== 'offline'
        if (isDone) command.doneAt = Date.now()
    })

    let commandFeedback = $derived.by(() => {
        if (commandError) return { tone: 'danger', text: commandError }
        if (!command) return null
        if (command.doneAt !== null) {
            if (clock.now - command.doneAt > DONE_MESSAGE_MS) return null
            return { tone: 'good', text: command.action === 'sleep' ? `${sleepLabel} is on` : `${name} is awake` }
        }
        if (clock.now - command.sentAt > COMMAND_TIMEOUT_MS) {
            return { tone: 'warning', text: 'The machine did not answer within 5 s. Check it at the machine.' }
        }
        return { tone: 'neutral', text: 'Sent, waiting for the machine...' }
    })

    async function loadDetails() {
        try {
            details = await getJson(`/machines/${machineId}/today`)
            loadError = ''
        } catch {
            loadError = "Today's numbers could not be loaded, trying again"
        }
    }

    async function loadSettings() {
        try {
            settings = await getJson(`/machines/${machineId}/settings`)
        } catch {
            settings = {}
        }
    }

    async function loadLastHour() {
        try {
            /** @type {Reading[]} */
            const readings = await getJson(`/machines/${machineId}/recent?minutes=60`)
            countStarts(readings)
            findStateStart(readings)
            const chartStart = Date.now() - CHART_WINDOW_MS
            const fromDatabase = readings
                .map((reading) => ({ time: Date.parse(reading.ts), power: reading.power_w, state: reading.state }))
                .filter((point) => point.time >= chartStart)
            const lastTime = fromDatabase.at(-1)?.time ?? 0
            points = [...fromDatabase, ...points.filter((point) => point.time > lastTime)]
        } catch {
            // The chart fills up from the live data instead
        }
    }

    /** How often the belt woke up from eco sleep in the last hour. @param {Reading[]} readings */
    function countStarts(readings) {
        let starts = 0
        for (let index = 1; index < readings.length; index++) {
            if (readings[index - 1].state === 'eco_sleep' && readings[index].state !== 'eco_sleep') starts++
        }
        startsThisHour = starts
    }

    /** @param {Reading[]} readings */
    function findStateStart(readings) {
        const last = readings.at(-1)
        if (!last) return
        let index = readings.length - 1
        while (index > 0 && readings[index - 1].state === last.state) index--
        firstSeenSince = Date.parse(readings[index].ts)
        isAtLeast = index === 0
    }

    /** @param {'sleep' | 'wake'} action */
    async function sendCommand(action) {
        isConfirmOpen = false
        command = null
        commandError = ''
        try {
            const fromAdvice = action === 'sleep' && isSleepFromAdvice
            await postJson(`/machines/${machineId}/command`, fromAdvice ? { action, source: 'ai_advice' } : { action })
            command = { action, sentAt: Date.now(), doneAt: null }
        } catch (error) {
            commandError = error instanceof Error ? error.message : 'Sending did not work, try again'
        }
    }

    onMount(() => {
        loadDetails()
        loadSettings()
        loadLastHour()
        const detailsTimer = setInterval(loadDetails, DETAILS_EVERY_MS)
        const hourTimer = setInterval(loadLastHour, LAST_HOUR_EVERY_MS)
        return () => {
            clearInterval(detailsTimer)
            clearInterval(hourTimer)
        }
    })

    // Adds every new live reading to the chart
    $effect(() => {
        const time = status?.ts ? Date.parse(status.ts) : null
        const power = status?.power_w
        const pointState = status?.state ?? 'offline'
        if (time === null || power == null) return
        untrack(() => {
            if (points.length && (points.at(-1)?.time ?? 0) >= time) return
            points = [...points.filter((point) => point.time > time - CHART_WINDOW_MS), { time, power, state: pointState }]
        })
    })

    let lastProduct = $derived.by(() => {
        const seconds = details?.seconds_since_product_s
        if (seconds == null) return { value: '–', unit: '' }
        if (seconds < 60) return { value: String(seconds), unit: 's ago' }
        return { value: String(Math.floor(seconds / 60)), unit: 'min ago' }
    })

    let hotIdleMinutes = $derived(Math.round((details?.time_in_state_s?.hot_idle ?? 0) / 60))
    let zoneTemps = $derived(status?.zone_temps_c ?? details?.zone_temps_c)
    let setpoint = $derived(status?.setpoint_c ?? details?.setpoint_c)
    let recipe = $derived(status?.recipe ?? details?.recipe)
    // One number for the whole furnace: the average of the zones, or the only zone
    let furnaceTemp = $derived(zoneTemps?.length ? zoneTemps.reduce((sum, temp) => sum + temp, 0) / zoneTemps.length : null)
    let isTempOutside = $derived(
        furnaceTemp !== null &&
            setpoint != null &&
            (zoneTemps ?? []).some((temp) => Math.abs(temp - setpoint) > (settings.temp_alarm_margin_c ?? 10)),
    )
</script>

<div class="page">
    <PageHeader title={name} {subtitle} backHref="#/overview" isLivePage {machineId}>
        {#snippet badge()}
            <MachineState {state} />
        {/snippet}
    </PageHeader>

    <ConnectionBanner />

    {#if isEstop}
        <div class="estop-banner" role="alert">
            <Icon name="warning" size={20} />
            Emergency stop is pressed. Sleep and wake are blocked until it is released at the machine.
        </div>
    {/if}

    {#if loadError}
        <p class="text-danger" role="alert">{loadError}</p>
    {/if}

    <div class="body" class:stale={isLost}>
        <div class="left">
            <section class="tiles" class:five={isFurnace} aria-label="Now">
                <div class="tile">
                    <p class="tile-label">Power now</p>
                    <p class="tile-value">{isOffline ? '–' : formatPower(status?.power_w)} <span class="unit">W</span></p>
                </div>
                {#if isFurnace}
                    <div class="tile">
                        <p class="tile-label">{(zoneTemps?.length ?? 0) > 1 ? 'Temperature, average' : 'Temperature'}</p>
                        <p class="tile-value" class:text-danger={isTempOutside}>
                            {isOffline || furnaceTemp === null ? '–' : formatNumber(furnaceTemp, 1)} <span class="unit">°C</span>
                        </p>
                    </div>
                    <div class="tile">
                        <p class="tile-label">Recipe</p>
                        <p class="tile-value recipe">{recipe ? recipe.charAt(0).toUpperCase() + recipe.slice(1) : '–'}</p>
                    </div>
                    <div class="tile">
                        <p class="tile-label">Setpoint</p>
                        <p class="tile-value">{setpoint == null ? '–' : formatNumber(setpoint)} <span class="unit">°C</span></p>
                    </div>
                    <div class="tile">
                        <p class="tile-label">Hot idle today</p>
                        <p class="tile-value text-wasted">{hotIdleMinutes} <span class="unit">min</span></p>
                    </div>
                {:else if machineType === 'conveyor'}
                    <div class="tile">
                        <p class="tile-label">Products per minute</p>
                        <p class="tile-value">{details?.products_per_min ?? '–'}</p>
                    </div>
                    <div class="tile">
                        <p class="tile-label">Last product</p>
                        <p class="tile-value">{lastProduct.value} <span class="unit">{lastProduct.unit}</span></p>
                    </div>
                    <div class="tile">
                        <p class="tile-label">Belt speed</p>
                        <p class="tile-value">{status?.belt_speed_pct ?? '–'} <span class="unit">%</span></p>
                    </div>
                {:else if isHydraulicPress}
                    <div class="tile">
                        <p class="tile-label">Oil pressure</p>
                        <p class="tile-value">{status?.pressure_bar ?? '–'} <span class="unit">bar</span></p>
                    </div>
                    <div class="tile">
                        <p class="tile-label">Oil temperature</p>
                        <p class="tile-value">{status?.oil_temp_c ?? '–'} <span class="unit">°C</span></p>
                    </div>
                    <div class="tile">
                        <p class="tile-label">Oil level</p>
                        <p class="tile-value">{status?.oil_level_pct ?? '–'} <span class="unit">%</span></p>
                    </div>
                    <div class="tile">
                        <p class="tile-label">Strokes today</p>
                        <p class="tile-value">{details?.product_count ?? '–'}</p>
                    </div>
                {:else if isWaterPump}
                    <div class="tile">
                        <p class="tile-label">Flow rate</p>
                        <p class="tile-value">{status?.flow_l_min ?? '–'} <span class="unit">L/min</span></p>
                    </div>
                    <div class="tile">
                        <p class="tile-label">Discharge pressure</p>
                        <p class="tile-value">{status?.pressure_bar ?? '–'} <span class="unit">bar</span></p>
                    </div>
                    <div class="tile">
                        <p class="tile-label">Vibration</p>
                        <p class="tile-value">{status?.vibration_mm_s ?? '–'} <span class="unit">mm/s</span></p>
                    </div>
                    <div class="tile">
                        <p class="tile-label">Dry-run monitoring</p>
                        <p class="tile-value">{status?.flow_l_min == null ? 'No flow data' : 'Active'}</p>
                    </div>
                {/if}
            </section>

            {#if isFurnace}
                <section class="panel">
                    <div class="panel-header">
                        <h2 class="panel-title">Zone temperatures</h2>
                        {#if setpoint != null}
                            <span class="legend"><span class="key line setpoint"></span>Setpoint</span>
                            <span class="legend">
                                <span class="key range"></span>Allowed range ±{formatNumber(settings.temp_alarm_margin_c ?? 10)} °C
                            </span>
                        {/if}
                    </div>
                    <ZoneTemperatures temps={zoneTemps} {setpoint} margin={settings.temp_alarm_margin_c ?? 10} />
                </section>
            {/if}

            <section class="panel">
                <div class="panel-header">
                    <h2 class="panel-title">Power, last 10 minutes</h2>
                    <span class="legend"><span class="key line"></span>Power</span>
                    <span class="legend"><span class="key idle"></span>{isFurnace ? 'Hot idle' : 'Idle'} (waste)</span>
                    <span class="legend"><span class="key sleep"></span>{sleepLabel}</span>
                </div>
                <PowerChart {points} now={clock.now} windowMs={CHART_WINDOW_MS} />
            </section>

            {#if !isFurnace}
                <section class="panel">
                    <div class="panel-header">
                        <h2 class="panel-title">Time in each state today</h2>
                    </div>
                    <StateBar timeInState={details?.time_in_state_s} />
                </section>
            {/if}
        </div>

        <div class="right">
            <section class="panel">
                <h2 class="panel-title">Control</h2>
                <!-- Only shown when the belt can actually sleep, so the advice never points at a disabled button -->
                {#if advice?.is_advised && canSleep}
                    <!-- No live region here: the percentage changes every second and a screen reader would read it out each time -->
                    <div class="advice">
                        <p class="advice-title"><Icon name="ai" size={16} />{sleepLabel} advised</p>
                        <p>
                            {advice.horizon_s ? `No product expected in the next ${advice.horizon_s} s` : 'No product expected soon'}
                            ({advice.chance_pct} %)
                        </p>
                    </div>
                {/if}
                <button
                    type="button"
                    class="button button-primary"
                    disabled={!canSleep}
                    onclick={() => {
                        isSleepFromAdvice = advice?.is_advised === true
                        isConfirmOpen = true
                    }}
                >
                    {sleepLabel} now
                </button>
                <button type="button" class="button" disabled={!canWake} onclick={() => sendCommand('wake')}>Wake up</button>

                {#if isStartLimitReached && !isAsleep}
                    <p class="control-note">
                        The belt already started {settings.max_starts_per_hour} times in the last hour. It stays idle to protect
                        the motor.
                    </p>
                {/if}

                {#if commandFeedback}
                    <p class="feedback {commandFeedback.tone}" role="status">{commandFeedback.text}</p>
                {/if}

                {#if isEstop}
                    <p class="estop-state pressed"><Icon name="warning" size={20} />Emergency stop pressed</p>
                {:else if isOffline}
                    <p class="estop-state"><Icon name="wifi-off" size={20} />No data from this machine</p>
                {:else}
                    <p class="estop-state"><Icon name="check" size={20} />Emergency stop not pressed</p>
                {/if}
            </section>

            <section class="panel">
                <h2 class="panel-title">Today</h2>
                <dl class="today">
                    <div><dt>Energy</dt><dd>{formatEnergy(details?.energy_kwh)} kWh</dd></div>
                    <div><dt>Cost</dt><dd>€ {formatMoney(details?.cost_eur)}</dd></div>
                    <div><dt>CO₂</dt><dd>{formatNumber(details?.co2_kg, (details?.co2_kg ?? 0) < 1 ? 2 : 1)} kg</dd></div>
                    <div><dt>Wasted</dt><dd class="text-wasted">{formatEnergy(details?.wasted_kwh)} kWh</dd></div>
                    <div><dt>Saved</dt><dd class="text-saved">{formatEnergy(details?.saved_kwh)} kWh</dd></div>
                    {#if !isFurnace}
                        <div>
                            <dt>Wake-ups, last 60 min</dt>
                            <dd>{startsThisHour ?? '–'} of {settings.max_starts_per_hour ?? '–'}</dd>
                        </div>
                    {/if}
                </dl>
            </section>
        </div>
    </div>
</div>

<ConfirmDialog
    isOpen={isConfirmOpen}
    title="Put {name} to {sleepLabel.toLowerCase()}?"
    confirmLabel={sleepLabel}
    onConfirm={() => sendCommand('sleep')}
    onCancel={() => (isConfirmOpen = false)}
>
    {#if isFurnace}
        <p>
            The furnace cools down to {settings.standby_temp_c ?? 120} °C and uses less power. Wake it up before the next
            products come, warming up takes a few minutes.
        </p>
    {:else}
        <p>
            The belt stops and uses almost no power instead of {formatPower(status?.power_w)} W. It wakes up by itself when
            a new product is detected.
        </p>
        <p class="dialog-note">{startsThisHour ?? '–'} of {settings.max_starts_per_hour ?? '–'} wake-ups used in the last 60 min. The limit protects the motor.</p>
    {/if}
</ConfirmDialog>

<style>
    p {
        margin: 0;
    }

    .estop-banner {
        display: flex;
        align-items: center;
        gap: 12px;
        padding: 14px 16px;
        border-radius: var(--radius);
        background: var(--color-danger);
        color: #ffffff;
        font-size: 15px;
        font-weight: 600;
    }

    .body {
        display: grid;
        grid-template-columns: minmax(0, 1fr) 300px;
        gap: 16px;
        align-items: start;
    }

    .left,
    .right {
        display: flex;
        flex-direction: column;
        gap: 16px;
        min-width: 0;
    }

    .tiles {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 16px;
    }

    .tiles.five {
        grid-template-columns: repeat(5, minmax(0, 1fr));
    }

    .recipe {
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
    }

    .legend {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        color: var(--color-text-muted);
        font-size: 13px;
    }

    .key {
        width: 12px;
        height: 12px;
        border-radius: 2px;
    }

    .key.line {
        width: 16px;
        height: 3px;
        background: var(--color-text-nav);
    }

    .key.setpoint {
        background: var(--color-text);
    }

    .key.range {
        background: var(--color-border);
    }

    .key.idle {
        background: var(--color-bar-idle);
    }

    .key.sleep {
        background: var(--color-bar-sleep);
    }

    .right .button {
        width: 100%;
    }

    .advice {
        display: flex;
        flex-direction: column;
        gap: 4px;
        padding: 10px 12px;
        border-radius: var(--radius);
        background: var(--color-state-sleep-background);
        color: var(--color-text);
        font-size: 13px;
    }

    .advice-title {
        display: flex;
        align-items: center;
        gap: 6px;
        color: var(--color-state-sleep-text);
        font-size: 14px;
        font-weight: 600;
    }

    .control-note {
        color: var(--color-text-muted);
        font-size: 14px;
    }

    .feedback {
        padding: 10px 12px;
        border-radius: var(--radius);
        background: var(--color-sidebar);
        font-size: 14px;
    }

    .feedback.good {
        background: #e3f0ea;
        color: var(--color-primary);
    }

    .feedback.warning {
        background: var(--color-state-idle-background);
        color: var(--color-state-idle-text);
    }

    .feedback.danger {
        background: var(--color-danger-background);
        color: var(--color-danger);
    }

    .estop-state {
        display: flex;
        align-items: center;
        gap: 10px;
        padding: 12px;
        border-radius: var(--radius);
        background: var(--color-sidebar);
        font-size: 14px;
        font-weight: 600;
    }

    .estop-state.pressed {
        background: var(--color-danger-background);
        color: var(--color-danger);
    }

    .today {
        margin: 0;
    }

    .today div {
        display: flex;
        justify-content: space-between;
        gap: 12px;
        padding: 9px 0;
        border-bottom: 1px solid var(--color-divider);
    }

    dt {
        color: var(--color-text-muted);
        font-size: 14px;
    }

    dd {
        margin: 0;
        font-size: 15px;
        font-weight: 600;
        font-variant-numeric: tabular-nums;
    }

    .dialog-note {
        padding: 10px 12px;
        border-radius: var(--radius);
        background: var(--color-sidebar);
        color: var(--color-text-nav);
        font-size: 13px;
    }

    @media (max-width: 1100px) {
        .body {
            grid-template-columns: 1fr;
        }

        .tiles,
        .tiles.five {
            grid-template-columns: repeat(2, minmax(0, 1fr));
        }
    }
</style>
