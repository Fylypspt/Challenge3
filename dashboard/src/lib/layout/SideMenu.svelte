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

    let mainItems = $derived([
        { path: '/overview', label: 'Overview', icon: 'overview' },
        ...machines.map((machine) => ({
            path: `/machines/${machine.machine_id}`,
            label: machineName(machine.machine_id),
            icon: machine.machine_type === 'furnace' ? 'furnace' : 'conveyor',
        })),
        { path: '/alerts', label: 'Alerts', icon: 'alerts' },
        { path: '/history', label: 'History', icon: 'history' },
    ])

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
            {#each mainItems as link (link.path)}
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
        <button type="button" onclick={onLogOut} aria-label="Log out" title="Log out">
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

    a:hover {
        background: var(--color-background);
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

    button {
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

    button:hover {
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
        .who {
            display: none;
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
