/* Shared login + role helper. Loaded on every page that needs a logged-in user. */
(function () {
    var PAGE_ROLES = {
        "dashboard.html": ["DRIVER", "PROPRIETOR", "ADMIN"],
        "driver.html": ["DRIVER"],
        "search.html": ["DRIVER"],
        "my-requests-driver.html": ["DRIVER"],
        "proprietor.html": ["PROPRIETOR"],
        "add-parking.html": ["PROPRIETOR"],
        "my-parkings.html": ["PROPRIETOR"],
        "my-parking-requests.html": ["PROPRIETOR"],
        "pending-requests.html": ["PROPRIETOR"],
        "accepted-parkings.html": ["PROPRIETOR"],
        "parking-history.html": ["PROPRIETOR"],
        "admin.html": ["ADMIN"]
    };

    var token = sessionStorage.getItem("token");
    var role = sessionStorage.getItem("role");

    function homeFor(r) { return r === "ADMIN" ? "admin.html" : "dashboard.html"; }

    /* 1. Page guard: wrong or no login -> send away before the page shows */
    var page = location.pathname.split("/").pop();
    var allowed = PAGE_ROLES[page];
    if (allowed) {
        if (!token || !role) {
            location.replace("login.html");
        } else if (allowed.indexOf(role) === -1) {
            location.replace(homeFor(role));
        }
    }

    /* 2. Every call to our API automatically carries the login token */
    var realFetch = window.fetch;
    window.fetch = function (url, opts) {
        opts = opts || {};
        var isApi = typeof url === "string" && typeof API_BASE !== "undefined" && url.indexOf(API_BASE) === 0;
        var tk = sessionStorage.getItem("token");
        if (isApi && tk) {
            opts.headers = Object.assign({}, opts.headers, { "Authorization": "Bearer " + tk });
        }
        return realFetch(url, opts).then(function (res) {
            if (isApi && tk && res.status === 401) {
                sessionStorage.clear();
                alert("Your session has ended. Please login again.");
                location.href = "login.html";
            }
            return res;
        });
    };

    /* 3. Hide anything marked data-role="X" that this user's role may not see */
    document.addEventListener("DOMContentLoaded", function () {
        var items = document.querySelectorAll("[data-role]");
        for (var i = 0; i < items.length; i++) {
            var roles = items[i].getAttribute("data-role").split(",");
            if (roles.indexOf(role) === -1) { items[i].style.display = "none"; }
        }
    });

    window.Auth = {
        role: role,
        logout: function () { sessionStorage.clear(); location.href = "login.html"; }
    };
})();

/* All tabs share one login. Say so clearly when another tab changes it. */
(function () {
    var mine = sessionStorage.getItem("token");
    var timer;
    window.addEventListener("storage", function () {
        clearTimeout(timer);
        timer = setTimeout(function () {
            if (sessionStorage.getItem("token") !== mine) {
                alert("The login changed in another tab. This page will reload.\nTo use two accounts together, open one in a private window.");
                location.reload();
            }
        }, 500);
    });
})();
