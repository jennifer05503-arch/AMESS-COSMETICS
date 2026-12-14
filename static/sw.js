// static/sw.js
// ============================================================
//  OX Smart POS Service Worker
//
//  Caching strategy:
//    /api/*          → pass-through (never cached here; Dexie handles offline)
//    HTML pages      → STALE-WHILE-REVALIDATE (cached page shows instantly,
//                      refreshed in the background for the next visit)
//    /static/js|css  → STALE-WHILE-REVALIDATE (URLs carry ?v=APP_VERSION, so a
//                      release always fetches fresh files)
//    /login,/logout  → network only; also wipes cached pages (shared devices)
//    icons/fonts/img → cache-first with background refresh
//
//  Bump CACHE_NAME whenever the SW logic itself changes; the activate
//  handler deletes any cache whose name doesn't match, so old stale
//  HTML can never be served after a version bump.
//
//  UPDATE FLOW:
//    A new SW installs in the "waiting" state (NO skipWaiting in install).
//    base.html detects it and shows the gold update banner. Only when the
//    user clicks "Update now" does the client send SKIP_WAITING, which
//    activates the new SW and reloads the page. This sequencing is what
//    prevents the controllerchange↔page-reload race that blanked pages.
// ============================================================

// ⚠️ INCREMENT ON EVERY SW LOGIC CHANGE
const CACHE_NAME = 'oxsmart-v9.4.0';
const FONT_CACHE = 'oxsmart-fonts-v1';

const PRECACHE_ASSETS = [
  '/static/css/style.css',
  '/static/css/tailwind.min.css',
  '/static/css/all.min.css',
  '/static/js/env.js',
  '/static/js/ox_live.js',
  '/static/js/dexie.min.js',
  '/static/js/cat_labels.js',
  '/static/js/db.js',
  '/static/js/sync.js',
  '/static/js/offline.js',
  '/static/js/data/remote.js',
  '/static/js/data/local.js',
  '/static/js/data/provider.js',
  '/static/manifest.json',
  '/static/icons/icon-192.png',
  '/static/icons/icon-512.png',
];

// Paths that should ALWAYS hit the network first
const NETWORK_FIRST_PREFIXES = ['/static/js/', '/static/css/'];

// Paths the SW should never intercept (backend handles its own offline)
const NEVER_CACHE_PREFIXES = ['/api/'];


// Delete every cached HTML page (anything outside /static/ and /api/).
async function clearCachedPages() {
  try {
    const cache = await caches.open(CACHE_NAME);
    const keys = await cache.keys();
    await Promise.all(keys.filter(r => {
      const p = new URL(r.url).pathname;
      return !p.startsWith('/static/') && !p.startsWith('/api/');
    }).map(r => cache.delete(r)));
  } catch (e) {}
}


