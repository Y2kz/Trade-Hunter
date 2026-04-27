// Configuration
let currentHuntList = { ETFs: [], Stocks: [] };
const TRADEWISE_URL = "http://localhost:5000";

// UI Elements
const huntBtn = document.getElementById('huntBtn');
const manageBtn = document.getElementById('manageBtn');
const walletValue = document.getElementById('walletValue');
const topupAmount = document.getElementById('topupAmount');
const topupBtn = document.getElementById('topupBtn');
const withdrawBtn = document.getElementById('withdrawBtn');
const resetWalletBtn = document.getElementById('resetWalletBtn');
const appModeSelect = document.getElementById('appMode');
const stopHuntBtn = document.getElementById('stopHuntBtn');
const loadingStatus = document.getElementById('loadingStatus');
const loadingText = document.getElementById('loadingText');
const dashboard = document.getElementById('dashboard');
const statusDot = document.querySelector('.status-dot');
const statusText = document.querySelector('.status-text');
const refreshTimerEl = document.getElementById('refreshTimer');
const statDate = document.getElementById('statDate');
const statTrades = document.getElementById('statTrades');
const statProfit = document.getElementById('statProfit');
const executeAllBtn = document.getElementById('executeAllBtn');
const refreshPositionsBtn = document.getElementById('refreshPositions');
const clearSimBtn = document.getElementById('clearSimBtn');
const simBody = document.getElementById('simBody');
const exportCsvBtn = document.getElementById('exportCsvBtn');

// Modal Elements
const manageModal = document.getElementById('manageModal');
const closeManage = document.getElementById('closeManage');
const etfInput = document.getElementById('etfInput');
const stockInput = document.getElementById('stockInput');
const confirmModal = document.getElementById('confirmModal');
const confirmTitle = document.getElementById('confirmTitle');
const confirmMessage = document.getElementById('confirmMessage');
const confirmAction = document.getElementById('confirmAction');
const confirmCancel = document.getElementById('confirmCancel');
const saveListBtn = document.getElementById('saveListBtn');

// --- Initialization & Connection Check ---

async function checkConnection() {
    try {
        const response = await fetch(`${TRADEWISE_URL}/api/search?q=A`);
        if (response.ok) {
            statusDot.className = 'status-dot online';
            statusText.textContent = 'TradeWise: Online';
            return true;
        }
    } catch (e) {
        statusDot.className = 'status-dot offline';
        statusText.textContent = 'TradeWise: Offline';
    }
    return false;
}

async function loadHuntList() {
    try {
        const response = await fetch('/api/hunt-list');
        currentHuntList = await response.json();
        etfInput.value = currentHuntList.ETFs.join(', ');
        stockInput.value = currentHuntList.Stocks.join(', ');
    } catch (e) {
        console.error("Failed to load hunt list", e);
    }
}

// --- Auto-Refresh Logic (2m +/- 30s) ---
let nextRefreshTime = 0;

function scheduleNextRefresh() {
    // 90s to 150s range (2m +/- 30s)
    const jitter = (Math.random() * 60 - 30); 
    const delaySeconds = 120 + jitter;
    nextRefreshTime = Date.now() + (delaySeconds * 1000);
    
    setTimeout(async () => {
        if (appModeSelect.value === 'auto' || appModeSelect.value === 'semi-auto') {
            console.log(`${appModeSelect.value} active: Performing automated hunt...`);
            await performHunt();
        } else {
            console.log("Manual mode: Auto-refreshing pricing...");
            await refreshSimPrices();
        }
        scheduleNextRefresh();
    }, delaySeconds * 1000);
}

function updateCountdown() {
    const remaining = Math.max(0, Math.floor((nextRefreshTime - Date.now()) / 1000));
    const mins = Math.floor(remaining / 60);
    const secs = remaining % 60;
    refreshTimerEl.textContent = `Next: ${mins}m ${secs}s`;
}

// --- Hunt Logic ---

// Init appMode from localStorage
const savedMode = localStorage.getItem('appMode');
if (savedMode) appModeSelect.value = savedMode;
appModeSelect.addEventListener('change', () => {
    localStorage.setItem('appMode', appModeSelect.value);
    const modeName = appModeSelect.options[appModeSelect.selectedIndex].text;
    showToast(`Mode set to ${modeName}`, 'info');
});

huntBtn.addEventListener('click', performHunt);

exportCsvBtn.addEventListener('click', () => {
    window.location.href = '/api/simulate/export';
});

executeAllBtn.onclick = async () => {
    const cards = document.getElementById('allocationGrid').querySelectorAll('.alloc-card');
    if (cards.length === 0) {
        showToast("No suggestions to execute", "info");
        return;
    }
    
    executeAllBtn.disabled = true;
    executeAllBtn.textContent = "Executing...";
    
    for (const card of cards) {
        const buyBtn = card.querySelector('.simulate-btn');
        if (buyBtn && !buyBtn.disabled) {
            buyBtn.click();
            // Wait a bit for the animation/toast
            await new Promise(r => setTimeout(r, 800));
        }
    }
    
    executeAllBtn.textContent = "Executed All";
    setTimeout(() => {
        executeAllBtn.style.display = 'none';
        executeAllBtn.disabled = false;
        executeAllBtn.textContent = "Execute All";
    }, 2000);
};

