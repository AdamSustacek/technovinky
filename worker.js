// Prostředník mezi webem a Google Gemini. Vkládá se do Cloudflare Workers.
// Klíč se NEPÍŠE sem: ulož ho ve Workeru jako Secret s názvem GEMINI_KEY.
const MODEL = "gemini-3.8-flash";
const ALLOWED = /^https:\/\/[a-z0-9-]+\.github\.io$/i;   // odkud smí chodit dotazy

export default {
  async fetch(request, env) {
    const origin = request.headers.get("Origin") || "";
    if (!ALLOWED.test(origin)) return new Response("Zakázáno", { status: 403 });

    const headers = {
      "Access-Control-Allow-Origin": origin,
      "Access-Control-Allow-Methods": "POST, OPTIONS",
      "Access-Control-Allow-Headers": "Content-Type"
    };
    const reply = (body, status = 200) => Response.json(body, { status, headers });
    if (request.method === "OPTIONS") return new Response(null, { headers });
    if (request.method !== "POST") return reply({ error: "Jen POST" }, 405);
    if (!env.GEMINI_KEY) return reply({ error: "V Cloudflare zatím chybí klíč GEMINI_KEY." }, 503);

    let question, product;
    try {
      ({ question, product } = await request.json());
    } catch {
      return reply({ error: "Špatný dotaz" }, 400);
    }
    if (typeof question !== "string" || !question.trim() || question.length > 500) {
      return reply({ error: "Otázka musí mít 1 až 500 znaků." }, 400);
    }

    const body = {
      systemInstruction: { parts: [{ text:
        "Jsi poradce na webu o technice. Odpovídej česky, stručně a jen o technických produktech. " +
        "Když si nejsi jistý cenou nebo parametrem, řekni to a doporuč ověření u výrobce." }] },
      contents: [{ role: "user", parts: [{ text:
        `Produkt: ${String(product || "neurčen").slice(0, 100)}\nOtázka: ${question}` }] }]
    };

    const ask = (payload) => fetch(
      `https://generativelanguage.googleapis.com/v1beta/models/${MODEL}:generateContent`,
      { method: "POST",
        headers: { "Content-Type": "application/json", "x-goog-api-key": env.GEMINI_KEY },
        body: JSON.stringify(payload) });

    // Nejdřív s vyhledáváním Googlu; když ho tvůj účet nepovolí, tak bez něj
    let response = await ask({ ...body, tools: [{ google_search: {} }] });
    if (!response.ok) response = await ask(body);
    if (!response.ok) return reply({ error: `Gemini vrátilo chybu ${response.status}.` }, 502);

    const data = await response.json();
    const answer = (data.candidates?.[0]?.content?.parts || []).map((p) => p.text || "").join("").trim();
    return reply({ answer: answer || "Na tohle jsem nedostal odpověď." });
  }
};
