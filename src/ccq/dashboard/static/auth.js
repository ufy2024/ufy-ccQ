/**
 * Shared authentication utilities for CCQ Dashboard.
 */

const AUTH_TOKEN_KEY = 'ccq_token';
const AUTH_USER_KEY = 'ccq_user';

function getToken() {
    return localStorage.getItem(AUTH_TOKEN_KEY);
}

function setToken(token) {
    localStorage.setItem(AUTH_TOKEN_KEY, token);
}

function removeToken() {
    localStorage.removeItem(AUTH_TOKEN_KEY);
    localStorage.removeItem(AUTH_USER_KEY);
}

function getUser() {
    const raw = localStorage.getItem(AUTH_USER_KEY);
    return raw ? JSON.parse(raw) : null;
}

function setUser(user) {
    localStorage.setItem(AUTH_USER_KEY, JSON.stringify(user));
}

async function authFetch(url, options = {}) {
    const token = getToken();
    if (!token) {
        window.location.href = '/login.html';
        return null;
    }

    const headers = {
        ...options.headers,
        'Authorization': `Bearer ${token}`,
    };
    if (options.body && typeof options.body === 'string') {
        headers['Content-Type'] = headers['Content-Type'] || 'application/json';
    }

    const res = await fetch(url, { ...options, headers });

    if (res.status === 401) {
        removeToken();
        window.location.href = '/login.html';
        return null;
    }

    return res;
}

function logout() {
    removeToken();
    window.location.href = '/login.html';
}
