<script>
    /** @import { Machine, User } from './lib/data/types.js' */
    import { onMount } from 'svelte'
    import SideMenu from './lib/layout/SideMenu.svelte'
    import AlertsPage from './lib/pages/AlertsPage.svelte'
    import AuditLogPage from './lib/pages/AuditLogPage.svelte'
    import HistoryPage from './lib/pages/HistoryPage.svelte'
    import LoginPage from './lib/pages/LoginPage.svelte'
    import MachinePage from './lib/pages/MachinePage.svelte'
    import OverviewPage from './lib/pages/OverviewPage.svelte'
    import PlaceholderPage from './lib/pages/PlaceholderPage.svelte'
    import SettingsPage from './lib/pages/SettingsPage.svelte'
    import { HttpError, getJson, postJson } from './lib/data/api.js'
    import { clearLive, live, seedStatuses, startLive } from './lib/data/live.svelte.js'

    const MANAGER_PAGES = ['/settings', '/audit-log']

    let user = $state(/** @type {User | null} */ (null))
    let isCheckingLogin = $state(true)

    /** @type {Machine[]} */
    let machines = $state([])
    let isLoadingMachines = $state(true)

    // The page is in the address after the #, like #/overview, so the back button works
    let currentPath = $state(readPath())

    function readPath() {
        return window.location.hash.slice(1) || '/overview'
    }

    let page = $derived(MANAGER_PAGES.includes(currentPath) && user?.role !== 'manager' ? '/overview' : currentPath)

    let openAlertCount = $derived(Object.keys(live.alerts).length)
    let machineOnPage = $derived(
        page.startsWith('/machines/') ? machines.find((machine) => `/machines/${machine.machine_id}` === page) : undefined,
    )

    let isServerUnreachable = $state(false)

    async function checkLogin() {
        try {
            user = await getJson('/me')
        } catch (error) {
            // Only a 401 means logged out. Anything else means FastAPI can't be reached yet, so try again.
            if (!(error instanceof HttpError && error.status === 401)) {
                isServerUnreachable = true
                setTimeout(checkLogin, 3000)
                return
            }
            user = null
        }
        isServerUnreachable = false
        isCheckingLogin = false
    }

    let lastQuietReloadAt = 0

    /** @param {{ quiet?: boolean }} [options] quiet: keep showing the current list while it loads */
    async function loadMachines({ quiet = false } = {}) {
        if (!quiet) isLoadingMachines = true
        try {
            machines = await getJson('/machines')
            seedStatuses(machines)
        } catch {
            if (!quiet) machines = []
        }
        isLoadingMachines = false
    }

    // A machine that sends data but isn't in the list is new (for example the first machine
    // after an empty start). Load the list again so it shows without reloading the page.
    $effect(() => {
        if (!user || isLoadingMachines) return
        const known = new Set(machines.map((machine) => machine.machine_id))
        // Only real data counts (it has a time): an "offline" message can be about a machine that never sent data
        const hasNewMachine = Object.values(live.statuses).some((status) => status.ts && !known.has(status.machine_id))
        if (hasNewMachine && Date.now() - lastQuietReloadAt > 5000) {
            lastQuietReloadAt = Date.now()
            loadMachines({ quiet: true })
        }
    })

    function loggedOut() {
        clearLive()
        user = null
        machines = []
    }

    async function logOut() {
        try {
            await postJson('/logout')
        } catch {
            // Logged out on this screen anyway, the login cookie also expires by itself
        }
        loggedOut()
    }

    onMount(() => {
        checkLogin()
        const followAddress = () => (currentPath = readPath())
        window.addEventListener('hashchange', followAddress)
        return () => window.removeEventListener('hashchange', followAddress)
    })

    // Start the live data when someone logs in, stop it when they log out
    $effect(() => {
        if (!user) return
        loadMachines()
        startLive(loggedOut)
        return () => clearLive()
    })
</script>

{#if isCheckingLogin}
    <p class="checking">
        {isServerUnreachable ? 'Can’t reach the server, trying again...' : 'Checking login...'}
    </p>
{:else if user}
    <div class="layout">
        <SideMenu {user} {machines} currentPath={page} {openAlertCount} onLogOut={logOut} />
        <main>
            {#if page === '/overview'}
                <OverviewPage {machines} {isLoadingMachines} />
            {:else if machineOnPage}
                {#key machineOnPage.machine_id}
                    <MachinePage
                        machineId={machineOnPage.machine_id}
                        machineType={machineOnPage.machine_type}
                        canWakeHere={user.is_local_network ?? false}
                    />
                {/key}
            {:else if page.startsWith('/machines/') && isLoadingMachines}
                <p class="checking">Loading...</p>
            {:else if page === '/alerts'}
                <AlertsPage {machines} />
            {:else if page === '/history'}
                <HistoryPage {machines} />
            {:else if page === '/settings'}
                <SettingsPage {machines} />
            {:else if page === '/audit-log'}
                <AuditLogPage {machines} />
            {:else}
                <PlaceholderPage title="Page not found" />
            {/if}
        </main>
    </div>
{:else}
    <LoginPage onLoggedIn={(loggedInUser) => (user = loggedInUser)} />
{/if}

<style>
    .layout {
        display: flex;
        min-height: 100vh;
    }

    main {
        flex: 1;
        min-width: 0;
        padding: 28px;
    }

    .checking {
        padding: 28px;
        color: var(--color-text-muted);
    }
</style>
