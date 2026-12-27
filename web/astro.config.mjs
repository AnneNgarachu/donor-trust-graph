import { defineConfig } from 'astro/config';
import react from '@astrojs/react';
import { fileURLToPath } from 'node:url';

const webRoot = fileURLToPath(new URL('.', import.meta.url));

// The app may only import from its own folder (and installed packages), so
// research data elsewhere in the repository cannot be bundled.
const publicationBoundary = {
  name: 'publication-boundary',
  enforce: 'pre',
  async resolveId(source, importer, options) {
    if (!importer) return null;
    const resolved = await this.resolve(source, importer, { ...options, skipSelf: true });
    const id = resolved?.id?.split('?')[0].replaceAll('\\', '/');
    if (id && /\/(experiments|data\/publication)\//.test(id)) {
      this.error(`Publication boundary: ${importer} may not import ${source}`);
    }
    return null;
  },
};

export default defineConfig({
  integrations: [react()],
  devToolbar: { enabled: false },
  vite: {
    plugins: [publicationBoundary],
    server: { fs: { strict: true, allow: [webRoot] } },
  },
});
