// The small web address that Alpaca's sign-in needs. Alpaca wants the app's secret to stay on a server, and Wick runs on the
// buyer's own computer, so this keeps the secret and nothing else. It stores and logs nothing.
//
// GET  /alpaca/return  Alpaca sends the browser here. It goes on to the Wick app on the same computer, with a ticket.
// POST /alpaca/token   The app hands in the code, the ticket and its own proof, and gets the access token.
//
// The proof: the app makes a random word and shows only its hash in `state`. Whoever intercepts the code can't use it without the word.
const enc = new TextEncoder();
const url64 = (b) => btoa(String.fromCharCode(...new Uint8Array(b))).replaceAll("+", "-").replaceAll("/", "_").replaceAll("=", "");
const hash = async (text) => url64(await crypto.subtle.digest("SHA-256", enc.encode(text)));
const key = (env) => crypto.subtle.importKey("raw", enc.encode(env.TICKET_KEY), { name: "HMAC", hash: "SHA-256" }, false, ["sign", "verify"]);
const from64 = (t) => Uint8Array.from(atob(t.replaceAll("-", "+").replaceAll("_", "/")), (c) => c.charCodeAt(0));
const say = (status, text) => new Response(JSON.stringify(status === 200 ? text : { error: text }), { status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store" } });
const MINUTES = 5;

export default {
  async fetch(request, env) {
    const u = new URL(request.url), home = u.origin + "/alpaca/return";
    if (request.method === "GET" && u.pathname === "/alpaca/return") {
      const state = u.searchParams.get("state") || "", code = u.searchParams.get("code") || "", m = /^([\w-]{43})\.(\d{4,5})$/.exec(state);
      if (!m || Number(m[2]) < 1024 || Number(m[2]) > 65535) return say(400, "Start the sign-in again in the Wick app");
      const q = new URLSearchParams({ state });
      if (code && code.length < 300) {
        const at = String(Date.now());
        q.set("code", code);
        q.set("ticket", at + "." + url64(await crypto.subtle.sign("HMAC", await key(env), enc.encode([at, state, code].join("\n")))));
      }
      return new Response(null, { status: 302, headers: { Location: `http://127.0.0.1:${m[2]}/alpaca?${q}`, "Referrer-Policy": "no-referrer", "Cache-Control": "no-store" } });
    }
    if (request.method === "POST" && u.pathname === "/alpaca/token") {
      let b;
      try { b = await request.json(); } catch { return say(400, "Unknown request"); }
      const { code, state, ticket, proof } = b || {};
      if (![code, state, ticket, proof].every((x) => typeof x === "string" && x.length < 400)) return say(400, "Unknown request");
      const [at, seal] = ticket.split(".");
      let good = false;
      try { good = await crypto.subtle.verify("HMAC", await key(env), from64(seal), enc.encode([at, state, code].join("\n"))); } catch { /* not a seal */ }
      if (!good || Date.now() - Number(at) > MINUTES * 60000 || (await hash(proof)) !== state.split(".")[0]) return say(403, "This sign-in is not valid any more. Start it again in the Wick app");
      const r = await fetch("https://api.alpaca.markets/oauth/token", { method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: new URLSearchParams({ grant_type: "authorization_code", code, client_id: env.CLIENT_ID, client_secret: env.CLIENT_SECRET, redirect_uri: home }) });
      const m = await r.json().catch(() => ({}));
      return r.ok && m.access_token ? say(200, { access_token: m.access_token }) : say(502, "Alpaca did not complete the sign-in");
    }
    return say(404, "Nothing here");
  },
};
