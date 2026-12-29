/**
 * TOUCH-OPTIMIZED POS - Split layout: Left products + Right cart + Bottom keyboard
 * For 10" tablet - fast, two-tap add to cart
 */

// --- STATE ---
let cart = {};
let saleType = 'menudeo';
let transferInfoCache = null;
let transferStores = [];
let localStoreId = null;
let transferSourceId = null;
let transferTargetId = null;
let pendingTransferCallback = null;
let lastTransferOrderId = null;
let transferGuideState = {
  active: false,
  skipped: false,
  phase: 'setup',
  setupStep: 0,
  startedAt: 0,
  timer: null,
  targetEl: null,
  tooltip: null,
  hand: null,
  stepEl: null,
  textEl: null,
  nextBtn: null,
  listenersBound: false,
};
let clientId = null;
let clientName = null;
let clientWallet = 0;
let saleStarted = false;
let sessionKey = '';
let lastAddedId = null;
let currentDespieceConfig = null;
let pendingDespieceAdd = null; // {product, qty} waiting for a conversion
let scannerConnected = true;
let scannerPollTimer = null;
let currentMode = 'sale'; // 'sale' | 'devolucion' | 'cotizacion'

// Return state
let returnSaleData = null;
let returnMode = null; // null | 'ticket' | 'noticket'

// New state for keyboard + selection
let searchQuery = '';
let selectedProductId = null;
let selectedProductData = null;
let keyboardMode = 'search'; // 'search' | 'quantity'
let qtyValue = '1';
let keyboardVisible = true;
let searchDebounce = null;
let lastKbKeyTime = 0;

// Barcode scanner debounce
let lastScannedCode = '';
let lastScannedTime = 0;
let scanDebounceMs = 1500;

// Barcode detection buffer (USB wedge scanner)
let barcodeBuf = '';
let barcodeBufTimer = 0;

// Local search index (downloaded at page load) + stock refresh
let searchIndex = [];
let searchIndexById = {};
let searchStockTimer = null;
let searchFetchCtrl = null;

// --- DOM REFS ---
const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => document.querySelectorAll(sel);

// --- CSRF ---
function getCSRFToken() {
  const meta = document.querySelector('meta[name="csrf-token"]');
  if (meta) return meta.getAttribute('content');
  const cookieName = window.CSRF_COOKIE_NAME || 'csrftoken';
  const cookies = document.cookie.split(';');
  for (let c of cookies) {
    if (c.trim().startsWith(cookieName + '=')) return c.trim().substring(cookieName.length + 1);
  }
  return '';
}

// --- SESSION SYNC ---
// Last cart payload that couldn't be sent while offline (flushed on reconnect).
let pendingCartPayload = null;
let reloadWhenOnline = false;

function sendCartPayload(payload) {
  return fetch('/pos/cart/save/', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload),
  }).then(r => { if (!r.ok) console.error('Cart sync fail:', r.status); return r; })
    .catch(err => { pendingCartPayload = payload; console.error('Cart sync error:', err); });
}

function syncCartToSession(extra) {
  const payload = {
    cart, saleType, clientId, clientName, clientWallet, saleStarted,
    ...(extra || {}),
  };
  if (window.POSNet && !POSNet.isOnline()) {
    pendingCartPayload = payload;
    return Promise.resolve();
  }
  return sendCartPayload(payload);
}

function flushPendingCartSync() {
  if (!pendingCartPayload) return;
  const payload = pendingCartPayload;
  pendingCartPayload = null;
  sendCartPayload(payload);
}

function syncCheckoutState(state) {
  fetch('/pos/checkout/save/', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(state),
  }).catch(() => {});
}

function clearCheckoutState() {
  fetch('/pos/checkout/clear/', {method: 'POST'}).catch(() => {});
}

// --- BROADCAST ---
let posChannel = null;
try { posChannel = new BroadcastChannel('pos-display'); } catch(e) {}
function broadcastToDisplay(msg) { if (posChannel) posChannel.postMessage(msg); }

// ==================== BEEP SOUNDS ====================
let beepOkUrl = null;
let beepFailUrl = null;
let beepReady = false;

function initBeeps() {
  if (beepReady) return;
  beepReady = true;
  beepOkUrl = createBeepWav(880, 0.12, 'sine');
  beepFailUrl = createBeepWav(300, 0.3, 'square');
}

function createBeepWav(freq, durationSec, type) {
  try {
    const sr = 44100;
    const numSamples = Math.floor(sr * durationSec);
    const buf = new ArrayBuffer(44 + numSamples * 2);
    const v = new DataView(buf);
    function w(str, off) { for (let i = 0; i < str.length; i++) v.setUint8(off + i, str.charCodeAt(i)); }
    w('RIFF', 0); v.setUint32(4, 36 + numSamples * 2, true);
    w('WAVE', 8); w('fmt ', 12); v.setUint32(16, 16, true);
    v.setUint16(20, 1, true); v.setUint16(22, 1, true);
    v.setUint32(24, sr, true); v.setUint32(28, sr * 2, true);
    v.setUint16(32, 2, true); v.setUint16(34, 16, true);
    w('data', 36); v.setUint32(40, numSamples * 2, true);
    for (let i = 0; i < numSamples; i++) {
      const t = i / sr;
      const envelope = Math.max(0, 1 - t / durationSec);
      let sample;
      if (type === 'square') {
        sample = Math.sin(2 * Math.PI * freq * t) >= 0 ? 0.5 : -0.5;
      } else {
        sample = Math.sin(2 * Math.PI * freq * t) * 0.5;
      }
      v.setInt16(44 + i * 2, sample * envelope * 32767, true);
    }
    const blob = new Blob([buf], { type: 'audio/wav' });
    return URL.createObjectURL(blob);
  } catch(e) { return null; }
}

function playBeep(type) {
  try {
    initBeeps();
    const url = type === 'fail' ? beepFailUrl : beepOkUrl;
    if (!url) return;
    const a = new Audio(url);
    a.volume = 0.6;
    a.play().catch(function() {});
  } catch(e) {}
}

// ==================== KEYBOARD HANDLING ====================
function initNativeKeyboard() {
  // Native keyboard input on search field
  const input = $('#search-input');
  if (input) {
    input.removeAttribute('readonly');
    input.addEventListener('input', function() {
      searchQuery = this.value;
      updateSearchInput();
      if (searchQuery.length >= 2) {
        debouncedSearch(searchQuery);
      } else {
        clearSearchResults();
      }
    });
    input.addEventListener('focus', function() {
      keyboardMode = 'search';
    });
    input.addEventListener('keydown', function(e) {
      if (e.key === 'Enter') {
        if (searchQuery.length >= 1) {
          fetchSearchResults(searchQuery);
        }
      }
    });
  }

  // Physical keyboard / USB wedge scanner support (barcode detection)
  document.addEventListener('keydown', function(e) {
    if ($('.touch-modal.show')) {
      if (e.key === 'Escape') handleGlobalEscape();
      return;
    }
    const key = e.key.toLowerCase();
    const now = Date.now();

    // Barcode detection: rapid keystrokes (USB wedge scanner)
    if (key.length === 1 && barcodeBufTimer > 0 && now - barcodeBufTimer < 100) {
      barcodeBuf += key;
      barcodeBufTimer = now;
      return;
    }
    if (key === 'enter' && barcodeBuf.length >= 5) {
      const code = barcodeBuf;
      barcodeBuf = '';
      barcodeBufTimer = 0;
      clearSearch();
      lookupBarcode(code);
      return;
    }
    if (key.length === 1 && now - lastKbKeyTime > 200) {
      barcodeBuf = key;
      barcodeBufTimer = now;
    } else {
      barcodeBuf = '';
      barcodeBufTimer = 0;
    }
    if (now - lastKbKeyTime < 20) return;
    lastKbKeyTime = now;
  });
}


function updateSearchInput() {
  const input = $('#search-input');
  if (document.activeElement !== input) {
    input.value = searchQuery;
  }
  const clearBtn = $('#search-clear');
  clearBtn.style.display = searchQuery.length > 0 ? 'flex' : 'none';
}

function debouncedSearch(q) {
  clearTimeout(searchDebounce);
  searchDebounce = setTimeout(() => fetchSearchResults(q), 100);
}

// Keeps modal action buttons above the on-screen keyboard
function initKeyboardSafeArea() {
  const root = document.documentElement;
  function sync() {
    const vv = window.visualViewport;
    if (!vv) return;
    const kbH = Math.max(0, Math.round(window.innerHeight - vv.height));
    root.style.setProperty('--kb-safe', kbH + 'px');
    const modal = $('.touch-modal.show');
    if (modal) modal.classList.toggle('keyboard-open', kbH > 120);
  }
  if (window.visualViewport) {
    window.visualViewport.addEventListener('resize', sync);
    window.visualViewport.addEventListener('scroll', sync);
  }
  window.addEventListener('resize', sync);
  sync();
}

// ==================== SEARCH & PRODUCTS LIST ====================
function initSearch() {
  loadSearchIndex();
  const clearBtn = $('#search-clear');
  clearBtn.addEventListener('click', function(e) {
    e.stopPropagation();
    clearSearch();
  });
  // Tapping the search bar clears product selection and goes back to search mode
  const searchBar = $('#search-bar');
  searchBar.addEventListener('click', function(e) {
    if (e.target.closest('.search-bar-clear')) return;
    if (selectedProductId) {
      clearSelection();
    }
  });
}

