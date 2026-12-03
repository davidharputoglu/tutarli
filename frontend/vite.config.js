// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 David HARPUTOGLU
import { defineConfig } from 'vite';
import { svelte } from '@sveltejs/vite-plugin-svelte';

// L'interface compilée va directement dans le paquet Python (servie par FastAPI).
// Noms de fichiers fixes : une mise à jour remplace les mêmes fichiers au lieu d'en ajouter.
export default defineConfig({
  plugins: [svelte()],
  build: {
    outDir: '../backend/vdf/static',
    emptyOutDir: true,
    chunkSizeWarningLimit: 800,
    rollupOptions: {
      output: {
        entryFileNames: 'assets/app.js',
        chunkFileNames: 'assets/[name].js',
        assetFileNames: (info) => (info.names?.[0]?.endsWith('.css') ? 'assets/app.css' : 'assets/[name][extname]'),
      },
    },
  },
  server: { proxy: { '/api': 'http://127.0.0.1:8470' } },
});
