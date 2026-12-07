<script>
    /** @import { Machine, User } from '../data/types.js' */
    import Icon from '../components/Icon.svelte'
    import { machineName } from '../data/machines.js'

    /**
     * @type {{
     *   user: User,
     *   machines: Machine[],
     *   currentPath: string,
     *   openAlertCount: number,
     *   onLogOut: () => void,
     * }}
     */
    let { user, machines, currentPath, openAlertCount, onLogOut } = $props()

    let isManager = $derived(user.role === 'manager')

    const overviewItem = { path: '/overview', label: 'Overview', icon: 'overview' }

    const TYPE_LABELS = {
        conveyor: 'Conveyors',
        furnace: 'Furnaces',
        hydraulic_press: 'Hydraulic presses',
        water_pump: 'Water pumps',
    }

    /** @param {string} machineType */
    function typeLabel(machineType) {
        return TYPE_LABELS[machineType] ?? machineName(machineType)
    }

    // One group per machine type, so a long list of machines stays easy to scan
    let machineGroups = $derived.by(() => {
        /** @type {Map<string, { path: string, label: string, icon: string }[]>} */
        const groups = new Map()
        for (const machine of machines) {
            const items = groups.get(machine.machine_type) ?? []
            items.push({
                path: `/machines/${machine.machine_id}`,
                label: machineName(machine.machine_id),
                icon: machine.machine_type === 'furnace' ? 'furnace' : 'conveyor',
            })
            groups.set(machine.machine_type, items)
        }
        return [...groups].map(([type, items]) => ({ type, label: typeLabel(type), items }))
    })

    const otherItems = [
        { path: '/alerts', label: 'Alerts', icon: 'alerts' },
        { path: '/history', label: 'History', icon: 'history' },
    ]

    // A real factory has 20+ machines, so they sit in a group that opens and closes.
    // The choice is remembered on this screen.
    const OPEN_KEY = 'side-menu-machines-open'

    function readIsOpen() {
        try {
            return localStorage.getItem(OPEN_KEY) !== 'false'
        } catch {
            return true
        }
    }

    let isMachinesOpen = $state(readIsOpen())
    let isOnMachinePage = $derived(currentPath.startsWith('/machines/'))

    function toggleMachines() {
        isMachinesOpen = !isMachinesOpen
        try {
            localStorage.setItem(OPEN_KEY, String(isMachinesOpen))
        } catch {
            // Private window or blocked storage: it just isn't remembered
        }
    }

    const CLOSED_TYPES_KEY = 'side-menu-closed-machine-types'

    function readClosedTypes() {
        try {
            const saved = JSON.parse(localStorage.getItem(CLOSED_TYPES_KEY) ?? '[]')
            return Array.isArray(saved) ? saved.filter((type) => typeof type === 'string') : []
        } catch {
            return []
        }
    }

    /** @type {string[]} */
    let closedTypes = $state(readClosedTypes())

    /** @param {string[]} types */
    function saveClosedTypes(types) {
        closedTypes = types
        try {
            localStorage.setItem(CLOSED_TYPES_KEY, JSON.stringify(types))
        } catch {
            // Private window or blocked storage: it just isn't remembered
        }
    }

    /** @param {string} type */
    function toggleType(type) {
        saveClosedTypes(closedTypes.includes(type) ? closedTypes.filter((t) => t !== type) : [...closedTypes, type])
    }

    let activeType = $derived(machineGroups.find((group) => group.items.some((link) => link.path === currentPath))?.type)

    // Opening a machine from somewhere else (like the overview) shows where you are in the menu
    $effect(() => {
        if (!isOnMachinePage) return
        isMachinesOpen = true
        if (activeType && closedTypes.includes(activeType)) {
            saveClosedTypes(closedTypes.filter((t) => t !== activeType))
        }
    })

    const managerItems = [
        { path: '/settings', label: 'Settings', icon: 'settings' },
        { path: '/audit-log', label: 'Audit log', icon: 'audit-log' },
    ]