function escHtml(s) {
  return (s || '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

function normSearch(s) {
  return (s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
}

function searchWordTokens(q) {
  return normSearch(q).split(/[^a-z0-9]+/).filter(Boolean);
}

// Highlight query words inside a product name (token-exact/prefix/contains).
function highlightName(name, q) {
  const words = searchWordTokens(q);
  if (!words.length) return escHtml(name);
  const re = /[\p{L}\p{N}]+/gu;
  let out = '';
  let last = 0;
  let m;
  while ((m = re.exec(name)) !== null) {
    out += escHtml(name.slice(last, m.index));
    const ntok = normSearch(m[0]);
    const hit = words.some(w => ntok === w || ntok.startsWith(w) || ntok.includes(w));
    out += hit ? '<b class="hl">' + escHtml(m[0]) + '</b>' : escHtml(m[0]);
    last = re.lastIndex;
  }
  out += escHtml(name.slice(last));
  return out;
}

// Local search over the downloaded index, mirroring the backend rules:
// 1 word  -> exact barcode/clave only
// 2+ words-> description over compose_name, all words (AND), ranked
//           exact(3) > prefix(2) > contains(1); in-stock first, agotados last.
function localSearch(q) {
  const words = searchWordTokens(q);
  if (!words.length) return [];
  if (words.length <= 1) {
    const nq = normSearch(q);
    return searchIndex.filter(p =>
      (p.barcode && normSearch(p.barcode) === nq) ||
      (p.clave && normSearch(p.clave) === nq)
    );
  }
  const scored = [];
  for (const p of searchIndex) {
    const tokens = normSearch(p.compose_name || p.name).split(/[^a-z0-9]+/).filter(Boolean);
    let total = 0;
    let ok = true;
    for (const w of words) {
      let best = 0;
      for (const t of tokens) {
        if (t === w) { best = 3; break; }
        if (t.startsWith(w)) { if (best < 2) best = 2; }
        else if (best === 0 && t.includes(w)) best = 1;
      }
      if (best === 0) { ok = false; break; }
      total += best;
    }
    if (ok) scored.push([total, p]);
  }
  scored.sort((a, b) => {
    const aOut = a[1].stock > 0 ? 0 : 1;
    const bOut = b[1].stock > 0 ? 0 : 1;
    if (aOut !== bOut) return aOut - bOut;
    if (b[0] !== a[0]) return b[0] - a[0];
    return (b[1].stock - a[1].stock) || (a[1].id - b[1].id);
  });
  return scored.map(x => x[1]).slice(0, 50);
}

function currentRemoteSourceId() {
  if (saleType !== 'transfer') return null;
  if (!transferSourceId || !localStoreId) return null;
  return transferSourceId !== localStoreId ? transferSourceId : null;
}

function loadSearchIndex() {
  const remoteSourceId = currentRemoteSourceId();
  const url = remoteSourceId
    ? '/pos/transfer/catalog/?source_id=' + encodeURIComponent(remoteSourceId)
    : '/pos/search-index/';
  fetch(url)
    .then(r => r.json())
    .then(items => {
      searchIndex = Array.isArray(items) ? items : [];
      if (!Array.isArray(items) && items && items.error) {
        showToast('No se pudo cargar catálogo: ' + items.error, 'error');
      }
      searchIndexById = {};
      searchIndex.forEach(p => { searchIndexById[p.id] = p; });
      clearTimeout(searchStockTimer);
      searchStockTimer = setTimeout(refreshSearchStock, 60000);
    })
    .catch(() => { searchIndex = []; searchIndexById = {}; });
}

function refreshSearchStock() {
  clearTimeout(searchStockTimer);
  const remoteSourceId = currentRemoteSourceId();
  const url = remoteSourceId
    ? '/pos/transfer/stock/?source_id=' + encodeURIComponent(remoteSourceId)
    : '/pos/search-stock/';
  fetch(url)
    .then(r => r.json())
    .then(map => {
      if (map && !map.error) {
        Object.keys(map).forEach(id => {
          const p = searchIndexById[id];
          if (p) p.stock = map[id];
        });
        if (searchQuery && !$('.touch-modal.show')) fetchSearchResults(searchQuery);
      }
    })
    .catch(() => {})
    .finally(() => {
      if (searchIndex.length) searchStockTimer = setTimeout(refreshSearchStock, 60000);
    });
}

function fetchSearchResults(q) {
  if (searchIndex.length) {
    const items = localSearch(q);
    if (items.length) { renderSearchResults(items); return; }
    renderNoResults();
    return;
  }
  if (searchFetchCtrl) searchFetchCtrl.abort();
  const ctrl = new AbortController();
  searchFetchCtrl = ctrl;
  const remoteSourceId = currentRemoteSourceId();
  const url = remoteSourceId
    ? '/pos/transfer/search/?source_id=' + encodeURIComponent(remoteSourceId) + '&q=' + encodeURIComponent(q)
    : '/pos/search/?q=' + encodeURIComponent(q);
  fetch(url, { signal: ctrl.signal })
    .then(r => r.json())
    .then(items => {
      if (ctrl.signal.aborted) return;
      if (!items || !items.length) { renderNoResults(); return; }
      renderSearchResults(items);
    })
    .catch(() => { if (!ctrl.signal.aborted) renderNoResults(); });
}

function renderSearchResults(items) {
  const container = $('#products-list');
  const idle = $('#pl-idle');
  if (idle) idle.style.display = 'none';
  container.innerHTML = '';
  items.forEach(p => {
    const div = document.createElement('div');
    div.className = 'pl-item' + (p.Granel_Item ? ' granel' : '');
    div.dataset.id = p.id;
    div.dataset.barcode = p.barcode || '';
    div.dataset.name = p.compose_name || p.name;
    div.dataset.price = p.price || 0;
    div.dataset.price_mayoreo = p.price_mayoreo || 0;
    div.dataset.price_cost = p.price_cost || 0;
    div.dataset.stock = p.stock || 0;
    div.dataset.granel = p.Granel_Item || false;
    div.dataset.despiece_config_id = p.despiece_config_id || '';
    div.dataset.despiece_source_name = p.despiece_source_name || '';
    div.dataset.despiece_source_id = p.despiece_source_id || '';
    div.dataset.despiece_source_stock = p.despiece_source_stock || 0;
    div.dataset.despiece_units_per = p.despiece_units_per || 0;

    const price = parseFloat(p.price) || 0;
    const mayoreo = parseFloat(p.price_mayoreo) || 0;
    const isSelected = String(p.id) === selectedProductId;

    let qtyHtml = '';
    if (isSelected) {
      qtyHtml = '<div class="pl-item-qty-wrap"><span class="qty-icon">✏️</span><span class="qty-value pl-item-qty-value">' + qtyValue + '</span></div>';
    }

    const despieceBtn = p.despiece_config_id
      ? '<button class="pl-item-despiece">📦→</button>'
      : '';

    const granelTag = p.Granel_Item ? '<span class="pl-item-meta-badge granel">📦 Granel</span>' : '';

    div.innerHTML =
      '<div class="pl-item-info">' +
        '<div class="pl-item-name">' + highlightName(p.compose_name || p.name, searchQuery) + '</div>' +
        '<div class="pl-item-meta">' +
          (p.clave ? '<span class="pl-item-clave">' + p.clave + '</span>' : '') +
          granelTag +
          (mayoreo > 0 && mayoreo !== price ? '<span class="pl-item-mayoreo">May: $' + mayoreo.toFixed(2) + '</span>' : '') +
          '<span class="pl-item-stock' + (p.stock <= 0 ? ' out' : '') + '">' +
            (p.stock > 0 ? p.stock + ' pz' : 'Agotado') +
          '</span>' +
        '</div>' +
      '</div>' +
      despieceBtn +
      '<div class="pl-item-price">$' + price.toFixed(2) + '</div>' +
      qtyHtml;

    // Despiece button handler
    const dpBtn = div.querySelector('.pl-item-despiece');
    if (dpBtn) {
      const cfg = {
        configId: p.despiece_config_id,
        sourceName: p.despiece_source_name,
        sourceStock: p.despiece_source_stock,
        unitsPer: p.despiece_units_per,
      };
      dpBtn.addEventListener('click', function(e) {
        e.stopPropagation();
        openDespieceModal(cfg);
      });
    }

    if (isSelected) div.classList.add('selected');

    div.addEventListener('click', function() {
      const productData = {
        id: parseInt(this.dataset.id),
        barcode: this.dataset.barcode,
        name: this.dataset.name,
        compose_name: this.dataset.name,
        price: parseFloat(this.dataset.price),
        price_mayoreo: parseFloat(this.dataset.price_mayoreo),
        price_cost: parseFloat(this.dataset.price_cost),
        stock: parseInt(this.dataset.stock),
        granel: this.dataset.granel === 'true',
        Granel_Item: this.dataset.granel === 'true',
        despiece_config_id: this.dataset.despiece_config_id || null,
        despiece_source_name: this.dataset.despiece_source_name || null,
        despiece_source_id: this.dataset.despiece_source_id || null,
        despiece_source_stock: this.dataset.despiece_source_stock || null,
        despiece_units_per: this.dataset.despiece_units_per || null,
      };
      selectProduct(productData);
    });

    container.appendChild(div);
  });
}

function renderNoResults() {
  const container = $('#products-list');
  container.innerHTML =
    '<div class="pl-idle">' +
      '<div class="pl-idle-icon" style="font-size:36px;">🔍</div>' +
      '<div>Sin resultados para "<strong>' + searchQuery + '</strong>"</div>' +
      '<div class="pl-idle-sub">Prueba con otro nombre o código</div>' +
    '</div>';
}

function clearSearchResults() {
  const container = $('#products-list');
  const idle = $('#pl-idle');
  if (searchQuery.length > 0) {
    container.innerHTML =
      '<div class="pl-idle">' +
        '<div class="pl-idle-icon" style="font-size:36px;">🔍</div>' +
        '<div>Escribe al menos 2 caracteres</div>' +
      '</div>';
  } else {
    if (idle) idle.style.display = 'flex';
    container.innerHTML = '';
    if (idle) container.appendChild(idle);
  }
}

function clearSearch() {
  searchQuery = '';
  selectedProductId = null;
  selectedProductData = null;
  qtyValue = '1';
  keyboardMode = 'search';
  const input = $('#search-input');
  if (input) input.value = '';
  updateSearchInput();
  clearSearchResults();
  const input2 = $('#search-input');
  if (input2) input2.focus();
}

// ==================== PRODUCT SELECTION (double-tap to add) ====================
function selectProduct(productData) {
  const pid = String(productData.id);

  if (selectedProductId === pid) {
    // Double-tap on same product → add to cart with qty 1
    selectedProductData = productData;
    addSelectedToCart();
    return;
  }

  // Single tap → open quantity modal
  selectedProductId = pid;
  selectedProductData = productData;
  qtyValue = '1';
  openQtyModal(productData);
  updateProductHighlight();
}

function autoStartSale() {
  if (saleStarted) return;
  clientId = null;
  clientName = 'Cliente general';
  clientWallet = 0;
  activateSale();
}

function activateSale() {
  saleStarted = true;
  updateSaleTypeDisplay();
  syncSaleTypeButtons();
  syncCartToSession();
  broadcastToDisplay('sale_started');
  renderCart();
}

function addSelectedToCart() {
  if (!selectedProductData) return;
  if (!saleStarted) autoStartSale();
  const qty = parseInt(qtyValue) || 1;
  addScannedToCart(selectedProductData, qty);
  clearSelection();
  playBeep('ok');
}

function clearSelection() {
  selectedProductId = null;
  selectedProductData = null;
  qtyValue = '1';
  updateProductHighlight();
}

// ==================== QUANTITY MODAL ====================
function openQtyModal(productData) {
  $('#qty-modal-title').textContent = productData.compose_name || productData.name || '';
  $('#qty-modal-product').textContent = '$' + (productData.price || 0).toFixed(2);
  $('#qty-modal-input').value = '1';
  $('#qty-modal').classList.add('show', 'align-top');
  $('#qty-modal-input').focus();
}

function closeQtyModal() {
  $('#qty-modal').classList.remove('show');
  $('#qty-modal').classList.remove('keyboard-open');
}

function qtyDelta(delta) {
  const input = $('#qty-modal-input');
  let val = parseInt(input.value) || 1;
  val = Math.max(1, val + delta);
  input.value = val;
}

function confirmQty() {
  const input = $('#qty-modal-input');
  qtyValue = parseInt(input.value) || 1;
  closeQtyModal();
  addSelectedToCart();
}

function updateProductHighlight() {
  const items = $$('.pl-item');
  items.forEach(el => {
    const pid = String(el.dataset.id);
    const isSelected = pid === selectedProductId;
    el.classList.toggle('selected', isSelected);
    // Update qty display in item
    let qtyWrap = el.querySelector('.pl-item-qty-wrap');
    if (isSelected) {
      if (!qtyWrap) {
        qtyWrap = document.createElement('div');
        qtyWrap.className = 'pl-item-qty-wrap';
        qtyWrap.innerHTML = '<span class="qty-icon">✏️</span><span class="qty-value pl-item-qty-value">' + qtyValue + '</span>';
        el.appendChild(qtyWrap);
      }
    } else {
      if (qtyWrap) qtyWrap.remove();
    }
  });
}

// ==================== SCANNER LOOKUP ====================
function flashBarcode(code) {
  const el = $('#barcode-flash');
  if (!el) return;
  el.textContent = code;
  el.style.display = 'block';
  el.style.opacity = '1';
  setTimeout(function() { el.style.opacity = '0'; }, 800);
  setTimeout(function() { el.style.display = 'none'; }, 1100);
}

function lookupBarcode(code) {
  flashBarcode(code);
  // Debounce duplicate scans
  const now = Date.now();
  if (code === lastScannedCode && now - lastScannedTime < scanDebounceMs) return;
  lastScannedCode = code;
  lastScannedTime = now;

  const remoteSourceId = currentRemoteSourceId();
  const scanUrl = remoteSourceId
    ? '/pos/transfer/scan/?source_id=' + encodeURIComponent(remoteSourceId) + '&q=' + encodeURIComponent(code)
    : '/pos/scan/?q=' + encodeURIComponent(code);
  fetch(scanUrl)
    .then(r => r.json().catch(() => null))
    .then(data => {
      if (!data || data.error) {
        playBeep('fail');
        showToast('Código no encontrado: ' + code, 'error');
        return;
      }
      playBeep('ok');
      navigator.vibrate && navigator.vibrate(30);

      if (saleStarted) {
        // Scanner: auto-add to cart with qty 1 (fast path)
        addScannedToCart(data, 1);
        showToast('✓ ' + code, 'success');
      } else {
        // No sale: just show info in search area
        searchQuery = code;
        updateSearchInput();
        fetchSearchResults(searchQuery);
      }
    })
    .catch(() => showToast('Error al buscar código', 'error'));
}

// ==================== ADD TO CART ====================
function addScannedToCart(product, qty) {
  if (!saleStarted) { showToast('Primero inicia una venta', 'warning'); return; }
  // Stock check (skip for granel, skip for returns)
  if (currentMode !== 'devolucion' && qty > product.stock && !product.Granel_Item) {
    // Despiece product with no inventory → offer conversion to create it
    if (product.despiece_config_id) {
      offerDespieceConversion(product, qty);
      return;
    }
    showToast('Solo hay ' + product.stock + ' en existencias', 'error');
    return;
  }
  const price_list = parseFloat(product.price) || 0;
  const price_mayoreo = parseFloat(product.price_mayoreo) || 0;
  const price_cost = parseFloat(product.price_cost) || 0;
  const price = saleType === 'transfer' ? price_cost
              : saleType === 'mayoreo' ? price_mayoreo
              : price_list;
  const pid = String(product.id);
  if (cart[pid]) {
    cart[pid].qty += qty;
    cart[pid].price_list = price_list;
    cart[pid].price_mayoreo = price_mayoreo;
    cart[pid].price_cost = price_cost;
    cart[pid].tipo = saleType;
  } else {
    cart[pid] = {
      id: pid,
      barcode: product.barcode || '',
      name: (product.compose_name || product.name).replace('GRANEL', '').trim(),
      qty: qty,
      price: price,
      price_list: price_list,
      price_mayoreo: price_mayoreo,
      price_cost: price_cost,
      tipo: saleType,
      addedAt: Date.now(),
      is_return: currentMode === 'devolucion',
    };
  }
  lastAddedId = pid;
  renderCart();
  syncCartToSession();
}

// ==================== CART RENDER ====================
function renderCart() {
  const container = $('#cart-items');
  const keys = Object.keys(cart);

  // Update count
  let totalItems = 0;
  Object.values(cart).forEach(item => { totalItems += item.qty; });
  $('#cart-count').textContent = totalItems;

  // Show/hide sections
  if (keys.length === 0) {
    container.innerHTML = '<div class="empty-cart">🛒 Carrito vacío</div>';
    $('#cart-totals').style.display = 'none';
    $('#cart-actions').style.display = 'none';
    return;
  }

  $('#cart-totals').style.display = 'block';
  $('#cart-actions').style.display = 'flex';

  const entries = Object.values(cart).sort((a, b) => {
    if (a.id === lastAddedId) return -1;
    if (b.id === lastAddedId) return 1;
    return (a.name || '').localeCompare(b.name || '');
  });
  container.innerHTML = '';

  entries.forEach(item => {
    const div = document.createElement('div');
    div.className = 'cart-item' + (item.id === lastAddedId ? ' highlight' : '') + (item.is_return ? ' return-item' : '');
    div.dataset.pid = item.id;
    const lineTotal = (item.qty * item.price).toFixed(2);
    const label = item.is_return ? '<span style="color:#c0392b;font-size:10px;font-weight:700;margin-right:4px;">DEVOLUCIÓN</span>' : '';

    div.innerHTML =
      '<div class="item-row-top">' +
        '<div class="item-name">' + label + item.name + '</div>' +
        '<button class="item-remove">✕</button>' +
      '</div>' +
      '<div class="item-row-bottom">' +
        '<div class="item-qty-controls">' +
          '<button class="qty-btn" data-delta="-1">−</button>' +
          '<span class="item-qty-value">' + item.qty + '</span>' +
          '<button class="qty-btn" data-delta="1">+</button>' +
        '</div>' +
        '<div class="item-price">$' + lineTotal + '</div>' +
      '</div>';

    div.querySelector('.item-remove').addEventListener('click', function(e) {
      e.stopPropagation();
      removeFromCart(item.id);
    });
    div.querySelectorAll('.qty-btn').forEach(btn => {
      btn.addEventListener('click', function(e) {
        e.stopPropagation();
        const delta = parseInt(this.dataset.delta);
        updateCartQty(item.id, delta);
      });
    });

    container.appendChild(div);
  });

  updateCartTotal();
}

function updateCartTotal() {
  let total = 0;
  Object.values(cart).forEach(item => { total += item.qty * item.price; });
  $('#cart-total-amount').textContent = '$' + total.toFixed(2);
}

function updateCartQty(pid, delta) {
  if (!cart[pid]) return;
  cart[pid].qty += delta;
  if (cart[pid].qty <= 0) {
    delete cart[pid];
  }
  renderCart();
  syncCartToSession();
}

function removeFromCart(pid) {
  delete cart[pid];
  if (lastAddedId === pid) lastAddedId = null;
  renderCart();
  syncCartToSession();
}

function clearCart() {
  if (Object.keys(cart).length === 0) return;
  showConfirm('¿Vaciar todo el carrito?', () => {
    cart = {};
    lastAddedId = null;
    renderCart();
    syncCartToSession();
  });
}

// ==================== SETTINGS (New Sale) ====================
function openSettings() {
  $('#settings-modal').classList.add('show');
  $('#sale-type-select').value = saleType;
}

function closeSettings() {
  $('#settings-modal').classList.remove('show');
}

function saveSettings() {
  const selectedType = $('#sale-type-select').value;
  const prevSaleType = saleType;
  const sel = $('#client-select');
  clientId = sel.value || null;
  const opt = sel.options[sel.selectedIndex];
  clientName = clientId && opt ? opt.text : 'Cliente general';
  clientWallet = parseFloat(opt?.dataset?.wallet) || 0;
  if (!selectedType) { showToast('Elige un tipo de venta', 'warning'); return; }
  const startSale = () => {
    closeSettings();
    saleType = selectedType;
    if (prevSaleType === 'transfer' && saleType !== 'transfer') {
      if (Object.keys(cart).length) {
        cart = {};
        lastAddedId = null;
        renderCart();
        syncCartToSession();
        showToast('Carrito vaciado al salir de transferencia', 'info');
      }
      reloadCatalogForSource();
    }
    repriceCart();
    syncSaleTypeButtons();
    applyTransferVisual();
    activateSale();
  };
  if (selectedType === 'transfer' && saleType !== 'transfer') {
    requestTransferMode(startSale);
  } else {
    startSale();
  }
}

function updateSaleTypeDisplay() {
  const labels = { menudeo: 'Menudeo', mayoreo: 'Mayoreo', transfer: 'Transferencia' };
  $('#sale-type-display').textContent = labels[saleType] || 'Menudeo';
  $('#client-display').textContent = clientName || 'Cliente general';
}

// ==================== MODE SWITCHING ====================
function setMode(mode) {
  currentMode = mode;
  returnMode = null;
  returnSaleData = null;
  if (mode !== 'sale' && saleType === 'transfer') {
    saleType = 'menudeo';
    if (Object.keys(cart).length) {
      cart = {};
      lastAddedId = null;
      renderCart();
      syncCartToSession();
    }
    reloadCatalogForSource();
  }
  document.body.className = document.body.className.replace(/mode-\w+/g, '').trim() + ' mode-' + mode;
  syncSaleTypeButtons();
  applyTransferVisual();
  $$('.mode-btn').forEach(btn => btn.classList.toggle('active', btn.dataset.mode === mode));

  // Clear product search
  clearSearch();
  searchQuery = '';
  updateSearchInput();

  const checkoutBtn = $('#checkout-btn');
  if (mode === 'devolucion') {
    if (checkoutBtn) checkoutBtn.textContent = '🔄 DEVOLVER';
    showReturnChoice();
  } else if (mode === 'cotizacion') {
    if (checkoutBtn) checkoutBtn.textContent = '📄 COTIZAR';
    hideReturnLookup();
    hideReturnChoice();
    enableProductSearch();
  } else {
    if (checkoutBtn) checkoutBtn.textContent = '💳 COBRAR';
    hideReturnLookup();
    hideReturnChoice();
    enableProductSearch();
    returnSaleData = null;
  }
  // setMode rewrites body.className, so re-apply the offline flag
  if (window.POSNet) document.body.classList.toggle('is-offline', !POSNet.isOnline());
  updateCheckoutButton();
}

function showReturnChoice() {
  hideReturnLookup();
  hideReturnChoice();
  const pl = $('#products-list');
  if (!pl) return;
  const div = document.createElement('div');
  div.id = 'return-choice';
  div.style.cssText = 'padding:20px;text-align:center;';
  div.innerHTML =
    '<div style="font-size:16px;font-weight:700;color:#c0392b;margin-bottom:16px;">🔙 MODO DEVOLUCIÓN</div>' +
    '<div style="display:flex;gap:12px;justify-content:center;">' +
    '<button class="modal-btn primary" onclick="startReturnWithTicket()" style="background:#c0392b;font-size:16px;padding:14px 28px;">🎫 Con ticket</button>' +
    '<button class="modal-btn primary" onclick="startReturnWithoutTicket()" style="background:#c0392b;font-size:16px;padding:14px 28px;">📦 Sin ticket</button>' +
    '</div>' +
    '<div style="margin-top:10px;font-size:13px;color:#888;">Con ticket: busca la venta original · Sin ticket: selecciona productos directamente</div>';
  pl.parentNode.insertBefore(div, pl);
  const idle = $('#pl-idle');
  if (idle) idle.style.display = 'none';
  clearSearchResults();
}

function hideReturnChoice() {
  const el = $('#return-choice');
  if (el) el.remove();
}

function startReturnWithTicket() {
  returnMode = 'ticket';
  hideReturnChoice();
  showReturnLookup();
}

function startReturnWithoutTicket() {
  returnMode = 'noticket';
  hideReturnChoice();
  hideReturnLookup();
  enableProductSearch();
  showToast('Selecciona productos a devolver', 'info');
}

function enableProductSearch() {
  const idle = $('#pl-idle');
  if (idle) idle.style.display = 'flex';
  hideReturnModeMessage();
  hideReturnChoice();
  hideReturnLookup();
  const inp = $('#search-input');
  if (inp) inp.focus();
}

function showReturnLookup() {
  const cartContainer = $('#cart-items');
  if (!cartContainer) return;
  if ($('#return-lookup')) {
    const inp = $('#return-ticket-input');
    if (inp) inp.focus();
    return;
  }
  const div = document.createElement('div');
  div.id = 'return-lookup';
  div.className = 'return-lookup';
  div.innerHTML = '<input type="text" id="return-ticket-input" placeholder="Número de ticket original..." autocomplete="off">' +
    '<button onclick="lookupReturnSale()">🔍 Buscar</button>';
  cartContainer.parentNode.insertBefore(div, cartContainer);

  // Show message in products area
  showReturnModeMessage();

  // Focus the input
  setTimeout(() => {
    const inp = $('#return-ticket-input');
    if (inp) inp.focus();
  }, 100);
}

function showReturnModeMessage() {
  const pl = $('#products-list');
  if (!pl) return;
  const existing = $('#return-mode-msg');
  if (existing) return;
  const msg = document.createElement('div');
  msg.id = 'return-mode-msg';
  msg.style.cssText = 'padding:20px;text-align:center;color:#c0392b;font-size:18px;font-weight:700;';
  msg.textContent = '🔙 MODO DEVOLUCIÓN — Escribe el número de ticket para buscar la venta original';
  pl.parentNode.insertBefore(msg, pl);
  const idle = $('#pl-idle');
  if (idle) idle.style.display = 'none';
  clearSearchResults();
}

function hideReturnModeMessage() {
  const msg = $('#return-mode-msg');
  if (msg) msg.remove();
}

function hideReturnLookup() {
  const el = $('#return-lookup');
  if (el) el.remove();
  const items = $$('.return-item-row');
  items.forEach(el => el.remove());
  const addBtn = $$('.return-add-btn-container');
  addBtn.forEach(el => el.remove());
  hideReturnModeMessage();
  const idle = $('#pl-idle');
  if (idle) idle.style.display = 'flex';
}

function lookupReturnSale() {
  const saleId = $('#return-ticket-input').value.trim();
  if (!saleId || isNaN(saleId)) { showToast('Escribe un número de ticket válido', 'warning'); return; }
  showLoading(true);
  fetch('/pos/get-sale-for-return/' + saleId + '/')
    .then(r => r.json())
    .then(data => {
      showLoading(false);
      if (data.error) { showToast(data.error, 'error'); return; }
      returnSaleData = data;
      $('#return-mode-msg').textContent = '✅ Venta #' + data.sale_id + ' cargada — Selecciona productos a devolver';
      showReturnItems(data);
    })
    .catch(() => { showLoading(false); showToast('No se encontró la venta', 'error'); });
}

function showReturnItems(data) {
  // Remove old rows
  $$('.return-item-row').forEach(el => el.remove());
  const cartContainer = $('#cart-items');
  data.items.forEach(item => {
    const row = document.createElement('div');
    row.className = 'return-item-row';
    row.innerHTML = '<input type="checkbox" class="return-chk" data-sale-item-id="' + item.sale_item_id + '" checked>' +
      '<span style="flex:1;">' + item.name + '</span>' +
      '<span style="color:#888;font-size:11px;margin-right:4px;">SAT:' + (item.sat ? 'Sí' : 'No') + '</span>' +
      '<input type="number" class="return-qty" value="' + item.quantity + '" min="1" max="' + item.quantity + '" style="width:50px;">' +
      '<span style="margin-left:4px;">$' + item.price.toFixed(2) + '</span>';
    cartContainer.appendChild(row);
  });
  // Add "Add selected to return" button
  const btn = document.createElement('div');
  btn.style = 'padding:8px;text-align:center;';
  btn.innerHTML = '<button class="modal-btn primary" onclick="addSelectedReturns()" style="background:#c0392b;">➕ Agregar seleccionados a devolución</button>';
  cartContainer.appendChild(btn);
}

function addSelectedReturns() {
  const checkboxes = $$('.return-chk:checked');
  if (checkboxes.length === 0) { showToast('Selecciona los artículos a devolver', 'warning'); return; }
  checkboxes.forEach(chk => {
    const saleItemId = chk.dataset.saleItemId;
    const row = chk.closest('.return-item-row');
    const qtyInput = row.querySelector('.return-qty');
    const qty = parseInt(qtyInput.value) || 1;
    const item = returnSaleData.items.find(i => i.sale_item_id == saleItemId);
    if (!item) return;
    // Add to cart as return item
    const pid = item.product_id;
    if (cart[pid]) {
      cart[pid].qty += qty;
    } else {
      cart[pid] = { id: pid, qty: qty, price: item.price, name: item.name, is_return: true, sale_item_id: saleItemId, sat: item.sat };
    }
  });
  showToast(checkboxes.length + ' artículo(s) agregado(s) a la devolución', 'success');
  renderCart();
  hideReturnLookup();
}

// ==================== CHECKOUT ====================
// POST the cart to the server, retrying a few times on transient
// network/HTTP/parse failures (weak WiFi, 502/504 from the proxy, etc.).
function validateStock(items, attempts) {
  attempts = attempts || 3;
  return fetch('/pos/validate-stock/', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({items}),
  })
  .then(r => {
    if (!r.ok) throw new Error('HTTP ' + r.status);
    return r.json();
  })
  .then(data => {
    if (!data || typeof data.success !== 'boolean') throw new Error('Invalid response');
    return data;
  })
  .catch(err => {
    if (attempts > 1) {
      return new Promise(resolve => setTimeout(resolve, 500))
        .then(() => validateStock(items, attempts - 1));
    }
    throw err;
  });
}

function proceedCheckout() {
  if (Object.keys(cart).length === 0) { showToast('El carrito está vacío', 'warning'); return; }
  if (window.POSNet && !POSNet.isOnline()) {
    showToast('Sin conexión con el servidor. Revisa la red e intenta de nuevo.', 'error');
    return;
  }
  // Skip stock validation for devolucion and cotizacion
  if (currentMode !== 'sale') {
    openCheckoutModal();
    return;
  }
  const isTransfer = saleType === 'transfer';
  // Remote-source transfer stock is validated by the source instance on approval.
  if (isTransfer && currentRemoteSourceId()) {
    openTransferApproval();
    return;
  }
  const items = Object.values(cart).map(item => ({ product_id: item.id, quantity: item.qty }));
  showLoading(true);
  validateStock(items)
  .then(data => {
    showLoading(false);
    if (!data.success) {
      const failures = (data.items || []).filter(i => !i.valid);
      if (failures.length) {
        let msg = 'Problemas de existencias:\n';
        failures.forEach(f => { msg += '• ' + (f.product_name || 'Producto') + ': ' + f.message + '\n'; });
        showToast(msg, 'error');
      } else {
        showToast('No se pudo verificar el stock: ' + (data.error || 'error desconocido'), 'error');
      }
      return;
    }
    if (isTransfer) openTransferApproval();
    else openCheckoutModal();
  })
  .catch(err => {
    showLoading(false);
    console.error('Stock validation failed after retries:', err);
    const offline = window.POSNet && !POSNet.isOnline();
    if (offline) {
      showToast('Sin conexión: no se pudo verificar el stock. Revisa la red e intenta de nuevo.', 'error');
    } else {
      showToast('Error al verificar stock: ' + ((err && err.message) || 'error desconocido'), 'error');
    }
  });
}

function openCheckoutModal() {
  $('#checkout-modal').classList.add('show');
  let totalAmount = 0;
  Object.values(cart).forEach(item => { totalAmount += item.qty * item.price; });
  const titles = { sale: '💳 Cobrar', devolucion: '🔄 Devolución', cotizacion: '📄 Cotización' };
  const isTransfer = currentMode === 'sale' && saleType === 'transfer';
  let title = titles[currentMode] || '💳 Cobrar';
  if (isTransfer) title = '🏷️ Aprobar transferencia';
  const titleEl = $('#chk-mode-title');
  if (titleEl) titleEl.textContent = title;
  $('#chk-total').textContent = '$' + totalAmount.toFixed(2);
  window.currentTotal = totalAmount;

  // Show/hide payment section based on mode (transfers have no payment, only approval)
  const pmLabel = $('.pm-label');
  if (pmLabel) pmLabel.style.display = (currentMode === 'sale' && !isTransfer) ? 'block' : 'none';
  const cashArea = $('#cash-payment-area');
  if (cashArea) cashArea.style.display = 'none';
  const confirmBtn = $('#confirm-checkout-btn');
  if (confirmBtn) {
    if (isTransfer) confirmBtn.textContent = '✓ Aprobar transferencia';
    else if (currentMode === 'devolucion') confirmBtn.textContent = '🔄 Devolver';
    else if (currentMode === 'cotizacion') confirmBtn.textContent = '📄 Cotizar';
    else confirmBtn.textContent = '💳 Cobrar';
  }

  if (currentMode !== 'sale' || isTransfer) {
    // Hide payment methods, show confirm button with mode label
    $$('.payment-methods').forEach(el => el.style.display = 'none');
    return;
  }

  $$('.payment-methods').forEach(el => el.style.display = '');
  $$('.payment-method-btn').forEach(btn => {
    btn.addEventListener('click', () => selectPaymentMethod(btn.dataset.method));
  });
  selectPaymentMethod('cash');
  setupNumpad('cash-numpad', 'cash-amount-display', (val) => {
    const cashAmount = parseFloat(val) || 0;
    const change = cashAmount - window.currentTotal;
    const cd = $('#change-display');
    if (cashAmount > 0) {
      cd.style.display = 'block';
      cd.className = 'change-display ' + (change < 0 ? 'negative' : 'positive');
      cd.textContent = change < 0 ? 'Faltan $' + Math.abs(change).toFixed(2) : 'Cambio: $' + change.toFixed(2);
    } else { cd.style.display = 'none'; }
    syncCheckoutState({ active: true, payment_method: window.selectedPayment || 'cash', total: window.currentTotal, cash_received: cashAmount, change: change > 0 ? change : 0 });
  });
  $('#cash-amount-display').textContent = '$0.00';
  $('#change-display').style.display = 'none';
}

function closeCheckout() {
  $('#checkout-modal').classList.remove('show');
  $('#transfer-approval-modal').classList.remove('show');
  clearCheckoutState();
}

function openTransferApproval() {
  let totalAmount = 0;
  Object.values(cart).forEach(item => { totalAmount += item.qty * item.price; });
  window.currentTransferTotal = totalAmount;
  $('#transfer-approval-total').textContent = '$' + totalAmount.toFixed(2);
  const src = getStoreById(transferSourceId) || { id: transferSourceId || '?', name: 'Origen' };
  const tgt = getStoreById(transferTargetId) || { id: transferTargetId || '?', name: 'Destino' };
  $('#transfer-approval-route').textContent =
    'Origen: ' + (src.id || '?') + ' - ' + (src.name || '') +
    '  →  Destino: ' + (tgt.id || '?') + ' - ' + (tgt.name || '');
  $('#transfer-approval-modal').classList.add('show');
}

function closeTransferApproval() {
  $('#transfer-approval-modal').classList.remove('show');
}

function confirmTransferApproval() {
  const totalAmount = window.currentTransferTotal || 0;
  const items = Object.values(cart).map(item => ({
    product_id: item.id,
    quantity: item.qty,
    price: item.price,
    sale_item_id: item.sale_item_id || null,
    sat: item.sat || false,
  }));
  const saleData = {
    items,
    tipo: 'transfer',
    client_id: clientId || null,
    total_amount: totalAmount,
    mode: 'sale',
    transfer_source_id: transferSourceId || localStoreId || null,
    transfer_target_id: transferTargetId || null,
  };
  closeTransferApproval();
  submitSalePayload(saleData);
}

function submitSalePayload(saleData) {
  const saleIsTransfer = saleData.tipo === 'transfer' && saleData.mode === 'sale';
  const saleMode = saleData.mode || 'sale';
  showLoading(true);
  fetch('/pos/complete-sale/', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(saleData),
  })
  .then(r => r.json())
  .then(data => {
    showLoading(false);
    if (data.success) {
      if (saleIsTransfer && data.transfer_report) {
        showToast('✅ ' + (data.message || 'Transferencia completada'), 'success');
        refreshSearchStock();
        showTransferReport(data);
        return;
      }
      const labels = { sale: 'Venta', devolucion: 'Devolución', cotizacion: 'Cotización' };
      const label = labels[saleMode] || 'Venta';
      showToast('✅ ' + label + ' #' + data.sale_id + ' completada · $' + data.total, 'success');
      refreshSearchStock();
      window.lastSaleId = data.sale_id;
      $('#print-sale-info').textContent = label + ' #' + data.sale_id + ' — Total: $' + data.total.toFixed(2);
      $('#print-modal').classList.add('show');
    } else { showToast('Error: ' + data.error, 'error'); }
  })
  .catch(() => { showLoading(false); showToast('No se pudo completar la operación', 'error'); });
}

function selectPaymentMethod(method) {
  window.selectedPayment = method;
  $$('.payment-method-btn').forEach(btn => btn.classList.toggle('selected', btn.dataset.method === method));
  $('#cash-payment-area').style.display = method === 'cash' ? 'block' : 'none';
}

function setupNumpad(numpadId, displayId, onValueChange) {
  const numpad = $('#' + numpadId);
  if (!numpad) return;
  let currentValue = '';
  numpad.querySelectorAll('.numpad-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      const val = btn.dataset.value;
      if (val === 'clear') { currentValue = ''; }
      else if (val === 'backspace') { currentValue = currentValue.slice(0, -1); }
      else if (val === '.') { if (!currentValue.includes('.')) currentValue += '.'; }
      else { currentValue += val; }
      const numVal = parseFloat(currentValue) || 0;
      $('#' + displayId).textContent = numVal > 0 ? '$' + numVal.toFixed(2) : '$0.00';
      if (onValueChange) onValueChange(currentValue);
    });
  });
}

