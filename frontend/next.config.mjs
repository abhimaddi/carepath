// Public origins are fixed at build time. Normalize only explicit local aliases;
// production hostnames and the API's credentialed CORS policy remain unchanged.
const canonical = process.env.PUBLIC_APP_ORIGIN
  ? new URL(process.env.PUBLIC_APP_ORIGIN)
  : null;
const aliases = ['localhost', '127.0.0.1'];
export default {
  distDir: process.env.NEXT_DIST_DIR || '.next',
  async redirects() {
    if (!canonical || !aliases.includes(canonical.hostname)) return [];
    return aliases.filter(host => host !== canonical.hostname).map(host => ({
      source: '/:path*',
      has: [{ type: 'host', value: host.replaceAll('.', '\\.') }],
      destination: `${canonical.origin}/:path*`,
      permanent: false,
    }));
  },
};
