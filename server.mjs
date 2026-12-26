import {createServer} from 'node:http';
import {readFileSync} from 'node:fs';
const files = new Map([
  ['/index.html', 'text/html; charset=utf-8', 'no-cache'],
  ['/nunito.woff2', 'font/woff2', 'public, max-age=31536000, immutable'],
  ['/manifest.webmanifest', 'application/manifest+json; charset=utf-8', 'no-cache'],
  ['/sw.js', 'text/javascript; charset=utf-8', 'no-cache'],
  ['/icon.svg', 'image/svg+xml', 'public, max-age=86400'],
  ['/icon-192.png', 'image/png', 'public, max-age=86400'],
  ['/icon-512.png', 'image/png', 'public, max-age=86400'],
  ['/og-image.png', 'image/png', 'public, max-age=86400'],
  ['/OFL.txt', 'text/plain; charset=utf-8', 'no-cache'],
].map(([path, type, cache]) => [path, {type, cache, data: readFileSync(new URL('./dist' + path, import.meta.url))}]));
files.set('/', files.get('/index.html'));
const server = createServer({requestTimeout: 10000, headersTimeout: 8000}, (req, res) => {
  res.setHeader('X-Robots-Tag', 'noindex, nofollow');
  res.setHeader('X-Content-Type-Options', 'nosniff');
  res.setHeader('Referrer-Policy', 'no-referrer');
  res.setHeader('Content-Security-Policy', "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'unsafe-inline'; font-src 'self'; img-src 'self' data:; manifest-src 'self'; worker-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'");
  if (req.method !== 'GET' && req.method !== 'HEAD') return res.writeHead(405, {Allow: 'GET, HEAD'}).end();
  const file = files.get(req.url.split('?')[0]);
  if (!file) return res.writeHead(404).end();
  res.writeHead(200, {'Content-Type': file.type, 'Content-Length': file.data.length, 'Cache-Control': file.cache});
  res.end(req.method === 'HEAD' ? undefined : file.data);
});
server.maxConnections = 128;
const host = process.env.HOST || '127.0.0.1';
const port = Number(process.env.PORT || 8080);
server.listen(port, host, () => {
  console.log(`Кототест запущен на http://${host}:${server.address().port}/`);
});