function confirmCheckout() {
  const totalAmount = window.currentTotal;

  if (currentMode === 'sale' && saleType !== 'transfer') {
    const paymentMethod = window.selectedPayment || 'cash';
    if (paymentMethod === 'cash') {
      const cashText = $('#cash-amount-display').textContent.replace('$', '');
      const cashAmount = parseFloat(cashText) || 0;
      if (cashAmount <= 0) { showToast('Escribe el efectivo recibido', 'warning'); return; }
      if (cashAmount < totalAmount) {
        showToast('¡Pago insuficiente! Faltan $' + (totalAmount - cashAmount).toFixed(2), 'error');
        return;
      }
    }
  }

  const items = Object.values(cart).map(item => ({
    product_id: item.id,
    quantity: item.qty,
    price: item.price,
    sale_item_id: item.sale_item_id || null,
    sat: item.sat || false,
  }));

  const saleData = {
    items,
    tipo: saleType,
    client_id: clientId || null,
    total_amount: totalAmount,
    mode: currentMode,
  };

  if (currentMode === 'sale' && saleType !== 'transfer') {
    saleData.payment_method = window.selectedPayment || 'cash';
  }
  if (saleType === 'transfer') {
    saleData.transfer_source_id = transferSourceId || localStoreId || null;
    saleData.transfer_target_id = transferTargetId || null;
  }
  if (currentMode === 'devolucion' && returnSaleData) {
    saleData.original_sale_id = returnSaleData.sale_id;
  }

  submitSalePayload(saleData);
}

