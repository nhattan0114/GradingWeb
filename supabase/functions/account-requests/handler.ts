/**
 * Yêu cầu cấp tài khoản và duyệt qua Telegram.
 *
 *   POST /request   form công khai (có CAPTCHA) -> lưu yêu cầu, nhắn quản trị viên kèm nút Duyệt / Từ chối
 *   POST /forgot    form công khai (có CAPTCHA) -> gửi email đặt lại mật khẩu
 *   POST /telegram  Telegram gọi khi có người bấm nút hoặc nhắn cho bot
 *   GET  /setup     đăng ký địa chỉ /telegram với Telegram (gọi lại nhiều lần không sao)
 *
 * Khoá secret chỉ nằm ở đây, không đưa lên Vercel. Tệp này không import gì để kiểm thử được bằng Node.
 */

export type Config = {
  supabaseUrl: string;
  secretKey: string;
  botToken: string;
  adminId: string;
  turnstileSecret: string;
};

type AccountRequest = {
  id: string;
  full_name: string;
  school: string;
  email: string;
  phone: string;
  message: string;
};

const MAX_REQUESTS_PER_HOUR = 20;
const STALE_MS = 2 * 60 * 1000; // hàm bị ngắt giữa chừng khi đang duyệt: sau 2 phút cho bấm lại
const EMAIL = /^[^\s@<>()",;:\\]+@[^\s@<>()",;:\\]+\.[^\s@<>()",;:\\]+$/;
const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const fail = (status: number, code: string) => json(status, { code });

/** Bỏ ký tự điều khiển, gộp khoảng trắng. null nếu quá dài. */
function clean(value: unknown, max: number): string | null {
  const text = (typeof value === "string" ? value : "").replace(/[\p{Cc}\p{Cf}\s]+/gu, " ").trim();
  return text.length <= max ? text : null;
}

export function createHandler(config: Config, fetcher: typeof fetch = fetch) {
  async function supabase(method: string, path: string, body?: unknown, prefer = "return=representation") {
    const res = await fetcher(config.supabaseUrl + path, {
      method,
      headers: { apikey: config.secretKey, "Content-Type": "application/json", Prefer: prefer },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const data = await res.json().catch(() => null);
    const code = res.ok ? "" : String(data?.error_code ?? data?.code ?? res.status);
    if (code) console.error(`${method} ${path.split("?")[0]} -> ${res.status} ${code}`);
    return { ok: res.ok, code, data };
  }

  async function telegram(method: string, body: unknown): Promise<boolean> {
    try {
      const res = await fetcher(`https://api.telegram.org/bot${config.botToken}/${method}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!res.ok) console.error(`telegram ${method} -> ${res.status}`);
      return res.ok;
    } catch {
      console.error(`telegram ${method} -> lỗi mạng`); // không ghi lỗi gốc: địa chỉ có chứa token
      return false;
    }
  }

  const say = (text: string) => telegram("sendMessage", { chat_id: config.adminId, text });

  /** Mã để chắc chắn lời gọi /telegram đến từ Telegram; suy ra từ token nên không cần cấu hình thêm. */
  async function webhookSecret(): Promise<string> {
    const data = new TextEncoder().encode("account-requests:" + config.botToken);
    const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", data));
    return Array.from(hash, (b) => b.toString(16).padStart(2, "0")).join("");
  }

  async function captchaOk(token: unknown): Promise<boolean> {
    if (typeof token !== "string" || !token || token.length > 2048) return false;
    const res = await fetcher("https://challenges.cloudflare.com/turnstile/v0/siteverify", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ secret: config.turnstileSecret, response: token }),
    });
    return (await res.json().catch(() => null))?.success === true;
  }

  function describe(r: AccountRequest): string {
    return [
      `Họ tên: ${r.full_name}`,
      `Trường: ${r.school}`,
      `Email: ${r.email}`,
      r.phone && `Điện thoại/Zalo: ${r.phone}`,
      r.message && `Lời nhắn: ${r.message}`,
    ].filter(Boolean).join("\n");
  }

  async function handleRequest(body: Record<string, unknown>): Promise<Response> {
    if (!config.botToken || !config.adminId || !config.turnstileSecret) return fail(503, "not_configured");
    const row = {
      full_name: clean(body.full_name, 100),
      school: clean(body.school, 150),
      email: clean(body.email, 254)?.toLowerCase(),
      phone: clean(body.phone, 30),
      message: clean(body.message, 500),
    };
    if (!row.full_name || !row.school || !row.email || !EMAIL.test(row.email) || row.phone === null || row.message === null) {
      return fail(400, "invalid_input");
    }
    if (!(await captchaOk(body.captcha))) return fail(400, "captcha_failed");

    const since = new Date(Date.now() - 3600_000).toISOString();
    const recent = await supabase("GET",
      `/rest/v1/account_requests?select=id&created_at=gt.${since}&limit=${MAX_REQUESTS_PER_HOUR}`);
    if (!recent.ok) return fail(503, "unavailable");
    if (recent.data.length >= MAX_REQUESTS_PER_HOUR) return fail(429, "too_many");

    const saved = await supabase("POST", "/rest/v1/account_requests", row);
    if (saved.code === "23505") return json(200, { status: "ok" }); // email này đã có yêu cầu đang chờ
    if (!saved.ok) return fail(503, "unavailable");

    const request = saved.data[0] as AccountRequest;
    const sent = await telegram("sendMessage", {
      chat_id: config.adminId,
      text: `Yêu cầu tài khoản mới\n\n${describe(request)}`,
      link_preview_options: { is_disabled: true },
      reply_markup: {
        inline_keyboard: [[
          { text: "Duyệt", callback_data: `ok:${request.id}` },
          { text: "Từ chối", callback_data: `no:${request.id}` },
        ]],
      },
    });
    if (!sent) { // không ai biết có yêu cầu này: xoá để người dùng gửi lại được
      await supabase("DELETE", `/rest/v1/account_requests?id=eq.${request.id}`);
      return fail(503, "unavailable");
    }
    return json(200, { status: "ok" });
  }

  async function handleForgot(body: Record<string, unknown>): Promise<Response> {
    if (!config.turnstileSecret) return fail(503, "not_configured");
    const email = clean(body.email, 254)?.toLowerCase();
    if (!email || !EMAIL.test(email)) return fail(400, "invalid_input");
    if (!(await captchaOk(body.captcha))) return fail(400, "captcha_failed");
    // Luôn trả lời như nhau để không lộ email nào có tài khoản; lỗi thật nằm trong nhật ký của hàm
    await supabase("POST", "/auth/v1/recover", { email });
    return json(200, { status: "ok" });
  }

  async function setStatus(id: string, status: string) {
    return await supabase("PATCH", `/rest/v1/account_requests?id=eq.${id}`,
      { status, updated_at: new Date().toISOString() });
  }

  async function decide(id: string, approve: boolean): Promise<{ row?: AccountRequest; note: string; done: boolean }> {
    // Giành quyền xử lý trong một câu lệnh: bấm đúp hay Telegram gửi lại cũng chỉ chạy một lần
    const stale = new Date(Date.now() - STALE_MS).toISOString();
    const claimed = await supabase("PATCH",
      `/rest/v1/account_requests?id=eq.${id}&or=(status.eq.pending,and(status.eq.processing,updated_at.lt.%22${stale}%22))`,
      { status: approve ? "processing" : "rejected", updated_at: new Date().toISOString() });
    if (!claimed.ok) return { note: "Chưa kết nối được cơ sở dữ liệu. Vui lòng bấm lại.", done: false };
    const row = claimed.data[0] as AccountRequest | undefined;
    if (!row) return { note: "Yêu cầu này đã được xử lý hoặc đang xử lý.", done: false };
    if (!approve) return { row, note: "❌ Đã từ chối.", done: true };

    let code = "network";
    try {
      const invited = await supabase("POST", "/auth/v1/invite", { email: row.email, data: { full_name: row.full_name, school: row.school } });
      code = invited.code;
    } catch {
      // giữ code = "network"
    }
    if (code && code !== "email_exists") {
      await setStatus(id, "pending");
      return { row, note: `Chưa tạo được tài khoản cho ${row.email} (lỗi: ${code}). Bấm Duyệt để thử lại.`, done: false };
    }
    await setStatus(id, "approved");
    return {
      row, done: true,
      note: code ? "ℹ️ Email này đã có tài khoản. Người dùng có thể bấm Quên mật khẩu." : "✅ Đã tạo tài khoản và gửi email mời.",
    };
  }

  async function handleTelegram(req: Request): Promise<Response> {
    if (!config.botToken || req.headers.get("x-telegram-bot-api-secret-token") !== await webhookSecret()) {
      return fail(401, "unauthorized");
    }
    const update = await req.json();
    const query = update.callback_query;
    if (!query) {
      const from = update.message?.from?.id;
      if (from && !config.adminId) { // lúc cài đặt: cho chủ bot biết ID của mình
        await telegram("sendMessage", { chat_id: from, text: `ID Telegram của bạn: ${from}` });
      } else if (from && String(from) === config.adminId) {
        await say("Bot đang hoạt động. Yêu cầu tài khoản mới sẽ được gửi vào đây.");
      }
      return json(200, {});
    }

    const [action, id] = String(query.data ?? "").split(":");
    if (!config.adminId || String(query.from?.id) !== config.adminId || !["ok", "no"].includes(action) || !UUID.test(id ?? "")) {
      await telegram("answerCallbackQuery", { callback_query_id: query.id, text: "Bạn không có quyền này." });
      return json(200, {});
    }
    const { row, note, done } = await decide(id, action === "ok");
    await telegram("answerCallbackQuery", { callback_query_id: query.id, text: note.slice(0, 190) });
    if (row && done && query.message) {
      await telegram("editMessageText", { // sửa tin nhắn cũng gỡ luôn hai nút
        chat_id: query.message.chat.id, message_id: query.message.message_id,
        text: `${describe(row)}\n\n${note}`, link_preview_options: { is_disabled: true },
      });
    } else if (row) {
      await say(note);
    }
    return json(200, {});
  }

  async function handleSetup(): Promise<Response> {
    if (!config.botToken) return fail(503, "not_configured");
    const ok = await telegram("setWebhook", {
      url: `${config.supabaseUrl}/functions/v1/account-requests/telegram`,
      secret_token: await webhookSecret(),
      allowed_updates: ["message", "callback_query"],
    });
    return ok ? json(200, { status: "ok" }) : fail(502, "telegram_failed");
  }

  return async (req: Request): Promise<Response> => {
    const route = `${req.method} ${new URL(req.url).pathname.split("/").pop()}`;
    try {
      if (route === "GET setup") return await handleSetup();
      if (route === "POST telegram") return await handleTelegram(req);
      if (route === "POST request" || route === "POST forgot") {
        const body = await req.json().catch(() => null);
        if (!body || typeof body !== "object") return fail(400, "invalid_input");
        return await (route === "POST request" ? handleRequest(body) : handleForgot(body));
      }
      return fail(404, "not_found");
    } catch (e) {
      console.error(route, e instanceof Error ? e.name : "lỗi");
      return fail(503, "unavailable");
    }
  };
}
