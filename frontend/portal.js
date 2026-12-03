// Shared by all login and register pages
const $ = id => document.getElementById(id);
const NAMES = { DRIVER: "Driver", PROPRIETOR: "Space Owner", ADMIN: "Admin" };

async function send(path, body) {
    let res;
    try {
        res = await fetch(API_BASE + "/api/auth/" + path, {
            method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    } catch (e) {
        throw new Error("Cannot reach the server. Is the backend running?");
    }
    const text = await res.text();
    if (!res.ok) throw new Error(text || "Error " + res.status);
    return JSON.parse(text);
}

function setupLogin(role) {
    $("form").onsubmit = async e => {
        e.preventDefault();
        $("msg").textContent = "";
        const id = $("id").value.trim(), password = $("password").value;
        if (!id || !password) { $("msg").textContent = "Enter your login details"; return; }
        try {
            const user = await send("login", id.includes("@") ? { email: id, password } : { phone: id, password });
            if (user.role !== role) {
                throw new Error("This is a " + NAMES[user.role] + " account. Use the " + NAMES[user.role] + " login.");
            }
            if (!user.token) throw new Error("No login token. Restart the backend.");
            sessionStorage.setItem("userId", user.phone);
            sessionStorage.setItem("token", user.token);
            sessionStorage.setItem("role", user.role);
            sessionStorage.setItem("userName", user.name || "");
            location.href = role === "ADMIN" ? "admin.html" : "dashboard.html";
        } catch (err) { $("msg").textContent = err.message; }
    };
}

function setupRegister(role, loginPage) {
    $("form").onsubmit = async e => {
        e.preventDefault();
        $("msg").textContent = "";
        const body = { name: $("name").value.trim(), email: $("email").value.trim(),
                       phone: $("phone").value.trim(), password: $("password").value, role };
        if (!body.name || !body.email || !body.phone || !body.password) { $("msg").textContent = "All fields are required"; return; }
        if (body.password !== $("confirm").value) { $("msg").textContent = "Passwords do not match"; return; }
        if (!$("terms").checked) { $("msg").textContent = "Please accept Terms & Conditions"; return; }
        try {
            await send("register", body);
            alert("Registration successful. Please login.");
            location.href = loginPage;
        } catch (err) { $("msg").textContent = err.message; }
    };
}
