import {defineConfig} from 'vite';
import {resolve} from 'node:path';
export default defineConfig({base:'./', build:{outDir:resolve(import.meta.dirname,'../app/static/travel-ui'),emptyOutDir:true,rollupOptions:{input:resolve(import.meta.dirname,'src/main.jsx'),output:{entryFileNames:'diary.js',assetFileNames:'[name][extname]'}}}});
