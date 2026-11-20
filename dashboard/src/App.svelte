<script>
    import { onMount } from 'svelte'
    import LoginPage from './lib/LoginPage.svelte'

    let health = $state(null)
    let error = $state('')

    /** @type {{ username: string, role: string } | null} */
    let user = $state(null)
    let isCheckingLogin = $state(true)

    async function checkHealth() {
        try {
            const response = await fetch('/health')
            if(!response.ok){
                throw new Error('Bad response')
            }
            health = await response.json()
        } catch{
            error = "Backend not reachable"
        }
    }

    async function checkLogin() {
        try {
            const response = await fetch('/me')
            if (response.ok) {
                user = await response.json()
            }
        } catch {
            user = null
        }
        isCheckingLogin = false
    }

    onMount(() => {
        checkHealth()
        checkLogin()
    })
</script>

{#if isCheckingLogin}
    <p>Checking login...</p>
{:else if user}
    <h1>Green factory</h1>
    <p>Logged in as {user.username} ({user.role})</p>

    {#if error}
        <p>{error}</p>
    {:else if health}
        <p>Backend: {health.status}</p>
        <p>MQTT: {health.mqtt_connected ? 'connected' : 'not connected'}</p>
    {:else}
        <p>Checking backend...</p>
    {/if}
{:else}
    <LoginPage onLoggedIn={(loggedInUser) => (user = loggedInUser)} />
{/if}