async function performHunt() {
    // Get latest wallet balance first
    let walletBalance = 0;
    try {
        const statsResp = await fetch('/api/simulate/stats');
        const stats = await statsResp.json();
        walletBalance = stats.wallet_balance;
    } catch(e) {
        showToast("Could not retrieve wallet balance", "error");
        return;
    }

    if (walletBalance <= 100) {
        showToast("Wallet is empty. AI will analyze but no new buys can execute.", "info");
    }

    loadingStatus.style.display = 'flex';
    loadingText.textContent = "AI Analyzing Market...";
    huntBtn.style.display = 'none';
    stopHuntBtn.style.display = 'inline-block';
    
    try {
        const response = await fetch('/api/hunt', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ 
                budget: walletBalance,
                mode: appModeSelect.value 
            })
        });

        if (!response.ok) {
            const errorText = await response.text();
            console.error("Server error:", errorText);
            showToast(`Server Error: ${response.status}. Please check backend logs.`, "error");
            resetHuntUI();
            return;
        }

        const data = await response.json();
        
        if (data.message === "Hunt cancelled") {
            showToast("Hunt stopped", "info");
        } else {
            if (data.auto_executed && data.auto_executed.length > 0) {
                const symbols = data.auto_executed.map(t => t.symbol).join(', ');
                showToast(`Auto-Pilot BUY: Executed ${symbols}`, "success");
            }
            if (data.auto_exits && data.auto_exits.closed_count > 0) {
                const symbols = data.auto_exits.symbols.join(', ');
                showToast(`Auto-Pilot SELL: Closed targets for ${symbols}`, "success");
            }
            
            renderDashboard(data);
            dashboard.style.display = 'grid';
            loadSimulations();
        }
    } catch (error) {
        console.error("Hunt error:", error);
        showToast("Connection error. Check backend status.", "error");
    } finally {
        resetHuntUI();
    }
}

function resetHuntUI() {
    loadingStatus.style.display = 'none';
    huntBtn.style.display = 'inline-block';
    stopHuntBtn.style.display = 'none';
    huntBtn.disabled = false;
    stopHuntBtn.disabled = false;
    stopHuntBtn.textContent = "Stop Hunt";
}

async function stopHunt() {
    stopHuntBtn.disabled = true;
    stopHuntBtn.textContent = "Stopping...";
    try {
        await fetch('/api/hunt/stop', { method: 'POST' });
    } catch(e) {}
}

stopHuntBtn.addEventListener('click', stopHunt);

async function renderDashboard(data) {
    renderAssetList('etfList', data.market_data.ETFs);
    renderAssetList('stockList', data.market_data.Stocks);

    const strategyBox = document.getElementById('aiStrategy');
    const allocationGrid = document.getElementById('allocationGrid');
    const suggestion = data.suggestion;

    if (suggestion.error) {
        strategyBox.innerHTML = `<span style="color: var(--danger)">${suggestion.error}</span>`;
        allocationGrid.innerHTML = '';
        executeAllBtn.style.display = 'none';
        return;
    }

    strategyBox.innerHTML = suggestion.strategy_summary;
    allocationGrid.innerHTML = '';
    
    const items = suggestion.allocation || [];
    executeAllBtn.style.display = items.length > 0 ? 'block' : 'none';

    for (const item of items) {
        const marketAsset = [...data.market_data.ETFs, ...data.market_data.Stocks].find(a => a.symbol === item.symbol);
        item.price = marketAsset ? marketAsset.price : 0;
        item.is_fallback = marketAsset ? marketAsset.is_fallback : false;
        
        const calcData = await getBrokerageCalculation(item);
        const card = createAllocationCard(item, calcData);
        allocationGrid.appendChild(card);
    }
    
    await loadSimulations();
}

async function getBrokerageCalculation(item) {
    const isETF = item.symbol.toUpperCase().includes('BEES') || 
                  item.symbol.toUpperCase().includes('ETF') || 
                  item.symbol.toUpperCase().includes('GOLD') || 
                  item.symbol.toUpperCase().includes('SILVER');
                  
    const isExempt = item.symbol.toUpperCase().includes('LIQUID') || 
                     item.symbol.toUpperCase().includes('CASH');

    try {
        const response = await fetch(`${TRADEWISE_URL}/api/calculate`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                buy_price: item.price || 0,
                sell_price: item.target_price || (item.price * 1.02),
                quantity: item.quantity,
                mode: item.mode || 'delivery',
                is_etf: isETF,
                is_exempt: isExempt
            })
        });
        return await response.json();
    } catch (e) { return null; }
}

