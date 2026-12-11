import fs from 'node:fs'
import path from 'node:path'
import { defineConfig } from 'vite'

// Connects Vite to Venom. While `npm run dev` runs, it writes the dev server's address to
// public/hot, which is how @vite knows to load from it, and it reloads the browser when a
// view, a route or a translation changes. `npm run build` writes the finished files and
// their manifest to public/build.
function venom({ input, refresh = ['resources/views', 'routes', 'lang'] }) {
    const hotFile = path.resolve('public/hot')
    return {
        name: 'venom',
        config: (userConfig, { command }) => ({
            base: command === 'build' ? '/build/' : '',
            publicDir: false,
            build: {
                manifest: 'manifest.json',
                outDir: 'public/build',
                emptyOutDir: true,
                rollupOptions: { input },
            },
            server: {
                strictPort: true,
                origin: userConfig.server?.origin ?? `http://localhost:${userConfig.server?.port ?? 5173}`,
            },
        }),
        configureServer(server) {
            server.httpServer?.once('listening', () => fs.writeFileSync(hotFile, server.config.server.origin))
            process.on('exit', () => fs.rmSync(hotFile, { force: true }))
            for (const signal of ['SIGINT', 'SIGTERM', 'SIGHUP']) {
                process.on(signal, () => process.exit())
            }
            const watched = refresh.map((folder) => path.resolve(folder))
            server.watcher.add(watched)
            server.watcher.on('change', (file) => {
                if (watched.some((folder) => path.resolve(file).startsWith(folder))) {
                    server.ws.send({ type: 'full-reload', path: '*' })
                }
            })
        },
    }
}

export default defineConfig({
    plugins: [
        venom({ input: ['resources/css/app.css', 'resources/js/app.js'] }),
    ],
})