// ===== OFFLINE SCREEN (page not saved on this device yet) =====
function offlinePage() {
  return new Response(`<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>Offline · OxSmart POS</title>
<style>
:root{color-scheme:light;--bg:#F7F4EC;--card:#fff;--text:#231C0F;--soft:#6E6348;--line:#E9E1CD;--tint:#F4EEDD}
html[data-theme=dark]{color-scheme:dark;--bg:#0E0C08;--card:#1A150E;--text:#EFE6D0;--soft:#B3A482;--line:#34291A;--tint:#2A2216}
*{box-sizing:border-box;margin:0;padding:0}
body{min-height:100vh;display:flex;align-items:center;justify-content:center;padding:20px;background:var(--bg);color:var(--text);font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
main{width:100%;max-width:420px;background:var(--card);border:1px solid var(--line);border-top:4px solid #C8A24A;border-radius:22px;padding:32px 24px;text-align:center;box-shadow:0 20px 50px rgba(40,28,6,.16)}
.icon{width:76px;height:76px;margin:0 auto 18px;border-radius:50%;background:var(--tint);display:flex;align-items:center;justify-content:center}
h1{font-size:1.45rem;margin-bottom:8px}
p{color:var(--soft);line-height:1.55;font-size:.95rem}
.tip{margin:18px 0;padding:12px 14px;background:var(--tint);border-radius:12px;text-align:left;font-size:.86rem}
.row{display:flex;gap:10px}
button,a{font:inherit;font-weight:700;border-radius:12px;padding:12px 14px;cursor:pointer;text-decoration:none}
button{flex:1;border:1px solid var(--line);background:var(--card);color:var(--text)}
button.main{border:0;background:linear-gradient(135deg,#E6C878,#C8A24A 55%,#A98433);color:#1A1408}
button:focus-visible,a:focus-visible{outline:3px solid #C8A24A;outline-offset:2px}
#saved{margin-top:22px;display:none}
#list{display:flex;flex-wrap:wrap;gap:8px;justify-content:center;margin-top:10px}
a{background:var(--tint);color:var(--text);font-size:.85rem}
</style></head><body><main>
<div class="icon"><svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="#C8A24A" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M2 8.8a15 15 0 0 1 20 0M5.5 12.5a10 10 0 0 1 13 0M9 16a5 5 0 0 1 6 0M12 19.5h.01M3 3l18 18"/></svg></div>
<h1>You are offline</h1>
<p>This page is not saved on this device yet, so it cannot open without internet.</p>
<div class="tip"><b>Tip:</b> while you are online, visit the pages you use often. They will then stay available when the internet drops.</div>
<div class="row">
<button type="button" id="back">← Back</button>
<button type="button" class="main" id="retry">Try again</button>
</div>
<div id="saved"><p>Ready to use offline now:</p><div id="list"></div></div>
</main>
<script>
(function(){
  var pref='auto';
  try{pref=JSON.parse(localStorage.getItem('ox_app_settings')).theme||'auto'}catch(e){}
  var h=new Date().getHours();
  var dark=pref==='dark'||(pref==='auto'&&(h<6||h>=18))||(pref==='system'&&matchMedia('(prefers-color-scheme: dark)').matches);
  document.documentElement.setAttribute('data-theme',dark?'dark':'light');
  document.getElementById('back').onclick=function(){ if(history.length>1) history.back(); else location.href='/sales'; };
  document.getElementById('retry').onclick=function(){ location.reload(); };
  addEventListener('online',function(){ location.reload(); });
  if(!window.caches) return;
  [['/sales','Sales'],['/sales/screens','Sales 2'],['/products','Products'],['/products/screens','Products 2']].forEach(function(p){
    caches.match(p[0]).then(function(hit){
      if(!hit) return;
      var a=document.createElement('a'); a.href=p[0];
      var t=p[1];
      if(t==='Sales 2') t='Sales (category 2)';
      if(t==='Products 2') t='Products (category 2)';
      a.textContent=t;
      document.getElementById('list').appendChild(a);
      document.getElementById('saved').style.display='block';
    });
  });
})();
</script></body></html>`, { status: 503, headers: { 'Content-Type': 'text/html; charset=utf-8' } });
}


// ===== INSTALL =====
// ⚠️ NO skipWaiting() HERE — install leaves this worker in the "waiting"
// state so base.html can show the update banner. The actual activation
// happens via the SKIP_WAITING message handler at the bottom of this file,
// triggered only when the user clicks "Update now".
self.addEventListener('install', event => {
  event.waitUntil(
    caches.open(CACHE_NAME).then(cache => {
      console.log('[SW] pre-caching static assets');
      // Don't fail install if one asset 404s
      return Promise.allSettled(
        PRECACHE_ASSETS.map(url =>
          cache.add(url).catch(err =>
            console.warn('[SW] precache miss:', url, err && err.message)
          )
        )
      );
    })
    // NOTE: no .then(() => self.skipWaiting()) — see comment above.
  );
});


// ===== ACTIVATE =====
// Deletes every cache that isn't the current CACHE_NAME. This is what
// guarantees a version bump clears stale HTML on next page load.
self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys().then(names =>
      Promise.all(
        names.filter(n => n !== CACHE_NAME && n !== FONT_CACHE).map(n => {
          console.log('[SW] deleting old cache:', n);
          return caches.delete(n);
        })
      )
    ).then(() => self.clients.claim())
  );
});


