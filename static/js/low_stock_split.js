/* global fetch, sessionStorage, window, document */
(function () {
    const LOW_STOCK_SPLIT = {};

    // Escape &, <, >, ", ' — quotes matter for data-* attribute values.
    function escapeHtml(str) {
        if (str === null || str === undefined) return '';
        return String(str).replace(/[&<>"']/g, function (m) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m];
        });
    }

    function _t(key, fallback) {
        if (typeof window.t === 'function') {
            const out = window.t(key);
            if (out && out !== key) return out;
        }
        return fallback || key;
    }

    function categoryTargetPage(category) {
        return (category && category.toLowerCase() === 'screen')
            ? '/products/screens'
            : '/products';
    }

    function batchRow(b) {
        const page = categoryTargetPage(b.category);
        return `
            <li class="low-stock-row"
                data-nav="${page}"
                data-product="${escapeHtml(b.name)}"
                data-category="${escapeHtml(b.category)}"
                data-batch-id="${escapeHtml(String(b.batch_id))}">
                <div class="low-stock-row__info">
                    <strong>${escapeHtml(b.name)}</strong>
                    <span class="low-stock-row__brand">(${escapeHtml(b.brand)})</span>
                    <span class="low-stock-row__meta">
                        Batch #${escapeHtml(String(b.batch_id))} · ${b.remaining_quantity} left · ${escapeHtml(b.category)}
                    </span>
                </div>
                <span class="low-stock-qty">${b.remaining_quantity}</span>
            </li>
        `;
    }

    function productRow(p) {
        const page = categoryTargetPage(p.category);
        const batchLabel = p.batch_count === 1 ? 'batch' : 'batches';
        return `
            <li class="low-stock-row"
                data-nav="${page}"
                data-product="${escapeHtml(p.name)}"
                data-category="${escapeHtml(p.category)}">
                <div class="low-stock-row__info">
                    <strong>${escapeHtml(p.name)}</strong>
                    <span class="low-stock-row__brand">(${escapeHtml(p.brand)})</span>
                    <span class="low-stock-row__meta">
                        ${p.total_remaining} total · ${p.batch_count} ${batchLabel} · ${escapeHtml(p.category)}
                    </span>
                </div>
                <span class="low-stock-qty">${p.total_remaining}</span>
            </li>
        `;
    }

    function renderSection(title, items, renderer, emptyText) {
        return `
            <div class="low-stock-section">
                <p class="low-stock-section-title">${title} (${items.length})</p>
                ${items.length
                    ? `<ul>${items.map(renderer).join('')}</ul>`
                    : `<div class="low-stock-empty">${emptyText}</div>`}
            </div>
        `;
    }

    function renderSplit(data) {
        const bl = data.batch_level   || { low_stock: [], out_of_stock: [] };
        const pl = data.product_level || { low_stock: [], out_of_stock: [] };

        const L = {
            batchLevel:   _t('products.low_stock.batch_level',    '📦 Batch Level'),
            productLevel: _t('products.low_stock.product_level',  '📦 Product Level'),
            lowBatches:   _t('products.low_stock.low_batches',    '⚠️ Low Stock Batches'),
            outBatches:   _t('products.low_stock.out_batches',    '📭 Out of Stock Batches'),
            lowProducts:  _t('products.low_stock.low_products',   '⚠️ Low Stock Products'),
            outProducts:  _t('products.low_stock.out_products',   '📭 Out of Stock Products'),
            none:         _t('products.low_stock.none',           'None'),
        };

        return `
            <div data-panel>
                <h3>${L.batchLevel}</h3>
                ${renderSection(L.lowBatches, bl.low_stock, batchRow, L.none)}
                ${renderSection(L.outBatches, bl.out_of_stock, batchRow, L.none)}
            </div>
            <div data-panel>
                <h3>${L.productLevel}</h3>
                ${renderSection(L.lowProducts, pl.low_stock, productRow, L.none)}
                ${renderSection(L.outProducts, pl.out_of_stock, productRow, L.none)}
            </div>
        `;
    }

    function attachClickHandlers(container) {
        container.querySelectorAll('.low-stock-row').forEach(el => {
            el.addEventListener('click', () => {
                const page = el.dataset.nav;
                const product = el.dataset.product;
                const batchId = el.dataset.batchId;

                try {
                    sessionStorage.setItem('autoOpenProduct', product);
                    sessionStorage.setItem('autoOpenBatches', 'true');
                    if (batchId) {
                        sessionStorage.setItem('autoHighlightBatch', batchId);
                    } else {
                        sessionStorage.removeItem('autoHighlightBatch');
                    }
                } catch (e) {}

                if (window.location.pathname === page) {
                    if (typeof window.triggerAutoOpenInline === 'function') {
                        window.triggerAutoOpenInline();
                    } else {
                        window.location.reload();
                    }
                } else {
                    window.location.href = page;
                }
            });
        });
    }

    async function fetchSplit(category) {
        const url = `/api/low_stock/split?category=${encodeURIComponent(category || 'all')}`;
        const res = await fetch(url, { credentials: 'include' });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const json = await res.json();
        if (!json.success) throw new Error(json.error || 'Unknown error');
        return json;
    }

    LOW_STOCK_SPLIT.init = async function (opts) {
        const root = document.getElementById(opts.rootId);
        if (!root) return;

        const body = document.getElementById('lowStockSplitBody');
        const subtitle = document.getElementById('lowStockSplitSubtitle');
        const category = opts.category || root.dataset.category || 'all';

        try {
            const data = await fetchSplit(category);

            if (body) body.innerHTML = renderSplit(data);

            if (subtitle) {
                const catLabel = category === 'all'
                    ? _t('products.low_stock.cat_all', 'Screens + Accessories')
                    : category;
                subtitle.textContent = `${catLabel} · threshold ≤ ${data.threshold}`;
            }

            attachClickHandlers(root);
        } catch (e) {
            console.warn('Low stock split failed:', e);
            if (body) {
                const errMsg = _t('products.low_stock.error', 'Could not load low stock data.');
                body.innerHTML = `
                    <div class="low-stock-empty low-stock-error">
                        ⚠️ ${errMsg} ${escapeHtml(e.message || '')}
                    </div>`;
            }
        }
    };

    window.LowStockSplit = LOW_STOCK_SPLIT;
})();