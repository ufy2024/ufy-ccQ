function dashboard() {
    return {
        connected: false,
        lastUpdate: '',
        portfolio: {},
        positions: [],
        strategies: [],
        equityChart: null,
        ws: null,
        activeTab: 'dashboard',
        currentUser: '',

        // Accounts
        accounts: [],
        showAccountModal: false,
        editingAccount: null,
        accountForm: { account_name: '', api_key: '', secret_key: '', passphrase: '' },
        accountError: '',
        accountInfo: {},
        infoLoading: {},
        autoRefresh: true,
        refreshInterval: 5,
        refreshTimer: null,

        async init() {
            // Check auth
            const token = getToken();
            if (!token) {
                window.location.href = '/login.html';
                return;
            }

            // Verify token
            try {
                const res = await authFetch('/api/auth/me');
                if (!res || !res.ok) return;
                const me = await res.json();
                this.currentUser = me.username;
            } catch {
                window.location.href = '/login.html';
                return;
            }

            await this.fetchData();
            this.connectWS();
            setInterval(() => this.fetchData(), 10000);
        },

        async fetchData() {
            try {
                const [pRes, posRes, stratRes] = await Promise.all([
                    authFetch('/api/portfolio'),
                    authFetch('/api/positions'),
                    authFetch('/api/strategies'),
                ]);
                if (!pRes || !posRes || !stratRes) return;
                this.portfolio = await pRes.json();
                this.positions = await posRes.json();
                this.strategies = await stratRes.json();
                this.lastUpdate = new Date().toLocaleTimeString();
                this.updateEquityChart();
            } catch (e) {
                console.error('Fetch error:', e);
            }
        },

        connectWS() {
            const token = getToken();
            if (!token) return;
            const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
            this.ws = new WebSocket(`${proto}//${location.host}/ws?token=${encodeURIComponent(token)}`);

            this.ws.onopen = () => {
                this.connected = true;
            };

            this.ws.onmessage = (event) => {
                const msg = JSON.parse(event.data);
                if (msg.type === 'portfolio') {
                    Object.assign(this.portfolio, msg.data);
                    this.lastUpdate = new Date().toLocaleTimeString();
                }
            };

            this.ws.onclose = () => {
                this.connected = false;
                setTimeout(() => this.connectWS(), 5000);
            };

            this.ws.onerror = () => {
                this.connected = false;
            };
        },

        doLogout() {
            if (this.ws) {
                this.ws.close();
                this.ws = null;
            }
            logout();
        },

        // --- Accounts ---

        async loadAccounts() {
            try {
                const res = await authFetch('/api/accounts');
                if (!res) return;
                this.accounts = await res.json();
                if (this.autoRefresh && this.accounts.length > 0) {
                    this.fetchAllAccountInfo();
                    this.startAutoRefresh();
                }
            } catch (e) {
                console.error('Load accounts error:', e);
            }
        },

        startEditAccount(acc) {
            this.editingAccount = acc.id;
            this.accountForm = {
                account_name: acc.account_name,
                api_key: acc.api_key,
                secret_key: acc.secret_key,
                passphrase: acc.passphrase,
            };
            this.accountError = '';
            this.showAccountModal = true;
        },

        async saveAccount() {
            this.accountError = '';
            try {
                const url = this.editingAccount ? `/api/accounts/${this.editingAccount}` : '/api/accounts';
                const method = this.editingAccount ? 'PUT' : 'POST';
                const res = await authFetch(url, {
                    method,
                    body: JSON.stringify(this.accountForm),
                });
                if (!res) return;
                if (!res.ok) {
                    const err = await res.json();
                    this.accountError = err.detail || 'Failed to save account';
                    return;
                }
                this.showAccountModal = false;
                await this.loadAccounts();
            } catch (e) {
                this.accountError = 'Network error: ' + e.message;
            }
        },

        async deleteAccount(id) {
            if (!confirm('Are you sure you want to delete this account?')) return;
            try {
                const res = await authFetch(`/api/accounts/${id}`, { method: 'DELETE' });
                if (!res) return;
                delete this.accountInfo[id];
                await this.loadAccounts();
            } catch (e) {
                console.error('Delete error:', e);
            }
        },

        async activateAccount(id) {
            try {
                const res = await authFetch(`/api/accounts/${id}/activate`, { method: 'POST' });
                if (!res) return;
                await this.loadAccounts();
            } catch (e) {
                console.error('Activate error:', e);
            }
        },

        async fetchAccountInfo(id) {
            this.infoLoading[id] = true;
            try {
                const res = await authFetch(`/api/accounts/${id}/info`);
                if (!res) return;
                const data = await res.json();
                this.accountInfo[id] = data;
            } catch (e) {
                this.accountInfo[id] = { error: e.message, balances: {}, positions: [] };
            } finally {
                this.infoLoading[id] = false;
            }
        },

        async fetchAllAccountInfo() {
            for (const acc of this.accounts) {
                await this.fetchAccountInfo(acc.id);
            }
        },

        startAutoRefresh() {
            this.stopAutoRefresh();
            if (!this.autoRefresh || this.accounts.length === 0) return;
            this.refreshTimer = setInterval(() => {
                if (this.activeTab === 'accounts' && this.autoRefresh) {
                    this.fetchAllAccountInfo();
                }
            }, this.refreshInterval * 1000);
        },

        stopAutoRefresh() {
            if (this.refreshTimer) {
                clearInterval(this.refreshTimer);
                this.refreshTimer = null;
            }
        },

        setRefreshInterval(val) {
            this.refreshInterval = Math.max(1, parseInt(val) || 5);
            if (this.autoRefresh) this.startAutoRefresh();
        },

        toggleAutoRefresh() {
            this.autoRefresh = !this.autoRefresh;
            if (this.autoRefresh) {
                this.fetchAllAccountInfo();
                this.startAutoRefresh();
            } else {
                this.stopAutoRefresh();
            }
        },

        // --- Chart ---

        async updateEquityChart() {
            try {
                const res = await authFetch('/api/equity-curve');
                if (!res) return;
                const data = await res.json();
                if (!data || data.length === 0) return;

                const labels = data.map(d => new Date(d.ts).toLocaleTimeString());
                const values = data.map(d => parseFloat(d.equity));

                const ctx = document.getElementById('equityChart');
                if (!ctx) return;

                if (this.equityChart) {
                    this.equityChart.data.labels = labels;
                    this.equityChart.data.datasets[0].data = values;
                    this.equityChart.update('none');
                } else {
                    this.equityChart = new Chart(ctx, {
                        type: 'line',
                        data: {
                            labels: labels,
                            datasets: [{
                                label: 'Equity',
                                data: values,
                                borderColor: '#34d399',
                                backgroundColor: 'rgba(52, 211, 153, 0.1)',
                                borderWidth: 2,
                                fill: true,
                                tension: 0.1,
                                pointRadius: 0,
                            }],
                        },
                        options: {
                            responsive: true,
                            maintainAspectRatio: false,
                            animation: false,
                            plugins: {
                                legend: { display: false },
                            },
                            scales: {
                                x: {
                                    display: true,
                                    grid: { color: 'rgba(255,255,255,0.05)' },
                                    ticks: { color: '#9ca3af', maxTicksLimit: 8 },
                                },
                                y: {
                                    display: true,
                                    grid: { color: 'rgba(255,255,255,0.05)' },
                                    ticks: { color: '#9ca3af' },
                                },
                            },
                        },
                    });
                }
            } catch (e) {
                console.error('Chart error:', e);
            }
        },
    };
}
