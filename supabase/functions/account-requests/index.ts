import { createHandler } from "./handler.ts";

const env = (name: string) => Deno.env.get(name) ?? "";

Deno.serve(createHandler({
  supabaseUrl: env("SUPABASE_URL"),
  secretKey: JSON.parse(env("SUPABASE_SECRET_KEYS") || "{}").default ?? "",
  botToken: env("TELEGRAM_BOT_TOKEN"),
  adminId: env("TELEGRAM_ADMIN_ID"),
  turnstileSecret: env("TURNSTILE_SECRET_KEY"),
}));