function createAllocationCard(item, calc) {
    const card = document.createElement('div');
    card.className = 'alloc-card';
    
    const profit = calc ? calc.net_profit : 0;
    const charges = calc ? calc.total_charges : 0;
    const sentimentClass = (item.sentiment_score || 5) >= 7 ? 'bullish' : 'bearish';
    const sentimentEmoji = (item.sentiment_score || 5) >= 7 ? '🚀' : '⚖️';

    const isExempt = item.symbol.toUpperCase().includes('LIQUID') || 
                     item.symbol.toUpperCase().includes('CASH');

    card.innerHTML = `
        <div class="alloc-header">
            <div class="alloc-main">
                <span class="alloc-symbol">${item.symbol}</span>
                <div class="sentiment-badge ${sentimentClass}" title="${item.sentiment_analysis || ''}">
                    ${sentimentEmoji} Score: ${item.sentiment_score || 'N/A'}/10
                </div>
                <div class="alloc-inputs-row">
                    <div class="input-group-sm">
                        <label>Mode</label>
                        <select id="mode-${item.symbol}" class="mode-input" style="width: 85px;">
                            <option value="delivery" selected>Delivery</option>
                            <option value="intraday">Intraday</option>
                        </select>
                    </div>
                    <div class="input-group-sm">
                        <label>Qty</label>
                        <input type="number" id="qty-${item.symbol}" value="${item.quantity}" min="1" class="mode-input" style="width: 60px;">
                    </div>
                    <span class="alloc-at-symbol">@</span>
                    <div class="input-group-sm">
                        <label>Entry</label>
                        <span class="alloc-entry-price">₹${item.price.toFixed(2)}</span>
                    </div>
                    <div class="input-group-sm">
                        <label>Target</label>
                        <input type="number" id="tgt-${item.symbol}" value="${(item.target_price || item.price * 1.01).toFixed(2)}" step="0.05" class="mode-input" style="width: 80px;" placeholder="Target">
                    </div>
                </div>
                <div class="exempt-check">
                    <input type="checkbox" id="exempt-${item.symbol}" ${isExempt ? 'checked' : ''}>
                    <label for="exempt-${item.symbol}">Tax Exempt</label>
                </div>
            </div>
            <div class="alloc-actions">
                <button class="btn-sm btn-primary simulate-btn" data-symbol="${item.symbol}">Buy</button>
                <button class="btn-sm btn-secondary reject-btn" data-symbol="${item.symbol}">Reject</button>
            </div>
        </div>
        <div class="alloc-stats">
            <div class="stat-box ${profit < 0 ? 'negative-alert' : ''}">
                <span class="stat-label">Target Profit ${profit < 0 ? '<span title="Fixed charges (DP, GST) are higher than gross profit. Increase quantity to overcome this.">⚠️</span>' : ''}</span>
                <span class="stat-val profit">₹${profit.toFixed(2)}</span>
            </div>
            <div class="stat-box">
                <span class="stat-label">Est. Charges</span>
                <span class="stat-val">₹${charges.toFixed(2)}</span>
            </div>
        </div>
        <div class="alloc-reason">${item.reason}</div>
    `;

    card.querySelector('.simulate-btn').onclick = (e) => {
        const exemptBox = card.querySelector(`[id="exempt-${item.symbol}"]`);
        const newQty = parseInt(card.querySelector(`[id="qty-${item.symbol}"]`).value);
        const newTgt = parseFloat(card.querySelector(`[id="tgt-${item.symbol}"]`).value);
        
        item.quantity = newQty;
        item.target_price = isNaN(newTgt) ? null : newTgt;
        startSimulation(item, e.target, exemptBox.checked);
    };
    
    card.querySelector('.reject-btn').onclick = (e) => {
        card.style.display = 'none';
        showToast(`Rejected ${item.symbol}`, 'info');
    };

    card.querySelectorAll('.mode-input, input[type="checkbox"]').forEach(input => {
        input.addEventListener('change', async () => {
            const newQty = parseInt(document.getElementById(`qty-${item.symbol}`).value);
            const newTgt = parseFloat(document.getElementById(`tgt-${item.symbol}`).value);
            const newMode = document.getElementById(`mode-${item.symbol}`).value;
            const newExempt = document.getElementById(`exempt-${item.symbol}`).checked;
            
            const newCalc = await getBrokerageCalculation({
                symbol: item.symbol,
                price: item.price,
                quantity: newQty,
                target_price: newTgt,
                mode: newMode,
                is_exempt: newExempt
            });

            if (newCalc) {
                const profitEl = card.querySelector('.stat-val.profit');
                const chargesEl = card.querySelectorAll('.stat-val')[1];
                const statBox = card.querySelector('.stat-box');
                
                profitEl.textContent = `₹${newCalc.net_profit.toFixed(2)}`;
                chargesEl.textContent = `₹${newCalc.total_charges.toFixed(2)}`;
                
                if (newCalc.net_profit < 0) {
                    statBox.classList.add('negative-alert');
                    card.querySelector('.stat-label').innerHTML = `Target Profit <span title="Fixed charges (DP, GST) are higher than gross profit. Increase quantity to overcome this.">⚠️</span>`;
                } else {
                    statBox.classList.remove('negative-alert');
                    card.querySelector('.stat-label').innerHTML = `Target Profit`;
                }
            }
        });
    });

    return card;
}

// --- Trade Execution ---