// ===== FETCH =====
self.addEventListener('fetch', event => {
  // SW_BYPASS_VIEWS_V1 — never intercept shell view HTML
  try { const _u = new URL(event.request.url); if (_u.pathname.indexOf('/views/') !== -1) { return; } } catch(e) {}
  const req = event.request;
  const url = new URL(req.url);

  // Google Fonts: keep a copy so the chosen font still works offline
  if (req.method === 'GET' && /^fonts\.(googleapis|gstatic)\.com$/.test(url.hostname)) {
    event.respondWith(
      caches.open(FONT_CACHE).then(async cache => {
        const hit = await cache.match(req);
        if (hit) return hit;
        const res = await fetch(req);
        if (res.ok || res.type === 'opaque') cache.put(req, res.clone()).catch(() => {});
        return res;
      })
    );
    return;
  }

  // Only handle same-origin GETs
  if (req.method !== 'GET') return;
  if (url.origin !== location.origin) return;

  // ----- /api/ : pass through. On failure return a real JSON Response -----
  if (NEVER_CACHE_PREFIXES.some(p => url.pathname.startsWith(p))) {
    event.respondWith(
      fetch(req).catch(() =>
        new Response(
          JSON.stringify({ error: 'offline', message: 'Network unavailable' }),
          { status: 503, headers: { 'Content-Type': 'application/json' } }
        )
      )
    );
    return;
  }

  // ----- Auth pages: never cached. Wipe cached HTML so the next user on a
  //       shared device can never be shown the previous user's pages. -----
  if (/^\/(login|logout)(\/|$)/.test(url.pathname)) {
    event.respondWith(
      (navigator.onLine ? clearCachedPages() : Promise.resolve()).then(() => fetch(req)).catch(() => offlinePage())
    );
    return;
  }

  // ----- /static/js/ and /static/css/ : stale-while-revalidate -----
  if (NETWORK_FIRST_PREFIXES.some(p => url.pathname.startsWith(p))) {
    event.respondWith(
      caches.open(CACHE_NAME).then(async cache => {
        const cached = await cache.match(req);
        const network = fetch(req).then(res => {
          if (res && res.ok && !res.redirected) cache.put(req, res.clone()).catch(() => {});
          return res;
        });
        if (cached) {
          event.waitUntil(network.catch(() => {}));
          return cached;
        }
        try {
          return await network;
        } catch (e) {
          // Offline and this exact URL isn't cached: any version beats none
          const any = await cache.match(req, { ignoreSearch: true });
          return any || new Response('/* offline */', {
            status: 503,
            headers: { 'Content-Type': 'text/plain' }
          });
        }
      })
    );
    return;
  }

  // ----- HTML pages : stale-while-revalidate -----
  // A cached page is shown instantly (this is what makes PWA navigation feel
  // immediate); the network copy refreshes the cache for the next visit.
  // Redirected responses are never cached (a redirected response can't be
  // served to a navigation).
  const accept = req.headers.get('accept') || '';
  if (accept.includes('text/html')) {
    event.respondWith(
      caches.open(CACHE_NAME).then(async cache => {
        const cached = await cache.match(req);
        const network = fetch(req).then(res => {
          if (res && res.ok && res.type === 'basic' && !res.redirected) {
            cache.put(req, res.clone()).catch(() => {});
          }
          return res;
        });
        if (cached) {
          event.waitUntil(network.catch(() => {}));
          return cached;
        }
        try {
          return await network;
        } catch (e) {
          const any = await cache.match(url.pathname);
          if (any) return any;
          return offlinePage();
        }
      })
    );
    return;
  }

  // ----- Everything else (icons, fonts, images) : cache-first -----
  event.respondWith(
    caches.match(req).then(cached => {
      if (cached) {
        event.waitUntil(
          fetch(req)
            .then(res => {
              if (res && res.ok && res.type === 'basic') {
                return caches.open(CACHE_NAME).then(c => c.put(req, res.clone()));
              }
            })
            .catch(() => {})
        );
        return cached;
      }

      return fetch(req)
        .then(res => {
          if (res && res.ok && res.type === 'basic') {
            const clone = res.clone();
            caches.open(CACHE_NAME).then(c => c.put(req, clone)).catch(() => {});
          }
          return res;
        })
        .catch(() => new Response('Offline', { status: 503 }));
    })
  );
});


// ===== MESSAGE HANDLER – cache pages on demand + update control =====
// base.html sends type 'CACHE_ALL_PAGES' (older code may send 'CACHE_PAGES').
// The update flow sends type 'SKIP_WAITING' to force this waiting SW to
// activate immediately so the client can reload onto the new version.
self.addEventListener('message', event => {
  const type = event.data && event.data.type;

  /* ===== UPDATE FLOW =====
     Called from base.html when the user clicks "Update now".
     skipWaiting() makes this worker the active one right away; the page's
     controllerchange listener then triggers a single reload onto the new
     version. No other message types are affected. */
  if (type === 'SKIP_WAITING') {
    self.skipWaiting();
    return;
  }

  if (type !== 'CACHE_PAGES' && type !== 'CACHE_ALL_PAGES') return;

  const urls = event.data.urls || [];
  if (!urls.length) return;

  event.waitUntil(
    caches.open(CACHE_NAME).then(async cache => {
      for (const url of urls) {
        try {
          const res = await fetch(url, { credentials: 'include' });
          if (res && res.ok && !res.redirected) {
            await cache.put(url, res);
            console.log('[SW] cached page:', url);
          } else {
            console.warn('[SW] failed to cache page:', url, res && res.status);
          }
        } catch (err) {
          console.warn('[SW] error caching page:', url, err && err.message);
        }
      }
      console.log('[SW] page pre-caching complete');
    })
  );
});