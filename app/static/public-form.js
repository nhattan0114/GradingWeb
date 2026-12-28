// Form công khai có CAPTCHA (Cloudflare Turnstile): yêu cầu tài khoản, quên mật khẩu
(() => {
    const form = document.getElementById("public-form");
    const btn = form.querySelector("button[type=submit]");
    const errBox = document.getElementById("error");
    let widget = null, captcha = "";

    const ready = (token) => { captcha = token; btn.disabled = !token; };
    const unavailable = () => { errBox.textContent = "Chưa mở được phần xác minh. Vui lòng tải lại trang hoặc thử lại sau."; };
    ready("");

    window.onTurnstileLoad = async () => {
        try {
            const { turnstile_site_key: sitekey } = await (await fetch("/api/auth/public-config")).json();
            if (!sitekey) return unavailable();
            widget = window.turnstile.render("#captcha", {
                sitekey, language: "vi", theme: "light", size: "flexible",
                callback: (token) => { errBox.textContent = ""; ready(token); },
                "expired-callback": () => ready(""),
                "error-callback": () => { ready(""); unavailable(); },
            });
        } catch (err) {
            unavailable();
        }
    };
    const script = document.createElement("script");
    script.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?onload=onTurnstileLoad&render=explicit";
    script.onerror = unavailable;
    document.head.append(script);

    form.addEventListener("submit", async (e) => {
        e.preventDefault();
        errBox.textContent = "";
        const body = { ...Object.fromEntries(new FormData(form)), captcha };
        delete body["cf-turnstile-response"];
        btn.disabled = true;
        try {
            const res = await fetch(form.dataset.action, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(body),
            });
            if (res.ok) {
                form.hidden = true;
                document.getElementById("done").hidden = false;
                return;
            }
            const data = await res.json().catch(() => ({}));
            errBox.textContent = typeof data.detail === "string" ? data.detail : "Thông tin chưa hợp lệ. Vui lòng kiểm tra lại.";
        } catch (err) {
            errBox.textContent = "Không kết nối được máy chủ. Kiểm tra lại mạng.";
        }
        ready("");
        window.turnstile.reset(widget); // mã CAPTCHA chỉ dùng được một lần
    });
})();
