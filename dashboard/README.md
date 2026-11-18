# Green Factory dashboard

The website for the panel pc. Built with Svelte, plain CSS and Chart.js. It gets all its data from the FastAPI backend in `../backend`.

## Run it on your own computer

Start Mosquitto, FastAPI and (if you have no ESP32s) the simulator first, see `../backend/README.md`. Then:

```bash
cd dashboard
npm install
npm run dev
```

Open http://localhost:5173. The paths of the backend (`/login`, `/stream`, `/machines` and so on) are passed on to FastAPI on port 8000, see `vite.config.js`.
