import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwind from '@tailwindcss/vite'

// La porte ne sert que la racine de gb/web : noms fixes, à plat, à côté de l'ancienne interface.
export default defineConfig({
  base: './',
  plugins: [react(), tailwind()],
  build: {
    outDir: '../gb/web', emptyOutDir: false, assetsDir: '', assetsInlineLimit: 0, modulePreload: false, target: 'es2023', chunkSizeWarningLimit: 900,
    rolldownOptions: {
      input: 'nouvelle.html',
      output: {
        entryFileNames: 'nouvelle.js', chunkFileNames: 'nouvelle-[name].js',
        assetFileNames: (a) => (a.names?.[0]?.endsWith('.woff2') ? (a.names[0].startsWith('figtree') ? 'nouvelle-police.woff2' : 'nouvelle-[name].woff2') : 'nouvelle[extname]'),
      },
    },
  },
})