async function executeTrade(item, calc, btn) {
    if (!calc) {
        showToast("Calculation data missing", "error");
        return;
    }
    const payload = {
        stock_name: item.symbol,
        buy_price: calc.buy_price,
        sell_price: calc.sell_price,
        quantity: calc.quantity,
        mode: 'delivery',
        is_etf: item.symbol.includes('BEES'),
        is_exempt: false,
        net_profit: calc.net_profit,
        total_charges: calc.total_charges
    };

    try {
        const response = await fetch('/api/execute-trade', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        if (response.ok) {
            showToast(`LIVE BUY: ${item.symbol} (${item.quantity} units)`, "success");
            btn.textContent = "Executed";
            btn.disabled = true;
        }
    } catch (e) { showToast("Execution failed", "error"); }
}

// --- Simulation Logic ---

async function startSimulation(item, btn, isExempt = false) {
    try {
        // Step 1: Check for existing open profitable positions of same symbol
        const posResp = await fetch('/api/simulate/positions');
        const positions = await posResp.json();
        const existing = positions.find(p => p.symbol === item.symbol && p.status === 'OPEN');
        
        if (existing) {
            // Check current price to see if it's profitable
            const priceResp = await fetch(`${TRADEWISE_URL}/api/price/${item.symbol}`);
            const priceData = await priceResp.json();
            const currPrice = priceData.price || item.price;
            
            if (currPrice > existing.buy_price) {
                console.log(`Auto-selling profitable existing position for ${item.symbol}`);
                await closeSimulation(existing);
                showToast(`Auto-closed profitable ${item.symbol} before re-entry`, "success");
            }
        }

        // Step 2: Proceed with new simulation buy
        const response = await fetch('/api/simulate/buy', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                symbol: item.symbol,
                buy_price: item.price,
                quantity: item.quantity,
                target_price: item.target_price,
                is_exempt: isExempt
            })
        });
        if (response.ok) {
            showToast(`SIMULATED BUY: ${item.symbol} (${item.quantity} units)`, "success");
            btn.textContent = "Simulated";
            btn.disabled = true;
            loadSimulations();
        }
    } catch (e) { 
        console.error("Simulation error:", e);
        showToast("Simulation failed", "error"); 
    }
}

async function deleteSimulation(id) {
    showConfirm(
        "Delete Transaction", 
        "Are you sure you want to delete this transaction? This cannot be undone.",
        async () => {
            try {
                const response = await fetch(`/api/simulate/trade/${id}`, { method: 'DELETE' });
                if (response.ok) {
                    showToast("Trade deleted", "success");
                    loadSimulations();
                }
            } catch (e) { showToast("Delete failed", "error"); }
        }
    );
}

async function loadSimulations() {
    try {
        const response = await fetch('/api/simulate/positions');
        const positions = await response.json();
        renderSimulations(positions);
        await loadStats();
        // Asynchronously update prices without blocking table render
        refreshSimPrices();
    } catch (e) { console.error(e); }
}

async function loadStats() {
    try {
        const response = await fetch('/api/simulate/stats');
        const data = await response.json();
        
        statDate.textContent = data.date;
        statTrades.textContent = data.trades_count;
        
        const profit = data.profit_today;
        statProfit.textContent = `₹${profit.toFixed(2)}`;
        statProfit.className = 'value ' + (profit >= 0 ? 'profit-text' : 'loss-text');

        walletValue.textContent = `₹${data.wallet_balance.toLocaleString('en-IN', {minimumFractionDigits: 2})}`;
    } catch (e) { console.error("Stats error:", e); }
}

async function topUpWallet() {
    const amount = parseFloat(topupAmount.value);
    if (isNaN(amount) || amount <= 0) {
        showToast("Enter a valid amount", "error");
        return;
    }
    try {
        const response = await fetch('/api/wallet/topup', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ amount, note: 'Manual top-up' })
        });
        if (response.ok) {
            showToast(`₹${amount.toLocaleString('en-IN')} added to wallet`, "success");
            topupAmount.value = '';
            loadStats();
        }
    } catch (e) { showToast("Top-up failed", "error"); }
}

async function withdrawWallet() {
    const amount = parseFloat(topupAmount.value);
    if (isNaN(amount) || amount <= 0) {
        showToast("Enter a valid amount", "error");
        return;
    }
    try {
        const response = await fetch('/api/wallet/withdraw', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ amount, note: 'Manual withdrawal' })
        });
        if (response.ok) {
            showToast(`₹${amount.toLocaleString('en-IN')} withdrawn`, "success");
            topupAmount.value = '';
            loadStats();
        } else {
            const err = await response.json();
            showToast(err.error || "Withdrawal failed", "error");
        }
    } catch (e) { showToast("Withdrawal failed", "error"); }
}



async function resetWallet() {
    showConfirm(
        "Reset Wallet",
        "Are you sure you want to reset your wallet to zero?",
        async () => {
            try {
                const response = await fetch('/api/wallet/reset', { method: 'POST' });
                if (response.ok) {
                    showToast("Wallet reset to zero", "success");
                    loadStats();
                }
            } catch (e) { showToast("Reset failed", "error"); }
        }
    );
}

topupBtn.addEventListener('click', topUpWallet);
withdrawBtn.addEventListener('click', withdrawWallet);
resetWalletBtn.addEventListener('click', resetWallet);

manageBtn.onclick = () => manageModal.style.display = 'flex';
closeManage.onclick = () => manageModal.style.display = 'none';
confirmCancel.onclick = () => confirmModal.style.display = 'none';

clearSimBtn.onclick = async () => {
    showConfirm(
        "Clear History",
        "Delete all closed trade history? This will also reset your wallet if you cleared all transactions.",
        async () => {
            const res = await fetch('/api/simulate/clear', { method: 'DELETE' });
            if (res.ok) {
                showToast("History cleared", "success");
                loadSimulations();
            }
        }
    );
};

saveListBtn.onclick = async () => {
    const etfs = etfInput.value.split(',').map(s => s.trim()).filter(s => s);
    const stocks = stockInput.value.split(',').map(s => s.trim()).filter(s => s);
    
    const response = await fetch('/api/hunt-list', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ETFs: etfs, Stocks: stocks })
    });
    
    if (response.ok) {
        showToast("Hunt list updated", "success");
        manageModal.style.display = 'none';
        currentHuntList = { ETFs: etfs, Stocks: stocks };
    }
};

