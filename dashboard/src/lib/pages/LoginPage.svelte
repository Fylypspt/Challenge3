<script>
    /** @type {{ onLoggedIn: (user: { username: string, role: string }) => void }} */
    let { onLoggedIn } = $props()

    let username = $state('')
    let password = $state('')
    let errorMessage = $state('')
    let isSending = $state(false)

    /** @param {SubmitEvent} event */
    async function logIn(event) {
        event.preventDefault()
        errorMessage = ''
        isSending = true
        try {
            const response = await fetch('/login', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ username, password }),
            })
            const data = await response.json()
            if (response.ok) {
                onLoggedIn(data)
            } else {
                errorMessage = data.detail ?? 'Logging in did not work, try again'
                password = ''
            }
        } catch {
            errorMessage = 'Backend not reachable, check that FastAPI is running'
        }
        isSending = false
    }
</script>

<main>
    <form onsubmit={logIn}>
        <h1>Log in</h1>
        {#if errorMessage}
            <p class="error" role="alert">{errorMessage}</p>
        {/if}
        <div class="field">
            <label for="username">Username</label>
            <input type="text" id="username" bind:value={username} autocomplete="username" required>
        </div>
        <div class="field">
            <label for="pw">Password</label>
            <input
                type="password"
                id="pw"
                bind:value={password}
                autocomplete="current-password"
                required
                class:invalid={errorMessage}
                aria-invalid={errorMessage ? 'true' : undefined}
            >
        </div>
        <button type="submit" disabled={isSending}>{isSending ? 'Logging in...' : 'Log in'}</button>
        <p class="hint">Forgot your password? Ask your manager to reset it.</p>
    </form>
</main>

<style>
    main {
        display: flex;
        justify-content: center;
        align-items: center;
        min-height: 100vh;
        padding: 24px;
    }

    form {
        display: flex;
        flex-direction: column;
        gap: 20px;
        width: 100%;
        max-width: 460px;
        padding: 40px;
        border: 1px solid var(--color-border);
        border-radius: var(--radius-card);
        background: var(--color-background);
    }

    h1 {
        margin: 0;
        font-size: 26px;
        font-weight: 600;
    }

    .error {
        margin: 0;
        padding: 14px;
        border-radius: var(--radius);
        background: var(--color-danger-background);
        color: var(--color-danger);
        font-size: 15px;
        font-weight: 500;
    }

    .field {
        display: flex;
        flex-direction: column;
        gap: 6px;
    }

    label {
        font-size: 14px;
        font-weight: 500;
    }

    input {
        height: var(--height-input);
        padding: 0 16px;
        border: 1px solid var(--color-border-input);
        border-radius: var(--radius);
        background: var(--color-background);
        color: var(--color-text);
        font: inherit;
        font-size: 17px;
    }

    input:focus-visible {
        outline: 2px solid var(--color-primary);
        outline-offset: 1px;
    }

    input.invalid {
        border: 2px solid var(--color-danger);
    }

    button {
        height: var(--height-button);
        padding: 0 24px;
        border: none;
        border-radius: var(--radius);
        background: var(--color-primary);
        color: #ffffff;
        font: inherit;
        font-size: 17px;
        font-weight: 600;
        cursor: pointer;
    }

    button:hover {
        filter: brightness(1.1);
    }

    button:focus-visible {
        outline: 2px solid var(--color-primary);
        outline-offset: 2px;
    }

    button:disabled {
        opacity: 0.7;
        cursor: wait;
    }

    .hint {
        margin: 0;
        color: var(--color-text-muted);
        font-size: 14px;
    }
</style>
