import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
// base './' so the built site works from any folder (and as a static preview)
export default defineConfig({ plugins: [react()], base: './' })