function renderSimulations(positions) {
    simBody.innerHTML = '';
    positions.forEach(pos => {
        const row = document.createElement('tr');
        const isClosed = pos.status === 'CLOSED';
        const grossPL = isClosed ? (pos.sell_price - pos.buy_price) * pos.quantity : 0;
        const netPL = pos.profit_loss || 0;
        const charges = pos.total_charges || 0;
        const plClass = netPL >= 0 ? 'profit-text' : 'loss-text';

        row.innerHTML = `
            <td>
                <strong>${pos.symbol}</strong>
                ${pos.auto_pilot ? '<span class="auto-pilot-badge">AUTO</span>' : ''}
            </td>
            <td>₹${pos.buy_price.toFixed(2)}</td>
            <td>${pos.quantity}</td>
            <td id="live-price-${pos.id}">${isClosed ? pos.sell_price.toFixed(2) : '---'}</td>
            <td id="live-pl-${pos.id}">
                <div class="${plClass}">Net: ₹${netPL.toFixed(2)}</div>
                ${charges > 0 ? `<div style="font-size: 0.75rem; opacity: 0.7;">Charges: ₹${charges.toFixed(2)}</div>` : ''}
            </td>
            <td><span class="status-badge ${pos.status}">${pos.status}</span></td>
            <td>
                ${pos.is_exempt ? '<span class="fallback-badge" style="background: rgba(138, 43, 226, 0.1); color: #8a2be2; border-color: rgba(138, 43, 226, 0.3);">Exempt</span>' : ''}
            </td>
            <td>
                ${!isClosed ? `<button class="btn-sm btn-primary sell-sim-btn" data-id="${pos.id}" data-symbol="${pos.symbol}" data-buy-price="${pos.buy_price}" data-quantity="${pos.quantity}">Simulate Sell</button>` : '---'}
                <button class="btn-sm btn-edit edit-sim-btn" data-id="${pos.id}" style="margin-left: 4px;">✏️</button>
                <button class="btn-sm btn-danger delete-sim-btn" data-id="${pos.id}" style="margin-left: 4px; padding: 4px 8px;">🗑️</button>
            </td>
        `;

        if (!isClosed) {
            row.querySelector('.sell-sim-btn').onclick = () => closeSimulation(pos);
        }
        row.querySelector('.edit-sim-btn').onclick = () => openEditTrade(pos);
        row.querySelector('.delete-sim-btn').onclick = () => deleteSimulation(pos.id);
        simBody.appendChild(row);
    });
}

