/* ============================================================
   AMESS COSMETICS — display labels (frontend only)

   1. Category names: rewrites Accessories / Accessory / Screens / Screen
      with the names saved in Settings (window.CAT_LABELS, printed by base.html).
   2. Example wording: the pages ship with phone-shop examples
      ("samsung screen", "Screen name"...). These are shown as
      cosmetics examples instead.

   Works on server-rendered text AND on content the pages draw later.
   It never touches input/textarea values or <option value>, so what is
   saved to the database and what the filters use stay unchanged
   (the first category is still stored as typed / "Accessory", the second
   is still stored as "Screen").

   Opt out of rewriting with data-no-cat-swap on any element.
   ============================================================ */
(function () {
    'use strict';
    if (window.__AMESS_CAT_LABELS) return;
    window.__AMESS_CAT_LABELS = true;

    var L  = window.CAT_LABELS || {};
    var al = String(L.al || 'Accessories').trim();
    var sl = String(L.sl || 'Screens').trim();

    // Names like "Lotions & Sprays" keep the same form for singular.
    function singular(w) {
        if (/[&,+]|\band\b/i.test(w)) return w;
        if (/ies$/i.test(w)) return w.replace(/ies$/i, 'y');
        if (/s$/i.test(w) && !/ss$/i.test(w)) return w.slice(0, -1);
        return w;
    }
    var alS = singular(al);
    var slS = singular(sl);

    // Page scripts read these (e.g. "Add " + CAT_LABELS.sl + " Purchase").
    window.CAT_LABELS = { al: al, sl: sl, alSing: alS, slSing: slS };

    /* Is `name` the OTHER category? Used by the first category's input,
       which accepts any text except the second category. */
    window.isScreenCategoryName = function (name) {
        var n = String(name || '').trim().toLowerCase();
        if (!n) return false;
        return [ 'screen', 'screens', sl, slS ].some(function (x) {
            return x && String(x).toLowerCase() === n;
        });
    };

    var labelsCustom = !(al === 'Accessories' && sl === 'Screens');

    /* ---------- 1. example wording ---------- */
    var PHRASES = [
        [/samsung screen/gi,                 'shea butter'],
        [/king earphone/gi,                  'body spray'],
        [/\bScreen name\b/g,                 'Product name'],
        [/\bAccessories (?:&|and) Phones\b/gi, function () { return al; }]
    ];

    /* ---------- 2. category names ---------- */
    function esc(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }

    var keep = [al, sl, alS, slS]
        .filter(function (v, i, a) { return v && a.indexOf(v) === i; })
        .sort(function (a, b) { return b.length - a.length; })
        .map(esc).join('|');
    // labels already in place are matched first so they are never re-swapped
    var RX = new RegExp('(' + keep + ')|\\b(accessories|accessory|screens|screen)\\b', 'gi');
    var MAP = { accessories: al, accessory: alS, screens: sl, screen: slS };

    function matchCase(src, rep) {
        if (src.length > 1 && src === src.toUpperCase()) return rep.toUpperCase();
        if (src === src.toLowerCase()) return rep.toLowerCase();
        return rep;
    }

    var QUICK = /accessor|screen|samsung|king earphone|phones/i;

    function swap(str) {
        if (!str || !QUICK.test(str)) return str;
        var out = str;
        for (var i = 0; i < PHRASES.length; i++) out = out.replace(PHRASES[i][0], PHRASES[i][1]);
        if (labelsCustom) {
            out = out.replace(RX, function (m, kept, word) {
                if (kept) return m;
                return matchCase(word, MAP[word.toLowerCase()]);
            });
        }
        return out;
    }

    var SKIP = 'script,style,textarea,noscript,[data-no-cat-swap],[contenteditable="true"]';
    var written = new WeakMap();   // node -> last value we wrote (prevents loops)

    function doText(node) {
        var p = node.parentElement;
        if (!p || p.closest(SKIP)) return;
        var v = node.nodeValue;
        if (written.get(node) === v) return;
        var nv = swap(v);
        if (nv !== v) { written.set(node, nv); node.nodeValue = nv; }
    }
    function doAttrs(el) {
        if (el.closest && el.closest('[data-no-cat-swap]')) return;
        ['placeholder', 'title', 'aria-label'].forEach(function (a) {
            var v = el.getAttribute && el.getAttribute(a);
            if (!v) return;
            var nv = swap(v);
            if (nv !== v) el.setAttribute(a, nv);
        });
    }
    function doTree(root) {
        if (!root) return;
        if (root.nodeType === 3) { doText(root); return; }
        if (root.nodeType !== 1) return;
        if (root.closest && root.closest('[data-no-cat-swap]')) return;
        var w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null);
        var n;
        while ((n = w.nextNode())) doText(n);
        if (root.matches && root.matches('[placeholder],[title],[aria-label]')) doAttrs(root);
        var els = root.querySelectorAll('[placeholder],[title],[aria-label]');
        for (var i = 0; i < els.length; i++) doAttrs(els[i]);
    }

    var queue = new Set();
    var scheduled = false;
    function flush() {
        scheduled = false;
        var items = Array.from(queue);
        queue.clear();
        items.forEach(function (n) { if (n.isConnected !== false) doTree(n); });
    }
    function enqueue(n) {
        queue.add(n);
        if (!scheduled) { scheduled = true; requestAnimationFrame(flush); }
    }

    function start() {
        doTree(document.body);
        var t = swap(document.title);
        if (t !== document.title) document.title = t;

        new MutationObserver(function (muts) {
            for (var i = 0; i < muts.length; i++) {
                var m = muts[i];
                if (m.type === 'childList') {
                    for (var j = 0; j < m.addedNodes.length; j++) enqueue(m.addedNodes[j]);
                } else {
                    enqueue(m.target);
                }
            }
        }).observe(document.body, {
            childList: true, subtree: true, characterData: true,
            attributes: true, attributeFilter: ['placeholder', 'title', 'aria-label']
        });
    }

    window.applyCatLabels = doTree;
    window.catSwap = swap; 

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
    else start();
})();