</script>

{#snippet item(/** @type {{ path: string, label: string, icon: string }} */ link)}
    <li>
        <a
            href="#{link.path}"
            class:active={currentPath === link.path}
            aria-current={currentPath === link.path ? 'page' : undefined}
            title={link.label}
        >
            <Icon name={link.icon} />
            <span class="text">{link.label}</span>
            {#if link.path === '/alerts' && openAlertCount > 0}
                <span class="badge" aria-label="{openAlertCount} open alerts">{openAlertCount}</span>
            {/if}
        </a>
    </li>
{/snippet}

<aside>
    <nav aria-label="Main menu">
        <ul>
            {@render item(overviewItem)}
            <li>
                <button
                    type="button"
                    class="group-toggle"
                    class:has-active={isOnMachinePage && !isMachinesOpen}
                    aria-expanded={isMachinesOpen}
                    aria-controls="side-menu-machines"
                    title={isMachinesOpen ? 'Hide machines' : 'Show machines'}
                    onclick={toggleMachines}
                >
                    <Icon name="conveyor" />
                    <span class="text">Machines</span>
                    <span class="count">{machines.length}</span>
                    <span class="chevron" class:open={isMachinesOpen}><Icon name="chevron-down" size={20} /></span>
                </button>
                {#if isMachinesOpen}
                    <ul id="side-menu-machines" class="machines">
                        {#each machineGroups as group (group.type)}
                            {@const isOpen = !closedTypes.includes(group.type)}
                            <li>
                                <button
                                    type="button"
                                    class="group-toggle type-toggle"
                                    class:has-active={activeType === group.type && !isOpen}
                                    aria-expanded={isOpen}
                                    aria-controls="side-menu-type-{group.type}"
                                    title={isOpen ? `Hide ${group.label.toLowerCase()}` : `Show ${group.label.toLowerCase()}`}
                                    onclick={() => toggleType(group.type)}
                                >
                                    <span class="text">{group.label}</span>
                                    <span class="count">{group.items.length}</span>
                                    <span class="chevron" class:open={isOpen}><Icon name="chevron-down" size={18} /></span>
                                </button>
                                {#if isOpen}
                                    <ul id="side-menu-type-{group.type}" class="type-machines">
                                        {#each group.items as link (link.path)}
                                            {@render item(link)}
                                        {/each}
                                    </ul>
                                {/if}
                            </li>
                        {:else}
                            <li class="no-machines">No machines yet</li>
                        {/each}
                    </ul>
                {/if}
            </li>
            {#each otherItems as link (link.path)}
                {@render item(link)}
            {/each}
        </ul>

        {#if isManager}
            <p class="group-label">Manager</p>
            <ul>
                {#each managerItems as link (link.path)}
                    {@render item(link)}
                {/each}
            </ul>
        {/if}
    </nav>

    <div class="account">
        <div class="who">
            <p class="name">{user.username}</p>
            <p class="role">{isManager ? 'Manager' : 'Operator'}</p>
        </div>
        <button type="button" class="log-out" onclick={onLogOut} aria-label="Log out" title="Log out">
            <Icon name="log-out" size={20} />
        </button>
    </div>
</aside>

<style>
    aside {
        position: sticky;
        top: 0;
        display: flex;
        flex-direction: column;
        flex-shrink: 0;
        width: 240px;
        height: 100vh;
        padding: 24px 12px 20px;
        border-right: 1px solid var(--color-border);
        background: var(--color-sidebar);
        overflow-y: auto;
    }

    ul {
        display: flex;
        flex-direction: column;
        gap: 4px;
        margin: 0;
        padding: 0;
        list-style: none;
    }

    a {
        display: flex;
        align-items: center;
        gap: 12px;
        height: 52px;
        padding: 0 12px 0 14px;
        border: 1px solid transparent;
        border-radius: var(--radius);
        color: var(--color-text-nav);
        font-size: 16px;
        font-weight: 500;
        text-decoration: none;
    }

    a:hover,
    .group-toggle:hover {
        background: var(--color-background);
    }

    .group-toggle {
        display: flex;
        align-items: center;
        gap: 12px;
        width: 100%;
        height: 52px;
        padding: 0 12px 0 14px;
        border: 1px solid transparent;
        border-radius: var(--radius);
        background: none;
        color: var(--color-text-nav);
        font: inherit;
        font-size: 16px;
        font-weight: 500;
        text-align: left;
        cursor: pointer;
    }

    .group-toggle.has-active {
        color: var(--color-text);
        font-weight: 600;
    }

    .count {
        color: var(--color-text-faint);
        font-size: 13px;
        font-variant-numeric: tabular-nums;
    }

    .chevron {
        display: inline-flex;
        transform: rotate(-90deg);
        transition: transform 150ms ease-out;
    }

    .chevron.open {
        transform: none;
    }

    @media (prefers-reduced-motion: reduce) {
        .chevron {
            transition: none;
        }
    }

    .machines {
        margin-top: 4px;
        padding-left: 12px;
    }

    .machines a {
        height: 44px;
        font-size: 15px;
    }

    .type-toggle {
        height: 40px;
        font-size: 14px;
    }

    .type-machines {
        margin-top: 2px;
        padding-left: 10px;
    }

    .no-machines {
        padding: 8px 14px;
        color: var(--color-text-faint);
        font-size: 14px;
    }

    a:focus-visible,
    button:focus-visible {
        outline: 2px solid var(--color-primary);
        outline-offset: 1px;
    }

    a.active {
        border-color: var(--color-border);
        background: var(--color-background);
        color: var(--color-text);
        font-weight: 600;
    }

    .text {
        flex: 1;
    }

    .badge {
        padding: 2px 8px;
        border-radius: 99px;
        background: var(--color-danger);
        color: #ffffff;
        font-size: 13px;
        font-weight: 600;
    }

    .group-label {
        margin: 0;
        padding: 16px 14px 6px;
        color: var(--color-text-faint);
        font-size: 13px;
        font-weight: 500;
    }

    .account {
        display: flex;
        align-items: center;
        gap: 10px;
        margin-top: auto;
        padding: 10px;
        border: 1px solid var(--color-border);
        border-radius: var(--radius-card);
        background: var(--color-background);
    }

    .who {
        flex: 1;
        min-width: 0;
    }

    .who p {
        margin: 0;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
    }

    .name {
        font-size: 14px;
        font-weight: 600;
    }

    .role {
        color: var(--color-text-muted);
        font-size: 13px;
    }

    .log-out {
        display: flex;
        align-items: center;
        justify-content: center;
        width: 52px;
        height: 52px;
        border: 1px solid var(--color-border);
        border-radius: var(--radius);
        background: var(--color-background);
        color: var(--color-text-nav);
        cursor: pointer;
    }

    .log-out:hover {
        background: var(--color-sidebar);
    }

    /* Small panel pc (1024 wide): only the icons, like the compact menu in Figma */
    @media (max-width: 1100px) {
        aside {
            width: 88px;
        }

        a {
            position: relative;
            justify-content: center;
            padding: 0;
        }

        .text,
        .group-label,
        .who,
        .count,
        .no-machines {
            display: none;
        }

        .group-toggle {
            position: relative;
            justify-content: center;
            padding: 0;
        }

        .chevron {
            position: absolute;
            right: 2px;
            bottom: 2px;
        }

        .machines,
        .type-machines {
            padding-left: 0;
        }

        .type-toggle {
            height: 24px;
        }

        a .badge {
            position: absolute;
            top: 4px;
            right: 4px;
            padding: 0 6px;
        }

        .account {
            justify-content: center;
            padding: 0;
            border: none;
            background: none;
        }
    }
</style>