function escapeHtml(value) {
  return String(value == null ? '' : value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function showTransferReport(data) {
  const report = data.transfer_report || {};
  const orderId = report.local_order_id || data.transfer_order_id || '-';
  lastTransferOrderId = orderId !== '-' ? orderId : null;
  const sourceLabel = report.source_name || report.source_instance || 'Origen';
  const targetLabel = report.target_name || report.target_instance || 'Destino';
  $('#transfer-report-summary').textContent =
    'Orden #' + orderId + ' · ' + sourceLabel + ' → ' + targetLabel +
    ' · ' + (report.transferred_lines || 0) + ' línea(s), ' +
    (report.transferred_units || 0) + ' unidad(es) · Costo total: $' +
    Number(report.total_cost || 0).toFixed(2);

  const storesEl = $('#transfer-report-stores');
  if (storesEl) {
    const src = report.source_profile || { id: report.source_instance || '', name: report.source_name || '' };
    const tgt = report.target_profile || { id: report.target_instance || '', name: report.target_name || '' };
    const card = (title, p) => {
      const lines = [
        '<strong>' + title + '</strong>',
        escapeHtml((p.id || '') + ' - ' + (p.name || '')),
        p.address ? 'Dir: ' + escapeHtml(p.address) : '',
        p.admin_name ? 'Admin: ' + escapeHtml(p.admin_name) : '',
        p.phone ? 'Tel: ' + escapeHtml(p.phone) : '',
      ].filter(Boolean);
      return '<div style="border:1px solid #e5e7eb;border-radius:8px;padding:8px 10px;line-height:1.45;">' +
        lines.join('<br>') + '</div>';
    };
    storesEl.innerHTML = card('Origen', src) + card('Destino', tgt);
  }

  const body = $('#transfer-report-body');
  const lines = report.lines || [];
  if (!lines.length) {
    body.innerHTML = '<tr><td colspan="6" style="padding:12px;text-align:center;color:#888;">Sin líneas</td></tr>';
  } else {
    body.innerHTML = lines.map(line => {
      const ok = line.status === 'transferred';
      const color = ok ? '#2a7a4a' : '#c0392b';
      const label = ok ? 'Transferido' : 'Omitido';
      return '<tr style="border-top:1px solid #eee;">' +
        '<td style="padding:8px;">' + escapeHtml(line.name || line.target_product_name || '') + '</td>' +
        '<td style="padding:8px;">' + escapeHtml(line.barcode || '') + '</td>' +
        '<td style="padding:8px;text-align:center;">' + escapeHtml(line.quantity) + '</td>' +
        '<td style="padding:8px;text-align:right;">$' + Number(line.cost || 0).toFixed(2) + '</td>' +
        '<td style="padding:8px;text-align:center;color:' + color + ';font-weight:600;">' + label + '</td>' +
        '<td style="padding:8px;color:#666;">' + escapeHtml(line.reason || '') + '</td>' +
        '</tr>';
    }).join('');
  }
  $('#transfer-report-modal').classList.add('show');
}

function printTransferReport() {
  if (!lastTransferOrderId) { showToast('No hay orden para imprimir', 'warning'); return; }
  window.open('/im/transfer/' + lastTransferOrderId + '/ticket/?print=1', '_blank');
  closeTransferReport();
}

function closeTransferReport() {
  $('#transfer-report-modal').classList.remove('show');
  finishSale();
}

function finishSale() {
  clearCheckoutState();
  syncCartToSession({ saleCompleted: { message: '¡Gracias por su compra!', timestamp: Date.now() / 1000 } })
    .then(() => {
      closeCheckout();
      broadcastToDisplay('sale_completed');
      if (window.POSNet && !POSNet.isOnline()) {
        // The sale is already saved server-side; defer the page reset until
        // the link is back so the reload doesn't hang on a dead connection.
        reloadWhenOnline = true;
        showToast('Venta completada. Se recargará al volver la conexión.', 'warning');
      } else {
        setTimeout(() => location.reload(), 300);
      }
    });
}

function doPrintTicket() {
  $('#print-modal').classList.remove('show');
  showToast('🖶 Imprimiendo ticket...', 'success');
  const ticketTypeMap = { sale: 'sale', devolucion: 'devolution', cotizacion: 'quote' };
  const ticketType = ticketTypeMap[currentMode] || 'sale';
  fetch('/pos/print-jobs/', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({sale_id: window.lastSaleId, ticket_type: ticketType})
  }).finally(() => finishSale());
}

function skipPrint() {
  $('#print-modal').classList.remove('show');
  finishSale();
}

// ==================== DESPIECE ====================
// Called when adding a despiece product with no inventory: block the add,
// alert the cashier, and offer to run the conversion to create stock.
function offerDespieceConversion(product, qty) {
  if (!product.despiece_config_id) return;
  pendingDespieceAdd = { product, qty };
  const needed = Math.max(1, qty - (parseInt(product.stock) || 0));
  const prefill = Math.max(1, Math.min(Math.ceil(needed / (parseFloat(product.despiece_units_per) || 1)), parseInt(product.despiece_source_stock) || 1));
  const destName = product.compose_name || product.name || 'el producto';
  const srcName = product.despiece_source_name || 'el producto de origen';
  showConfirm('Sin inventario de "' + destName + '". ¿Convertir ' + srcName + ' → ' + destName + ' para generar inventario y vender?', () => {
    openDespieceModal({
      configId: product.despiece_config_id,
      sourceName: product.despiece_source_name,
      sourceStock: product.despiece_source_stock,
      unitsPer: product.despiece_units_per,
    }, prefill);
  }, () => { pendingDespieceAdd = null; });
}

function openDespieceModal(config, prefillQty) {
  currentDespieceConfig = {
    configId: config.configId || config.despieceConfigId,
    sourceName: config.sourceName || config.despieceSourceName || '',
    sourceStock: parseInt(config.sourceStock || config.despieceSourceStock) || 0,
    unitsPer: parseFloat(config.unitsPer || config.despieceUnitsPer) || 1,
  };
  if (!currentDespieceConfig.configId) { showToast('Este producto no tiene configuración de despiece', 'error'); return; }
  $('#despiece-source-name').textContent = currentDespieceConfig.sourceName;
  $('#despiece-source-stock').textContent = currentDespieceConfig.sourceStock + ' pz';
  $('#despiece-qty').value = Math.max(1, Math.min(parseInt(prefillQty) || 1, currentDespieceConfig.sourceStock || 1));
  updateDespiecePreview();
  $('#despiece-modal').classList.add('show');
}

function closeDespieceModal() {
  $('#despiece-modal').classList.remove('show');
  currentDespieceConfig = null;
  pendingDespieceAdd = null;
}

function despieceQtyDelta(delta) {
  const input = $('#despiece-qty');
  let val = parseInt(input.value) + delta;
  val = Math.max(1, Math.min(val, currentDespieceConfig?.sourceStock || 999));
  input.value = val;
  updateDespiecePreview();
}

function updateDespiecePreview() {
  const qty = parseInt($('#despiece-qty').value) || 0;
  const dest = qty * (currentDespieceConfig?.unitsPer || 1);
  $('#despiece-dest-qty').textContent = dest;
}

function confirmDespiece() {
  const qty = parseInt($('#despiece-qty').value) || 0;
  if (qty <= 0) { showToast('Escribe una cantidad válida', 'warning'); return; }
  if (qty > currentDespieceConfig.sourceStock) { showToast('Solo hay ' + currentDespieceConfig.sourceStock + ' disponibles', 'error'); return; }
  const pending = pendingDespieceAdd;
  showLoading(true);
  const url = '/im/product/despiece/' + currentDespieceConfig.configId + '/process/';
  const fd = new FormData();
  fd.append('source_quantity', qty);
  fd.append('csrfmiddlewaretoken', getCSRFToken());
  var xhr = new XMLHttpRequest();
  xhr.open('POST', url, true);
  xhr.onload = function() {
    showLoading(false);
    var data = null;
    try { data = JSON.parse(xhr.responseText); } catch (e) {}
    if (xhr.status >= 200 && xhr.status < 300 && data && data.success) {
      showToast('✅ Despiece: ' + data.source_quantity + ' → ' + data.destination_quantity + ' unidades creadas', 'success');
      if (pending) {
        // Conversion created sellable inventory: add the pending product to cart
        closeDespieceModal();
        refreshProductAndAdd(pending.product, pending.qty);
      } else {
        closeDespieceModal();
        refreshAfterDespiece();
      }
    } else { showToast('❌ ' + ((data && data.error) || 'No se pudo hacer el despiece'), 'error'); }
  };
  xhr.onerror = function() { showLoading(false); showToast('❌ Error de conexión', 'error'); };
  xhr.send(fd);
}

// After an icon-triggered despiece, refresh stock in place instead of reloading
// (a reload would wipe the cart). Keep cart items that still have enough stock.
function refreshAfterDespiece() {
  try { refreshSearchStock(); } catch (e) {}
  if (currentMode !== 'sale' || Object.keys(cart).length === 0) {
    renderCart();
    syncCartToSession();
    return;
  }
  const items = Object.values(cart).map(item => ({ product_id: item.id, quantity: item.qty }));
  validateStock(items)
  .then(data => {
    const failures = (data && data.items ? data.items : []).filter(i => !i.valid);
    const removed = [];
    failures.forEach(f => {
      const pid = String(f.product_id);
      if (cart[pid]) {
        removed.push(cart[pid].name || ('#' + pid));
        delete cart[pid];
      }
    });
    renderCart();
    syncCartToSession();
    if (removed.length) {
      showToast('Despiece hecho. Quitados por stock insuficiente: ' + removed.join(', '), 'warning');
    } else {
      showToast('Despiece hecho. Carrito conservado.', 'success');
    }
  })
  .catch(() => {
    // Could not verify stock; leave the cart untouched.
    renderCart();
    syncCartToSession();
  });
}

// Revert the last conversion of the current despiece config
function revertLastConversion() {
  if (!currentDespieceConfig || !currentDespieceConfig.configId) return;
  const configId = currentDespieceConfig.configId;
  showConfirm('¿Revertir la última conversión de este despiece?\nSe restaurará el origen y se quitarán las piezas creadas.', function() {
    showLoading(true);
    const fd = new FormData();
    fd.append('config_id', configId);
    fd.append('csrfmiddlewaretoken', getCSRFToken());
    var xhr = new XMLHttpRequest();
    xhr.open('POST', '/im/product/despiece/revert/', true);
    xhr.onload = function() {
      showLoading(false);
      var data = null;
      try { data = JSON.parse(xhr.responseText); } catch (e) {}
      if (xhr.status >= 200 && xhr.status < 300 && data && data.success) {
        showToast('✅ Revertido: ' + data.source_restored + ' unidad(es) de origen restaurada(s)', 'success');
        closeDespieceModal();
        setTimeout(() => location.reload(), 500);
      } else {
        showToast('❌ ' + ((data && data.error) || 'No se pudo revertir'), 'error');
      }
    };
    xhr.onerror = function() { showLoading(false); showToast('❌ Error de conexión', 'error'); };
    xhr.send(fd);
  });
}

// After a conversion, re-fetch the product (now ready to sell) and add it to cart.
function refreshProductAndAdd(product, qty) {
  fetch('/pos/product/?id=' + encodeURIComponent(product.id))
    .then(r => r.json())
    .then(data => {
      if (!data || data.error) {
        showToast('Inventario creado. Agrega el producto nuevamente', 'info');
        return;
      }
      if (qty > data.stock) {
        showToast('Solo ' + data.stock + ' disponibles tras la conversión', 'warning');
        return;
      }
      addScannedToCart(data, qty);
      if (searchQuery) fetchSearchResults(searchQuery);
    })
    .catch(() => showToast('Inventario creado. Agrega el producto nuevamente', 'info'));
}

// ==================== CUSTOMER DISPLAY ====================
function openDisplayLink() {
  const baseUrl = window.location.origin + '/pos/customer-display/?sk=' + encodeURIComponent(sessionKey);
  $('#display-url').value = baseUrl + '&activate=1';
  try { posChannel?.postMessage('sale_started'); } catch(e) {}
  window.open(baseUrl + '&activate=1', 'customer-display', 'width=800,height=600');
  $('#display-modal').classList.add('show');
}

function closeDisplayLink() { $('#display-modal').classList.remove('show'); }

function copyDisplayLink() {
  const input = $('#display-url');
  input.select(); input.setSelectionRange(0, 99999);
  navigator.clipboard.writeText(input.value).catch(() => {});
  showToast('Enlace copiado', 'success');
}

// ==================== TOAST ====================
function showToast(message, type) {
  const container = $('#toast-container');
  const toast = document.createElement('div');
  toast.className = 'toast toast-' + (type || 'info');
  toast.textContent = message;
  container.appendChild(toast);
  setTimeout(() => { toast.style.opacity = '0'; toast.style.transform = 'translateX(100%)'; setTimeout(() => toast.remove(), 300); }, 2500);
}

// ==================== CONFIRM ====================
function showConfirm(message, onConfirm, onCancel) {
  $('#confirm-modal').classList.add('show');
  $('#confirm-message').textContent = message;
  $('#confirm-yes').onclick = () => { $('#confirm-modal').classList.remove('show'); if (onConfirm) onConfirm(); };
  $('#confirm-no').onclick = () => { $('#confirm-modal').classList.remove('show'); if (onCancel) onCancel(); };
}

// ==================== LOADING ====================
function showLoading(show) { $('#loading-overlay').style.display = show ? 'flex' : 'none'; }

// ==================== GLOBAL ESCAPE ====================
function handleGlobalEscape() {
  if ($('#print-modal.show')) { $('#print-modal').classList.remove('show'); return; }
  if ($('#confirm-modal.show')) { $('#confirm-no').click(); return; }
  if ($('#despiece-modal.show')) { closeDespieceModal(); return; }
  if ($('#checkout-modal.show')) { closeCheckout(); return; }
  if ($('#settings-modal.show')) { closeSettings(); return; }
  if ($('#display-modal.show')) { closeDisplayLink(); return; }
  if ($('#qty-modal.show')) { closeQtyModal(); return; }
  if (selectedProductId) { clearSelection(); return; }
  if (searchQuery) { clearSearch(); return; }
}

// ==================== SCANNER POLLING ====================
function initScannerPoll() {
  if (!scannerConnected) return;
  if (scannerPollTimer) clearInterval(scannerPollTimer);
  scannerPollTimer = setInterval(function() {
    fetch('/pos/scanner-poll/')
      .then(r => r.json())
      .then(data => {
        if (data && data.barcode) {
          lookupBarcode(data.barcode);
        }
      })
      .catch(function() {});
  }, 1000);
}

function toggleScannerConnection() {
  scannerConnected = !scannerConnected;
  const btn = $('#scanner-toggle');
  if (scannerConnected) {
    btn.innerHTML = '🔗 Remoto';
    btn.classList.add('remote-active');
    initScannerPoll();
  } else {
    btn.innerHTML = '💻 Local';
    btn.classList.remove('remote-active');
    if (scannerPollTimer) {
      clearInterval(scannerPollTimer);
      scannerPollTimer = null;
    }
  }
}

// ==================== FULLSCREEN ====================
function toggleFullscreen() {
  if (!document.fullscreenElement && !document.webkitFullscreenElement) {
    const el = document.documentElement;
    if (el.requestFullscreen) {
      el.requestFullscreen();
    } else if (el.webkitRequestFullscreen) {
      el.webkitRequestFullscreen();
    }
  } else {
    if (document.exitFullscreen) {
      document.exitFullscreen();
    } else if (document.webkitExitFullscreen) {
      document.webkitExitFullscreen();
    }
  }
}

document.addEventListener('fullscreenchange', updateFullscreenIcon);
document.addEventListener('webkitfullscreenchange', updateFullscreenIcon);
function updateFullscreenIcon() {
  const btn = $('#fullscreen-btn');
  if (!btn) return;
  btn.textContent = !!(document.fullscreenElement || document.webkitFullscreenElement) ? '⛶' : '⛶';
}

// ==================== SALE TYPE (Mayoreo / Transfer) ====================
function repriceCart() {
  Object.values(cart).forEach(item => {
    if (item.is_return) return; // returns keep their original price
    if (saleType === 'transfer') {
      item.price = (item.price_cost != null) ? item.price_cost : item.price;
    } else if (saleType === 'mayoreo') {
      item.price = (item.price_mayoreo != null) ? item.price_mayoreo : item.price;
    } else {
      item.price = (item.price_list != null) ? item.price_list : item.price;
    }
    item.tipo = saleType;
  });
  renderCart();
}

function syncSaleTypeButtons() {
  const mayBtn = $('#toggleMayoreoBtn');
  const trBtn = $('#toggleTransferBtn');
  if (mayBtn) mayBtn.classList.toggle('sale-type-active', saleType === 'mayoreo');
  if (trBtn) trBtn.classList.toggle('sale-type-active', saleType === 'transfer');
}

function setSaleType(type) {
  const prev = saleType;
  saleType = type;
  if (saleStarted) updateSaleTypeDisplay();
  repriceCart();
  syncSaleTypeButtons();
  applyTransferVisual();
  syncCartToSession();
  if (prev === 'transfer' && type !== 'transfer') {
    if (Object.keys(cart).length) {
      cart = {};
      lastAddedId = null;
      renderCart();
      syncCartToSession();
      showToast('Carrito vaciado al salir de transferencia', 'info');
    }
    reloadCatalogForSource();
  }
  const labels = { menudeo: 'Menudeo', mayoreo: 'Mayoreo', transfer: 'Transferencia' };
  showToast('Modo: ' + (labels[saleType] || 'Menudeo'), 'info');
}

function getStoreById(storeId) {
  return (transferStores || []).find(s => s.id === storeId) || null;
}

function storeOptionLabel(store) {
  if (!store) return '';
  let label = (store.id || '?') + ' - ' + (store.name || store.id || '?');
  if (!store.is_local && !store.reachable) label += ' (no disponible)';
  return label;
}

function applyTransferVisual() {
  const active = saleType === 'transfer';
  document.body.classList.toggle('transfer-mode', active);
  if (typeof updateCheckoutButton === 'function') updateCheckoutButton();
  const banner = document.getElementById('transfer-banner');
  if (!banner) return;
  if (!active) {
    banner.style.display = 'none';
    return;
  }
  const info = transferInfoCache || {};
  const src = getStoreById(transferSourceId) || info.source || {};
  const tgt = getStoreById(transferTargetId) || info.target || {};
  const srcText = (src.id || '?') + ' - ' + (src.name || 'Origen');
  const tgtText = tgt.id ? ((tgt.id || '?') + ' - ' + (tgt.name || 'Destino')) : 'Destino no disponible';
  const routeEl = document.getElementById('transfer-banner-route');
  const contactEl = document.getElementById('transfer-banner-contact');
  if (routeEl) routeEl.textContent = 'Origen: ' + srcText + ' → Destino: ' + tgtText;
  if (contactEl) {
    const contact = [];
    if (src.admin_name) contact.push('Admin origen: ' + src.admin_name);
    if (src.phone) contact.push('Tel: ' + src.phone);
    if (tgt.admin_name) contact.push('Admin destino: ' + tgt.admin_name);
    if (tgt.phone) contact.push('Tel destino: ' + tgt.phone);
    contactEl.textContent = contact.join(' · ');
  }
  banner.style.display = 'flex';
  if (typeof updateCheckoutButton === 'function') updateCheckoutButton();
}

function renderStoreInfoCard(title, store) {
  if (!store) return '<div class="border rounded p-2" style="border:1px solid #e5e7eb;border-radius:8px;padding:8px 10px;line-height:1.45;">' +
    '<strong>' + escapeHtml(title) + '</strong><br><span style="color:#888;">No seleccionado</span></div>';
  const rows = [
    '<strong>' + escapeHtml(title) + '</strong>',
    escapeHtml((store.id || '?') + ' - ' + (store.name || store.id || '')),
  ];
  if (store.address) rows.push('Dir: ' + escapeHtml(store.address));
  if (store.admin_name) rows.push('Admin: ' + escapeHtml(store.admin_name));
  if (store.phone) rows.push('Tel: ' + escapeHtml(store.phone));
  if (!store.is_local && !store.reachable) {
    rows.push('<span style="color:#b91c1c;">' + escapeHtml(store.error || 'No disponible') + '</span>');
  }
  return '<div style="border:1px solid #e5e7eb;border-radius:8px;padding:8px 10px;line-height:1.45;">' +
    rows.join('<br>') + '</div>';
}

function updateTransferSetupCards() {
  const srcSel = $('#transfer-source-select');
  const tgtSel = $('#transfer-target-select');
  const src = getStoreById(srcSel ? srcSel.value : '');
  const tgt = getStoreById(tgtSel ? tgtSel.value : '');
  const wrap = $('#transfer-setup-stores');
  if (wrap) {
    wrap.innerHTML = renderStoreInfoCard('Origen', src) + renderStoreInfoCard('Destino', tgt);
  }
  const warn = $('#transfer-setup-warning');
  const btn = $('#transfer-setup-continue');
  let valid = !!(src && tgt && src.id !== tgt.id);
  let message = '';
  if (!tgt && transferStores.length < 2) {
    message = 'No hay otra sucursal configurada. Pide a un administrador que agregue otra instancia.';
  } else if (src && tgt && src.id === tgt.id) {
    message = 'El origen y el destino deben ser diferentes.';
  } else if (src && !src.reachable) {
    message = 'La instancia origen no está disponible.';
  } else if (tgt && !tgt.reachable) {
    message = 'La instancia destino no está disponible: ' + (tgt.error || 'sin conexión');
  } else if (src && tgt) {
    message = 'Se transferirán productos de ' + (src.id + ' - ' + src.name) +
      ' hacia ' + (tgt.id + ' - ' + tgt.name) + '.';
  }
  if (warn) warn.textContent = message;
  if (btn) btn.disabled = !valid || !src.reachable || !tgt.reachable;
}

function renderTransferSetup() {
  const srcSel = $('#transfer-source-select');
  const tgtSel = $('#transfer-target-select');
  if (!srcSel || !tgtSel) return;
  const prevSource = transferSourceId || localStoreId || ((transferStores[0] || {}).id || '');
  const prevTarget = transferTargetId || '';
  srcSel.innerHTML = transferStores.map(function(store) {
    return '<option value="' + escapeHtml(store.id) + '">' + escapeHtml(storeOptionLabel(store)) + '</option>';
  }).join('');
  if (transferStores.some(function(s) { return s.id === prevSource; })) {
    srcSel.value = prevSource;
  }
  const targets = transferStores.filter(function(s) { return s.id !== srcSel.value; });
  tgtSel.innerHTML = targets.length
    ? targets.map(function(store) {
        return '<option value="' + escapeHtml(store.id) + '">' + escapeHtml(storeOptionLabel(store)) + '</option>';
      }).join('')
    : '<option value="">-- Sin destino --</option>';
  if (targets.some(function(s) { return s.id === prevTarget; })) {
    tgtSel.value = prevTarget;
  } else if (targets.length) {
    tgtSel.value = targets[0].id;
  }
  transferSourceId = srcSel.value || transferSourceId;
  transferTargetId = tgtSel.value || null;
  updateTransferSetupCards();
}

function onTransferSetupChange() {
  const srcSel = $('#transfer-source-select');
  const tgtSel = $('#transfer-target-select');
  if (!srcSel || !tgtSel) return;
  const currentTarget = tgtSel.value;
  const targets = transferStores.filter(function(s) { return s.id !== srcSel.value; });
  tgtSel.innerHTML = targets.length
    ? targets.map(function(store) {
        return '<option value="' + escapeHtml(store.id) + '">' + escapeHtml(storeOptionLabel(store)) + '</option>';
      }).join('')
    : '<option value="">-- Sin destino --</option>';
  if (targets.some(function(s) { return s.id === currentTarget; })) {
    tgtSel.value = currentTarget;
  } else if (targets.length) {
    tgtSel.value = targets[0].id;
  }
  updateTransferSetupCards();
}

function closeTransferSetup() {
  $('#transfer-setup-modal').classList.remove('show');
  pendingTransferCallback = null;
  stopTransferGuide();
}

function reloadCatalogForSource() {
  clearTimeout(searchStockTimer);
  searchIndex = [];
  searchIndexById = {};
  searchQuery = '';
  selectedProductId = null;
  selectedProductData = null;
  qtyValue = '1';
  const input = $('#search-input');
  if (input) input.value = '';
  updateSearchInput();
  clearSearchResults();
  loadSearchIndex();
}

function confirmTransferSetup() {
  const srcSel = $('#transfer-source-select');
  const tgtSel = $('#transfer-target-select');
  const src = getStoreById(srcSel ? srcSel.value : '');
  const tgt = getStoreById(tgtSel ? tgtSel.value : '');
  if (!src || !tgt || src.id === tgt.id) {
    showToast('Selecciona origen y destino diferentes', 'warning');
    return;
  }
  if (!src.reachable || !tgt.reachable) {
    showToast('La instancia seleccionada no está disponible', 'error');
    return;
  }
  const oldSource = transferSourceId;
  transferSourceId = src.id;
  transferTargetId = tgt.id;
  transferInfoCache = { source: src, target: tgt };
  $('#transfer-setup-modal').classList.remove('show');
  const sourceIsRemote = transferSourceId !== localStoreId;
  if (Object.keys(cart).length && oldSource !== transferSourceId && (oldSource || sourceIsRemote)) {
    cart = {};
    lastAddedId = null;
    renderCart();
    syncCartToSession();
    showToast('Carrito vaciado por cambio de origen', 'info');
  }
  const callback = pendingTransferCallback;
  pendingTransferCallback = null;
  if (callback) {
    callback();
  } else {
    saleType = 'transfer';
    if (saleStarted) updateSaleTypeDisplay();
    repriceCart();
    syncSaleTypeButtons();
    applyTransferVisual();
    syncCartToSession();
  }
  reloadCatalogForSource();
}

function openTransferSetup() {
  pendingTransferCallback = null;
  fetchTransferInfoAndOpenSetup();
}


// ==================== TRANSFER GUIDED HINT (HAND) ====================
function ensureTransferGuideElements() {
  var state = transferGuideState;
  if (!state.tooltip) {
    var tip = document.createElement('div');
    tip.id = 'transfer-guide-tooltip';
    tip.className = 'pos-guide-tooltip hidden';
    tip.setAttribute('role', 'status');
    tip.innerHTML = '<span class="pos-guide-step"></span>' +
      '<div class="pos-guide-text"></div>' +
      '<div class="pos-guide-actions">' +
      '<button type="button" class="pos-guide-next hidden">Siguiente</button>' +
      '<button type="button" class="pos-guide-skip">Saltar guía</button>' +
      '</div>';
    document.body.appendChild(tip);

    var hand = document.createElement('div');
    hand.className = 'pos-guide-hand hidden';
    hand.setAttribute('aria-hidden', 'true');
    hand.textContent = '👆';
    document.body.appendChild(hand);

    state.tooltip = tip;
    state.hand = hand;
    state.stepEl = tip.querySelector('.pos-guide-step');
    state.textEl = tip.querySelector('.pos-guide-text');
    state.nextBtn = tip.querySelector('.pos-guide-next');

    tip.querySelector('.pos-guide-skip').addEventListener('click', function () {
      transferGuideState.skipped = true;
      stopTransferGuide();
    });
    state.nextBtn.addEventListener('click', function () {
      if (transferGuideState.phase === 'setup' && transferGuideState.setupStep < 2) {
        transferGuideState.setupStep += 1;
        updateTransferGuide();
      }
    });
  }

  if (!state.listenersBound) {
    var src = $('#transfer-source-select');
    var tgt = $('#transfer-target-select');
    if (src) {
      src.addEventListener('change', function () {
        if (transferGuideState.active && transferGuideState.phase === 'setup' && transferGuideState.setupStep === 0) {
          transferGuideState.setupStep = 1;
          updateTransferGuide();
        }
      });
    }
    if (tgt) {
      tgt.addEventListener('change', function () {
        if (transferGuideState.active && transferGuideState.phase === 'setup' && transferGuideState.setupStep <= 1) {
          transferGuideState.setupStep = 2;
          updateTransferGuide();
        }
      });
    }
    window.addEventListener('resize', function () {
      if (transferGuideState.active) updateTransferGuide();
    });
    state.listenersBound = true;
  }
}

function hideTransferGuideVisuals() {
  var state = transferGuideState;
  if (state.targetEl) {
    state.targetEl.classList.remove('pos-guide-target');
    state.targetEl = null;
  }
  if (state.tooltip) state.tooltip.classList.add('hidden');
  if (state.hand) state.hand.classList.add('hidden');
}

function stopTransferGuide() {
  var state = transferGuideState;
  if (state.timer) {
    clearInterval(state.timer);
    state.timer = null;
  }
  state.active = false;
  state.phase = 'setup';
  state.setupStep = 0;
  hideTransferGuideVisuals();
}

function startTransferGuide() {
  var state = transferGuideState;
  if (state.skipped) return;
  ensureTransferGuideElements();
  state.active = true;
  state.phase = 'setup';
  state.setupStep = 0;
  state.startedAt = Date.now();
  if (state.timer) clearInterval(state.timer);
  state.timer = setInterval(updateTransferGuide, 200);
  updateTransferGuide();
}

function computeTransferGuideStep() {
  var state = transferGuideState;
  var setupModal = $('#transfer-setup-modal');
  if (setupModal && setupModal.classList.contains('show')) {
    if (state.phase !== 'setup') {
      state.phase = 'setup';
      state.setupStep = 0;
    }
    if (state.setupStep === 0) {
      return {
        key: 'setup_source',
        number: 1,
        target: $('#transfer-source-select'),
        text: 'Elige la sucursal de origen: de aquí salen los productos.',
      };
    }
    if (state.setupStep === 1) {
      return {
        key: 'setup_target',
        number: 2,
        target: $('#transfer-target-select'),
        text: 'Elige la sucursal de destino: aquí van a llegar los productos.',
      };
    }
    return {
      key: 'setup_continue',
      number: 3,
      target: $('#transfer-setup-continue'),
      text: 'Revisa la ruta y toca Continuar.',
    };
  }

  if (saleType !== 'transfer') return null;
  state.phase = 'sale';

  var reportModal = $('#transfer-report-modal');
  if (reportModal && reportModal.classList.contains('show')) {
    return {
      key: 'report',
      number: 8,
      target: reportModal.querySelector('.modal-actions'),
      text: '¡Listo! Imprime el ticket o toca Omitir para cerrar.',
    };
  }

  var approvalModal = $('#transfer-approval-modal');
  if (approvalModal && approvalModal.classList.contains('show')) {
    return {
      key: 'approval',
      number: 7,
      target: $('#confirm-transfer-approval-btn'),
      text: 'Revisa la ruta y el costo total; toca Aprobar transferencia.',
    };
  }

  var qtyModal = $('#qty-modal');
  if (qtyModal && qtyModal.classList.contains('show')) {
    return {
      key: 'qty',
      number: 5,
      target: qtyModal.querySelector('.qty-add-btn'),
      text: 'Ajusta la cantidad si hace falta y toca Agregar.',
    };
  }

  if (Object.keys(cart).length > 0) {
    return {
      key: 'checkout',
      number: 6,
      target: $('#checkout-btn'),
      text: 'Cuando ya estén los productos, toca APROBAR.',
    };
  }

  return {
    key: 'search',
    number: 4,
    target: $('#search-input'),
    text: 'Busca el producto que quieres transferir por nombre, clave o código.',
  };
}

function renderTransferGuide(step, target) {
  var state = transferGuideState;
  var tip = state.tooltip;
  var hand = state.hand;
  if (!tip || !hand || !target) return;

  var rect = target.getBoundingClientRect();
  if (rect.width === 0 && rect.height === 0) {
    hideTransferGuideVisuals();
    return;
  }

  state.stepEl.textContent = 'Paso ' + step.number + ' de 8';
  state.textEl.textContent = step.text;
  var isSetupStep = step.key === 'setup_source' || step.key === 'setup_target';
  state.nextBtn.classList.toggle('hidden', !isSetupStep);

  tip.classList.remove('hidden');
  hand.classList.remove('hidden');
  tip.style.visibility = 'hidden';

  var tipRect = tip.getBoundingClientRect();
  var viewportW = window.innerWidth;
  var viewportH = window.innerHeight;
  var handSize = 46;
  var spaceBelow = viewportH - rect.bottom;
  var putBelow = spaceBelow >= (tipRect.height + handSize + 24);

  hand.textContent = putBelow ? '👆' : '👇';
  var handTop = putBelow ? rect.bottom + 4 : rect.top - handSize - 4;
  handTop = Math.max(4, Math.min(viewportH - handSize - 4, handTop));
  var tipTop = putBelow ? handTop + handSize + 2 : handTop - tipRect.height - 2;
  tipTop = Math.max(8, Math.min(viewportH - tipRect.height - 8, tipTop));

  var centerX = rect.left + rect.width / 2;
  var handLeft = Math.max(6, Math.min(viewportW - handSize - 6, centerX - handSize / 2));
  var tipLeft = Math.max(12, Math.min(viewportW - tipRect.width - 12, centerX - tipRect.width / 2));

  hand.style.left = handLeft + 'px';
  hand.style.top = handTop + 'px';
  tip.style.left = tipLeft + 'px';
  tip.style.top = tipTop + 'px';
  tip.style.visibility = '';
}

function updateTransferGuide() {
  var state = transferGuideState;
  if (!state.active) return;

  var step = computeTransferGuideStep();
  if (!step || !step.target) {
    hideTransferGuideVisuals();
    if (Date.now() - state.startedAt > 5000) {
      var setupModal = $('#transfer-setup-modal');
      if ((!setupModal || !setupModal.classList.contains('show')) && saleType !== 'transfer') {
        stopTransferGuide();
      }
    }
    return;
  }

  if (state.targetEl !== step.target) {
    if (state.targetEl) state.targetEl.classList.remove('pos-guide-target');
    step.target.classList.add('pos-guide-target');
    state.targetEl = step.target;
  }
  renderTransferGuide(step, step.target);
}

function requestTransferMode(onConfirm) {
  startTransferGuide();
  pendingTransferCallback = onConfirm || null;
  fetchTransferInfoAndOpenSetup();
}

function fetchTransferInfoAndOpenSetup() {
  fetch('/pos/transfer-info/', { headers: { 'Accept': 'application/json' } })
    .then(r => r.json())
    .then(data => {
      if (!data || !data.success) {
        pendingTransferCallback = null;
        stopTransferGuide();
        showToast('Error: ' + ((data && data.error) || 'No se pudo cargar la transferencia'), 'error');
        return;
      }
      transferStores = Array.isArray(data.stores) ? data.stores : [];
      localStoreId = data.local_id || (data.source && data.source.id) || null;
      if (!transferSourceId) transferSourceId = localStoreId;
      if (!transferTargetId && data.target) transferTargetId = data.target.id;
      renderTransferSetup();
      $('#transfer-setup-modal').classList.add('show');
    })
    .catch(() => {
      pendingTransferCallback = null;
      stopTransferGuide();
      showToast('Sin conexión al cargar datos de transferencia', 'error');
    });
}

function initSaleTypeButtons() {
  const mayBtn = $('#toggleMayoreoBtn');
  if (mayBtn) {
    mayBtn.addEventListener('click', function () {
      setSaleType(saleType === 'mayoreo' ? 'menudeo' : 'mayoreo');
    });
  }
  const trBtn = $('#toggleTransferBtn');
  if (trBtn) {
    trBtn.addEventListener('click', function () {
      if (saleType === 'transfer') {
        setSaleType('menudeo');
      } else {
        requestTransferMode(() => setSaleType('transfer'));
      }
    });
  }
  syncSaleTypeButtons();
  applyTransferVisual();
}

// ==================== CONNECTION MONITOR ====================
function checkoutLabel() {
  if (currentMode === 'devolucion') return '🔄 DEVOLVER';
  if (currentMode === 'cotizacion') return '📄 COTIZAR';
  if (saleType === 'transfer') return '🏷️ APROBAR';
  return '💳 COBRAR';
}

function updateCheckoutButton() {
  const btn = $('#checkout-btn');
  if (!btn) return;
  const online = !window.POSNet || POSNet.isOnline();
  btn.disabled = !online;
  btn.textContent = online ? checkoutLabel() : '⚠️ Sin conexión';
}

function updateConnStatus(state) {
  const online = (state === 'online');
  const el = $('#conn-status');
  if (el) {
    const clsMap = { online: 'conn-online', offline: 'conn-offline', reconnecting: 'conn-reconnecting' };
    const labelMap = { online: '● Conectado', offline: '● Sin conexión', reconnecting: '● Reconectando…' };
    el.className = 'conn-status ' + (clsMap[state] || clsMap.reconnecting);
    el.textContent = labelMap[state] || labelMap.reconnecting;
  }
  document.body.classList.toggle('is-offline', !online);
  updateCheckoutButton();
}

function initConnectionMonitor() {
  if (!window.POSNet) return;
  POSNet.init({
    onState: updateConnStatus,
    onReconnect: function () {
      console.log('Connection restored — resyncing');
      flushPendingCartSync();
      try { refreshSearchStock(); } catch (e) {}
      if (scannerConnected) { try { initScannerPoll(); } catch (e) {} }
      if (reloadWhenOnline) { reloadWhenOnline = false; location.reload(); }
    },
  });
}

// ==================== INIT ====================
document.addEventListener('DOMContentLoaded', function() {
  sessionKey = DISPLAY_SESSION_KEY;

  // Init native keyboard
  initNativeKeyboard();

  // Init keyboard safe area (keeps modal buttons above on-screen keyboard)
  initKeyboardSafeArea();

  // Init search
  initSearch();

  // Init scanner polling (default: remote)
  initScannerPoll();

  // Init mayoreo toggle button
  initSaleTypeButtons();

  // Monitor server reachability / recovery
  initConnectionMonitor();

  // Init mode buttons
  $$('.mode-btn').forEach(btn => {
    btn.addEventListener('click', function(e) {
      e.preventDefault();
      setMode(this.dataset.mode);
    });
  });

  // Init audio on user interaction
  document.addEventListener('click', initBeeps);
  document.addEventListener('touchstart', initBeeps);

  // Show idle state
  const idle = $('#pl-idle');
  if (idle) idle.style.display = 'flex';

  // Cart always visible, render empty state
  renderCart();

  // Enter fullscreen by default
  const el = document.documentElement;
  if (el.requestFullscreen) {
    el.requestFullscreen();
  } else if (el.webkitRequestFullscreen) {
    el.webkitRequestFullscreen();
  }
});