async function closeSimulation(pos) {
    try {
        const resp = await fetch(`${TRADEWISE_URL}/api/price/${pos.symbol}`);
        const data = await resp.json();
        const sellPrice = data.price || pos.buy_price;

        const response = await fetch(`/api/simulate/sell/${pos.id}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ sell_price: sellPrice })
        });

        if (response.ok) {
            const result = await response.json();
            const pl = result.profit_loss || 0;
            const plText = pl >= 0 ? `Profit: ₹${pl.toFixed(2)}` : `Loss: ₹${Math.abs(pl).toFixed(2)}`;
            showToast(`SOLD ${pos.symbol} (${plText})`, "success");
            loadSimulations();
        }
    } catch (e) { showToast("Failed to close simulation", "error"); }
}

async function refreshSimPrices() {
    refreshPositionsBtn.disabled = true;
    refreshPositionsBtn.textContent = 'Updating...';

    try {
        // Get all open positions
        const posRes = await fetch('/api/simulate/positions');
        const positions = await posRes.json();
        const openPositions = positions.filter(p => p.status === 'OPEN');

        if (openPositions.length === 0) {
            showToast('No open positions to refresh', 'info');
            refreshPositionsBtn.disabled = false;
            refreshPositionsBtn.textContent = 'Refresh P&L';
            return;
        }

        // Fetch live price for each open position
        const livePrices = {};
        for (const pos of openPositions) {
            try {
                const resp = await fetch(`${TRADEWISE_URL}/api/price/${pos.symbol}`);
                const data = await resp.json();
                if (data.price) livePrices[pos.id] = data.price;
            } catch (e) { console.warn(`No price for ${pos.symbol}`); }
        }

        // Update the cells directly
        for (const [id, price] of Object.entries(livePrices)) {
            const pos = openPositions.find(p => p.id == id);
            if (!pos) continue;
            
            const isETF = pos.symbol.toUpperCase().includes('BEES') || 
                          pos.symbol.toUpperCase().includes('ETF') || 
                          pos.symbol.toUpperCase().includes('GOLD') || 
                          pos.symbol.toUpperCase().includes('SILVER');

            let calcMode = 'delivery';
            if (pos.entry_time) {
                const entryDateStr = pos.entry_time.split(' ')[0];
                const today = new Date();
                const todayStr = today.getFullYear() + '-' + 
                                 String(today.getMonth() + 1).padStart(2, '0') + '-' + 
                                 String(today.getDate()).padStart(2, '0');
                if (entryDateStr === todayStr) {
                    calcMode = 'intraday';
                }
            }

            try {
                const calcRes = await fetch(`${TRADEWISE_URL}/api/calculate`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        buy_price: pos.buy_price,
                        sell_price: parseFloat(price),
                        quantity: pos.quantity,
                        mode: calcMode,
                        is_etf: isETF,
                        is_exempt: pos.is_exempt
                    })
                });
                
                const priceEl = document.getElementById(`live-price-${id}`);
                const plEl    = document.getElementById(`live-pl-${id}`);
                
                if (priceEl) priceEl.textContent = `₹${parseFloat(price).toFixed(2)}`;
                
                if (plEl && calcRes.ok) {
                    const calcData = await calcRes.json();
                    const netPL = calcData.net_profit;
                    const charges = calcData.total_charges;
                    plEl.innerHTML = `
                        <div class="${netPL >= 0 ? 'profit-text' : 'loss-text'}">Net: ₹${netPL.toFixed(2)}</div>
                        <div style="font-size: 0.75rem; opacity: 0.7;">Charges: ₹${charges.toFixed(2)}</div>
                    `;
                }
            } catch (e) {
                console.warn("Calculation failed for", pos.symbol);
            }
        }

        // Trigger backend auto-exit check
        try {
            const exitRes = await fetch('/api/hunt', { 
                method: 'POST', 
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({ check_exits_only: true }) 
            });
            const exitData = await exitRes.json();
            if (exitData.closed_count > 0) {
                showToast(`Auto-Pilot SELL: Closed ${exitData.symbols.join(', ')}`, 'success');
                loadSimulations(); // Reload to show closed statuses
            }
        } catch (e) { console.error("Auto-exit check failed", e); }

        showToast(`Updated ${Object.keys(livePrices).length}/${openPositions.length} prices`, 'success');
    } catch (e) {
        showToast('Price refresh failed', 'error');
        console.error(e);
    }

    refreshPositionsBtn.disabled = false;
    refreshPositionsBtn.textContent = 'Refresh P&L';
}


// --- UI Helpers ---

function showToast(message, type = 'success') {
    const container = document.getElementById('toastContainer');
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.innerHTML = `<span>${type === 'success' ? '✓' : '✕'}</span> ${message}`;
    container.appendChild(toast);
    setTimeout(() => toast.remove(), 4000);
}

function renderAssetList(elementId, assets) {
    const container = document.getElementById(elementId);
    container.innerHTML = '';
    assets.forEach(asset => {
        const item = document.createElement('div');
        item.className = 'asset-item';
        const price = asset.price ? `₹${asset.price.toLocaleString('en-IN')}` : '---';
        const fallbackBadge = asset.is_fallback ? '<span class="fallback-badge">Last Known</span>' : '';
        item.innerHTML = `
            <div style="display: flex; flex-direction: column;">
                <span class="asset-symbol">${asset.symbol}</span>
                ${fallbackBadge}
            </div>
            <span class="asset-price">${price}</span>
        `;
        container.appendChild(item);
    });
}

function showConfirm(title, message, onConfirm) {
    confirmTitle.textContent = title;
    confirmMessage.textContent = message;
    confirmModal.style.display = 'flex';

    const handleConfirm = () => {
        onConfirm();
        closeModal();
    };

    const closeModal = () => {
        confirmModal.style.display = 'none';
    };

    confirmAction.onclick = handleConfirm;
    confirmCancel.onclick = closeModal;
}

// ── Single-modal enforcement ──────────────────────────────────────
const ALL_MODALS = ['manageModal','historyModal','editTradeModal','editWalletModal','walletQuickModal','confirmModal'];
function closeAllModals() {
    ALL_MODALS.forEach(id => {
        const el = document.getElementById(id);
        if (el) el.style.display = 'none';
    });
}

// Event Listeners
manageBtn.onclick = () => { closeAllModals(); manageModal.style.display = 'flex'; };
closeManage.onclick = () => manageModal.style.display = 'none';
refreshPositionsBtn.onclick = refreshSimPrices;
clearSimBtn.onclick = () => {
    showConfirm("Clear History", "Are you sure you want to clear all simulation history?", async () => {
        await fetch('/api/simulate/clear', { method: 'DELETE' });
        loadSimulations();
    });
};

saveListBtn.onclick = async () => {
    const newConfig = {
        ETFs: etfInput.value.split(',').map(s => s.trim().toUpperCase()).filter(s => s),
        Stocks: stockInput.value.split(',').map(s => s.trim().toUpperCase()).filter(s => s)
    };
    await fetch('/api/hunt-list', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(newConfig)
    });
    manageModal.style.display = 'none';
    loadHuntList();
};

// ── History Modal ──────────────────────────────────────────────────
const historyModal = document.getElementById('historyModal');
const historyBtn   = document.getElementById('historyBtn');
document.getElementById('closeHistory').onclick = () => historyModal.style.display = 'none';

historyBtn.onclick = () => {
    closeAllModals();
    historyModal.style.display = 'flex';
    loadHistory();
};

document.querySelectorAll('.history-tab').forEach(tab => {
    tab.onclick = () => {
        document.querySelectorAll('.history-tab').forEach(t => t.classList.remove('active'));
        document.querySelectorAll('.history-tab-content').forEach(c => c.classList.remove('active'));
        tab.classList.add('active');
        document.getElementById(tab.dataset.tab).classList.add('active');
    };
});

async function loadHistory() {
    try {
        const [posRes, walletRes] = await Promise.all([
            fetch('/api/simulate/positions'),
            fetch('/api/wallet/transactions')
        ]);
        const positions = await posRes.json();
        const walletTxns = await walletRes.json();
        renderBuyHistory(positions.filter(p => true)); // all entries have a buy
        renderSellHistory(positions.filter(p => p.status === 'CLOSED'));
        renderWalletHistory(walletTxns);
    } catch(e) { console.error('History load error', e); }
}

function renderBuyHistory(trades) {
    const tbody = document.getElementById('buyHistoryBody');
    if (!trades.length) { tbody.innerHTML = '<tr><td colspan="9" class="empty-row">No buy trades yet.</td></tr>'; return; }
    tbody.innerHTML = trades.map(t => `
        <tr>
            <td><strong>${t.symbol}</strong>${t.auto_pilot ? ' <span class="auto-pilot-badge">AUTO</span>' : ''}</td>
            <td class="mono">₹${t.buy_price.toFixed(2)}</td>
            <td>${t.quantity}</td>
            <td class="mono">₹${(t.buy_price * t.quantity).toFixed(2)}</td>
            <td class="mono">${t.target_price ? '₹'+t.target_price.toFixed(2) : '—'}</td>
            <td class="time-cell">${t.entry_time || '—'}</td>
            <td><span class="status-badge ${t.status}">${t.status}</span></td>
            <td class="note-cell">${t.note || '—'}</td>
            <td class="action-cell">
                <button class="btn-sm btn-edit" onclick="openEditTrade(${JSON.stringify(t).replace(/"/g,'&quot;')})">✏️</button>
                <button class="btn-sm btn-danger" onclick="deleteTradeHistory(${t.id})">🗑️</button>
            </td>
        </tr>
    `).join('');
}

function renderSellHistory(trades) {
    const tbody = document.getElementById('sellHistoryBody');
    if (!trades.length) { tbody.innerHTML = '<tr><td colspan="10" class="empty-row">No completed trades yet.</td></tr>'; return; }
    tbody.innerHTML = trades.map(t => {
        const pl = t.profit_loss || 0;
        const cls = pl >= 0 ? 'profit-text' : 'loss-text';
        return `
        <tr>
            <td class="time-cell"><strong>${t.exit_time || '—'}</strong></td>
            <td><strong>${t.symbol}</strong></td>
            <td class="mono">₹${t.buy_price.toFixed(2)}</td>
            <td class="mono">₹${(t.sell_price||0).toFixed(2)}</td>
            <td>${t.quantity}</td>
            <td class="mono ${cls}">₹${pl.toFixed(2)}</td>
            <td class="mono" style="opacity:.7">₹${(t.total_charges||0).toFixed(2)}</td>
            <td class="time-cell">${t.entry_time || '—'}</td>
            <td class="note-cell">${t.note || '—'}</td>
            <td class="action-cell">
                <button class="btn-sm btn-edit" onclick="openEditTrade(${JSON.stringify(t).replace(/"/g,'&quot;')})">✏️</button>
                <button class="btn-sm btn-danger" onclick="deleteTradeHistory(${t.id})">🗑️</button>
            </td>
        </tr>
        `;
    }).join('');
}

function renderWalletHistory(txns) {
    const tbody = document.getElementById('walletHistoryBody');
    if (!txns.length) { tbody.innerHTML = '<tr><td colspan="5" class="empty-row">No wallet transactions yet.</td></tr>'; return; }
    tbody.innerHTML = txns.map(t => {
        const isAdd = t.type === 'ADD';
        return `
        <tr>
            <td><span class="txn-badge ${isAdd ? 'txn-add' : 'txn-withdraw'}">${isAdd ? '+ ADD' : '− WITHDRAW'}</span></td>
            <td class="mono ${isAdd ? 'profit-text' : 'loss-text'}">${isAdd ? '+' : '-'}₹${t.amount.toFixed(2)}</td>
            <td class="note-cell">${t.note || '—'}</td>
            <td class="time-cell">${t.timestamp || '—'}</td>
            <td class="action-cell">
                <button class="btn-sm btn-edit" onclick="openEditWalletTxn(${JSON.stringify(t).replace(/"/g,'&quot;')})">✏️</button>
                <button class="btn-sm btn-danger" onclick="deleteWalletTxn(${t.id})">🗑️</button>
            </td>
        </tr>
        `;
    }).join('');
}

async function deleteTradeHistory(id) {
    showConfirm('Delete Trade', 'Delete this trade record permanently?', async () => {
        await fetch(`/api/simulate/trade/${id}`, { method: 'DELETE' });
        showToast('Trade deleted', 'success');
        loadHistory();
        loadSimulations();
    });
}

async function deleteWalletTxn(id) {
    showConfirm('Delete Transaction', 'Delete this wallet transaction?', async () => {
        await fetch(`/api/wallet/transactions/${id}`, { method: 'DELETE' });
        showToast('Transaction deleted', 'success');
        loadHistory();
    });
}

// ── Edit Trade Modal ───────────────────────────────────────────────
function openEditTrade(pos) {
    if (typeof pos === 'string') pos = JSON.parse(pos);
    closeAllModals();
    document.getElementById('editTradeId').value = pos.id;
    document.getElementById('editTradeStatus').value = pos.status;
    document.getElementById('editSymbol').value = pos.symbol;
    document.getElementById('editBuyPrice').value = pos.buy_price;
    document.getElementById('editQuantity').value = pos.quantity;
    document.getElementById('editTargetPrice').value = pos.target_price || '';
    document.getElementById('editNote').value = pos.note || '';
    const sellGroup = document.getElementById('editSellPriceGroup');
    if (pos.status === 'CLOSED') {
        sellGroup.style.display = 'block';
        document.getElementById('editSellPrice').value = pos.sell_price || '';
    } else {
        sellGroup.style.display = 'none';
    }
    document.getElementById('editTradeModal').style.display = 'flex';
}

document.getElementById('closeEditTrade').onclick = () => document.getElementById('editTradeModal').style.display = 'none';
document.getElementById('saveTradeEditBtn').onclick = async () => {
    const id = document.getElementById('editTradeId').value;
    const status = document.getElementById('editTradeStatus').value;
    const payload = {
        symbol: document.getElementById('editSymbol').value,
        buy_price: parseFloat(document.getElementById('editBuyPrice').value),
        quantity: parseInt(document.getElementById('editQuantity').value),
        target_price: document.getElementById('editTargetPrice').value || null,
        note: document.getElementById('editNote').value
    };
    if (status === 'CLOSED') payload.sell_price = parseFloat(document.getElementById('editSellPrice').value);
    const res = await fetch(`/api/simulate/trade/${id}`, {
        method: 'PATCH',
        headers: {'Content-Type':'application/json'},
        body: JSON.stringify(payload)
    });
    if (res.ok) {
        showToast('Trade updated', 'success');
        document.getElementById('editTradeModal').style.display = 'none';
        loadHistory();
        loadSimulations();
    } else { showToast('Update failed', 'error'); }
};

// ── Edit Wallet Transaction Modal ──────────────────────────────────
function openEditWalletTxn(txn) {
    if (typeof txn === 'string') txn = JSON.parse(txn);
    closeAllModals();
    document.getElementById('editWalletId').value = txn.id;
    document.getElementById('editWalletAmount').value = txn.amount;
    document.getElementById('editWalletNote').value = txn.note || '';
    document.getElementById('editWalletModal').style.display = 'flex';
}

document.getElementById('closeEditWallet').onclick = () => document.getElementById('editWalletModal').style.display = 'none';
document.getElementById('saveWalletEditBtn').onclick = async () => {
    const id = document.getElementById('editWalletId').value;
    const res = await fetch(`/api/wallet/transactions/${id}`, {
        method: 'PATCH',
        headers: {'Content-Type':'application/json'},
        body: JSON.stringify({
            amount: parseFloat(document.getElementById('editWalletAmount').value),
            note: document.getElementById('editWalletNote').value
        })
    });
    if (res.ok) {
        showToast('Transaction updated', 'success');
        document.getElementById('editWalletModal').style.display = 'none';
        loadHistory();
    } else { showToast('Update failed', 'error'); }
};

// ── Wallet Quick Add/Withdraw ──────────────────────────────────────
function openWalletQuick(type) {
    closeAllModals();
    document.getElementById('walletQuickType').value = type;
    document.getElementById('walletQuickTitle').textContent = type === 'ADD' ? '+ Add Funds' : '− Withdraw Funds';
    document.getElementById('walletQuickAmount').value = '';
    document.getElementById('walletQuickNote').value = '';
    document.getElementById('walletQuickModal').style.display = 'flex';
}

document.getElementById('closeWalletQuick').onclick = () => document.getElementById('walletQuickModal').style.display = 'none';
document.getElementById('confirmWalletQuickBtn').onclick = async () => {
    const type = document.getElementById('walletQuickType').value;
    const amount = parseFloat(document.getElementById('walletQuickAmount').value);
    const note = document.getElementById('walletQuickNote').value;
    if (!amount || amount <= 0) { showToast('Enter a valid amount', 'error'); return; }
    const endpoint = type === 'ADD' ? '/api/wallet/topup' : '/api/wallet/withdraw';
    const res = await fetch(endpoint, {
        method: 'POST',
        headers: {'Content-Type':'application/json'},
        body: JSON.stringify({ amount, note })
    });
    if (res.ok) {
        showToast(`${type === 'ADD' ? 'Added' : 'Withdrawn'} ₹${amount}`, 'success');
        document.getElementById('walletQuickModal').style.display = 'none';
        loadStats();
        if (historyModal.style.display === 'flex') loadHistory();
    } else {
        const err = await res.json();
        showToast(err.error || 'Operation failed', 'error');
    }
};

// History wallet panel buttons
document.getElementById('addFundsHistoryBtn').onclick = () => openWalletQuick('ADD');
document.getElementById('withdrawFundsHistoryBtn').onclick = () => openWalletQuick('WITHDRAW');

// Global modal close on click outside
window.onclick = (event) => {
    if (event.target == manageModal) manageModal.style.display = 'none';
    if (event.target == confirmModal) confirmModal.style.display = 'none';
    if (event.target == historyModal) historyModal.style.display = 'none';
    if (event.target == document.getElementById('editTradeModal')) document.getElementById('editTradeModal').style.display = 'none';
    if (event.target == document.getElementById('editWalletModal')) document.getElementById('editWalletModal').style.display = 'none';
    if (event.target == document.getElementById('walletQuickModal')) document.getElementById('walletQuickModal').style.display = 'none';
};

// Start
checkConnection();
loadHuntList();
loadSimulations();
loadStats();
scheduleNextRefresh();
setInterval(updateCountdown, 1000);
setInterval(checkConnection, 30000);
