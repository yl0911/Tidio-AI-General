/**
 * Admin Panel - Shared JavaScript Utilities
 */

/**
 * Fetch JSON with error handling.
 * @param {string} url - API endpoint URL
 * @param {object} options - Fetch options (method, headers, body)
 * @returns {Promise<object>} Parsed JSON response
 */
function fetchJSON(url, options) {
    options = options || {};
    options.headers = options.headers || {};

    return fetch(url, options)
        .then(function(response) {
            if (!response.ok) {
                return response.json().then(function(data) {
                    throw new Error(data.error || 'Request failed with status ' + response.status);
                }).catch(function() {
                    throw new Error('Request failed with status ' + response.status);
                });
            }
            return response.json();
        });
}

/**
 * Show a Bootstrap toast notification.
 * @param {string} message - Toast message
 * @param {string} type - Bootstrap color type (success, danger, warning, info)
 */
function showToast(message, type) {
    type = type || 'info';
    var container = document.getElementById('toastContainer');
    if (!container) return;

    var iconMap = {
        success: 'bi-check-circle-fill',
        danger: 'bi-exclamation-triangle-fill',
        warning: 'bi-exclamation-circle-fill',
        info: 'bi-info-circle-fill'
    };

    var icon = iconMap[type] || iconMap.info;

    var toastEl = document.createElement('div');
    toastEl.className = 'toast align-items-center text-bg-' + type + ' border-0';
    toastEl.setAttribute('role', 'alert');
    toastEl.setAttribute('aria-live', 'assertive');
    toastEl.setAttribute('aria-atomic', 'true');
    toastEl.innerHTML =
        '<div class="d-flex">' +
        '  <div class="toast-body">' +
        '    <i class="bi ' + icon + ' me-2"></i>' + message +
        '  </div>' +
        '  <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button>' +
        '</div>';

    container.appendChild(toastEl);

    var toast = new bootstrap.Toast(toastEl, { delay: 4000 });
    toast.show();

    toastEl.addEventListener('hidden.bs.toast', function() {
        toastEl.remove();
    });
}

/**
 * Format a timestamp (ISO string or Unix timestamp) to a readable date string.
 * @param {string|number|Date} ts - Timestamp value
 * @returns {string} Formatted date string
 */
function formatTimestamp(ts) {
    if (!ts) return '-';

    var date;
    if (typeof ts === 'number') {
        // Unix timestamp (seconds or milliseconds)
        date = new Date(ts < 1e12 ? ts * 1000 : ts);
    } else if (typeof ts === 'string') {
        date = new Date(ts);
    } else if (ts instanceof Date) {
        date = ts;
    } else {
        return String(ts);
    }

    if (isNaN(date.getTime())) return String(ts);

    var now = new Date();
    var diff = now - date;

    // Less than 1 minute
    if (diff < 60000 && diff >= 0) return 'Just now';

    // Less than 1 hour
    if (diff < 3600000 && diff >= 0) return Math.floor(diff / 60000) + 'm ago';

    // Less than 24 hours
    if (diff < 86400000 && diff >= 0) return Math.floor(diff / 3600000) + 'h ago';

    // Less than 7 days
    if (diff < 604800000 && diff >= 0) return Math.floor(diff / 86400000) + 'd ago';

    // Format as date
    var options = {
        year: 'numeric',
        month: 'short',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit'
    };

    return date.toLocaleDateString(undefined, options);
}

/**
 * Render pagination controls.
 * @param {string} containerId - ID of the pagination UL element
 * @param {number} currentPage - Current page number
 * @param {number} totalPages - Total number of pages
 * @param {function} onPageChange - Callback function(pageNumber)
 */
function renderPagination(containerId, currentPage, totalPages, onPageChange) {
    var ul = document.getElementById(containerId);
    if (!ul || totalPages <= 1) {
        if (ul) ul.innerHTML = '';
        return;
    }

    var html = '';
    html += '<li class="page-item ' + (currentPage <= 1 ? 'disabled' : '') + '">';
    html += '<a class="page-link" href="#" data-page="' + (currentPage - 1) + '">Prev</a></li>';

    var start = Math.max(1, currentPage - 2);
    var end = Math.min(totalPages, currentPage + 2);

    if (start > 1) {
        html += '<li class="page-item"><a class="page-link" href="#" data-page="1">1</a></li>';
        if (start > 2) html += '<li class="page-item disabled"><span class="page-link">...</span></li>';
    }

    for (var i = start; i <= end; i++) {
        html += '<li class="page-item ' + (i === currentPage ? 'active' : '') + '">';
        html += '<a class="page-link" href="#" data-page="' + i + '">' + i + '</a></li>';
    }

    if (end < totalPages) {
        if (end < totalPages - 1) html += '<li class="page-item disabled"><span class="page-link">...</span></li>';
        html += '<li class="page-item"><a class="page-link" href="#" data-page="' + totalPages + '">' + totalPages + '</a></li>';
    }

    html += '<li class="page-item ' + (currentPage >= totalPages ? 'disabled' : '') + '">';
    html += '<a class="page-link" href="#" data-page="' + (currentPage + 1) + '">Next</a></li>';

    ul.innerHTML = html;

    ul.querySelectorAll('a.page-link').forEach(function(link) {
        link.addEventListener('click', function(e) {
            e.preventDefault();
            var page = parseInt(this.getAttribute('data-page'));
            if (page >= 1 && page <= totalPages && page !== currentPage) {
                onPageChange(page);
            }
        });
    });
}

/**
 * Truncate a string to a max length with ellipsis.
 * @param {string} str - Input string
 * @param {number} maxLen - Maximum length
 * @returns {string} Truncated string
 */
function truncate(str, maxLen) {
    if (!str) return '';
    maxLen = maxLen || 50;
    return str.length > maxLen ? str.substring(0, maxLen) + '...' : str;
}

/**
 * Debounce a function call.
 * @param {function} fn - Function to debounce
 * @param {number} delay - Delay in milliseconds
 * @returns {function} Debounced function
 */
function debounce(fn, delay) {
    var timer;
    return function() {
        var context = this;
        var args = arguments;
        clearTimeout(timer);
        timer = setTimeout(function() {
            fn.apply(context, args);
        }, delay);
    };
}
