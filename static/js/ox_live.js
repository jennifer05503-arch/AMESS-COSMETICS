/* OxSmart: pending sync, offline readiness, delete cleanup */
(function () {
    'use strict';
    var SALES_KEYS = ['sales_products_cache_accessories', 'sales_products_cache_screens'];
    var ALL_KEYS = SALES_KEYS.concat(['ox_products_accessory', 'ox_products_screen']);
    var byId = function (id) { return document.getElementById(id); };
    var hasDb = function () { return typeof db !== 'undefined' && !!db; };
    var tell = function (type, title, message) {
        window.Notifications.add({ id: 'oxSyncNow', type: type, title: title, message: message, persistent: true });
    };

    async function pending() {
        try { return hasDb() ? await db.pending_ops.where('synced').equals(0).count() : 0; }
        catch (e) { return 0; }
    }

    /* ---------- pending badge + sync button ---------- */
    window.updatePendingBadge = async function () {
        var n = await pending(), badge = byId('pending-badge'), btn = byId('ox-sync-btn');
        if (badge) { badge.style.display = n ? 'inline-block' : 'none'; badge.textContent = n ? n + ' pending' : ''; }
        if (btn) btn.style.display = n ? 'inline-block' : 'none';
    };

    window.oxSyncNow = async function () {
        var btn = byId('ox-sync-btn');
        if (!navigator.onLine) {
            tell('warning', 'You are offline', 'Your changes are safe on this device. Please sync again once you are connected.');
            return;
        }
        if (sessionStorage.getItem('oxSyncInProgress') === 'true') {
            tell('info', 'Sync already running', 'Please give it a moment.');
            return;
        }
        sessionStorage.setItem('oxSyncInProgress', 'true');
        btn.disabled = true; btn.textContent = 'Syncing…';
        try {
            await pushPending();
            var left = await pending();
            if (left) tell('warning', 'Some changes are still waiting', left + ' item(s) could not be sent yet. They are kept on this device. Please try again shortly.');
            else {
                tell('success', 'All synced', 'Your offline changes were saved to the server.');
                if (typeof pullData === 'function') await pullData();
                changed();
                if (window.loadProducts) window.loadProducts();
            }
        } catch (e) {
            console.warn('[sync]', e);
            tell('error', 'Sync not completed', 'Sorry, we could not sync just now. Your changes are still safe on this device. Please try again.');
        } finally {
            sessionStorage.removeItem('oxSyncInProgress');
            btn.disabled = false; btn.textContent = '⟳ Click to sync';
            window.updatePendingBadge();
        }
    };

    /* ---------- keep sales pages and stock ready for offline ---------- */
    async function warm(force) {
        if (!navigator.onLine || !localStorage.getItem('ox_user')) return;
        var last = Number(sessionStorage.getItem('ox_warmed_at') || 0);
        if (!force && Date.now() - last < 300000) return;
        if (await pending()) return;   // never overwrite stock that has unsent sales
        sessionStorage.setItem('ox_warmed_at', String(Date.now()));
        var queries = ['exclude_category=Screen', 'category=Screen'];
        for (var i = 0; i < 2; i++) {
            try {
                var r = await fetch('/api/sales/products?' + queries[i], { credentials: 'include', cache: 'no-store' });
                if (!r.ok || r.redirected) continue;
                var list = await r.json();
                if (Array.isArray(list)) localStorage.setItem(SALES_KEYS[i], JSON.stringify(list));
            } catch (e) {}
        }
        if (navigator.serviceWorker) navigator.serviceWorker.ready.then(function (reg) {
            if (reg.active) reg.active.postMessage({ type: 'CACHE_PAGES', urls: ['/sales', '/sales/screens'] });
        });
    }

    /* ---------- remove a deleted item from every local copy ---------- */
    async function purge(kind, id) {
        function clean(p) {
            var list = p.batches || [];
            var kept = list.filter(function (b) { return Number(b.batch_id || b.id) !== id; });
            if (kept.length !== list.length) {
                p.batches = kept;
                p.stock = kept.reduce(function (s, b) { return s + (b.remaining_quantity || 0); }, 0);
                return true;
            }
            return false;
        }
        ALL_KEYS.forEach(function (key) {
            try {
                var list = JSON.parse(localStorage.getItem(key) || 'null');
                if (!list) return;
                if (kind === 'products') list = list.filter(function (p) { return Number(p.product_id || p.id) !== id; });
                else list.forEach(clean);
                localStorage.setItem(key, JSON.stringify(list));
            } catch (e) {}
        });
        if (!hasDb()) return;
        try {
            if (kind === 'products') {
                await db.products.delete(id);
                await db.batches.where('product_id').equals(id).delete();
            } else {
                await db.batches.delete(id);
                await db.products.toCollection().modify(function (p) { clean(p); });
            }
        } catch (e) { console.warn('[purge]', e); }
    }

    /* ---------- notice every change, refresh what depends on it ---------- */
    var timer, stale = false, typed = false;
    function changed() {
        localStorage.setItem('ox_data_changed', String(Date.now()));   // tells other open tabs
        clearTimeout(timer);
        timer = setTimeout(function () { warm(true); }, 800);
    }
    var realFetch = window.fetch;
    window.fetch = async function (input, opts) {
        var url = typeof input === 'string' ? input : (input && input.url) || '';
        var method = ((opts && opts.method) || (input && input.method) || 'GET').toUpperCase();
        var writes = method !== 'GET' && method !== 'HEAD' && url.indexOf('/api/') !== -1 &&
            !/\/api\/(auth|ai|notifications|sync|settings|app_settings|import)|\/pdf/.test(url);
        var del = method === 'DELETE' && /\/api\/(products|batches)\/(\d+)/.exec(url);
        var res;
        try { res = await realFetch.apply(window, arguments); }
        catch (e) {
            if (del) await purge(del[1], Number(del[2]));   // the page queues it for later sync
            throw e;
        }
        if (res.ok && writes) {
            if (del) await purge(del[1], Number(del[2]));
            changed();
        }
        return res;
    };

    function refreshPage() {
        stale = false;
        if (window.loadProducts) window.loadProducts();
        else if (!typed) location.reload();   // never wipe a half-filled form
    }
    document.addEventListener('input', function () { typed = true; });
    window.addEventListener('storage', function (e) {
        if (e.key !== 'ox_data_changed') return;
        if (document.visibilityState === 'visible') refreshPage(); else stale = true;
    });
    document.addEventListener('visibilitychange', function () {
        if (document.visibilityState !== 'visible') return;
        window.updatePendingBadge();
        if (stale) refreshPage();
        else if (byId('salesPage') && window.loadProducts) window.loadProducts();
    });
    window.addEventListener('pageshow', function (e) { if (e.persisted) refreshPage(); });

    setInterval(window.updatePendingBadge, 4000);
    setTimeout(window.updatePendingBadge, 300);
    setTimeout(warm, 2500);
    window.addEventListener('online', function () { setTimeout(function () { warm(true); }, 5000); });
})();
