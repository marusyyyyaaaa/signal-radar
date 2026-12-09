/* Access gate: data is served encrypted; a link with #k=<key> or the access code unlocks it. */
(function () {
  "use strict";
  const LS = "sr-site-key";
  const of = window.fetch.bind(window);
  const base = new URL(".", location.href).pathname;
  let resolveB, rejectNone;
  const ready = new Promise((r, j) => { resolveB = r; rejectNone = j; });
  let bundle = null, mode = "?";

  const b64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
  async function open(key, meta, bin) {
    const k = await crypto.subtle.importKey("raw", new TextEncoder().encode(key), "PBKDF2", false, ["deriveKey"]);
    const aes = await crypto.subtle.deriveKey({name: "PBKDF2", salt: b64(meta.salt), iterations: meta.iterations, hash: "SHA-256"}, k, {name: "AES-GCM", length: 256}, false, ["decrypt"]);
    const plain = await crypto.subtle.decrypt({name: "AES-GCM", iv: bin.slice(0, 12)}, aes, bin.slice(12));
    const txt = await new Response(new Blob([plain]).stream().pipeThrough(new DecompressionStream("gzip"))).text();
    return JSON.parse(txt);
  }
  const store = {get() { try { return localStorage.getItem(LS) || ""; } catch (e) { return ""; } },
    set(v) { try { v ? localStorage.setItem(LS, v) : localStorage.removeItem(LS); } catch (e) {} }};

  window.fetch = async function (input, init) {
    const url = new URL(typeof input === "string" ? input : input.url, location.href);
    if (url.origin === location.origin && url.pathname.startsWith(base + "data/")) {
      const rel = url.pathname.slice(base.length);
      if (!/^data\/(clutch|investors)\//.test(rel) && rel !== "data/bundle.json" && rel !== "data/bundle.bin") {
        await ready;
        if (mode === "bundle") {
          const t = bundle[rel];
          return t == null ? new Response("", {status: 404}) : new Response(t, {status: 200, headers: {"Content-Type": "application/json"}});
        }
      }
    }
    return of(input, init);
  };

  function lockUI(meta, bin, err) {
    const show = () => {
      if (document.getElementById("gate")) return;
      const d = document.createElement("div");
      d.id = "gate";
      d.innerHTML = `<form class="gcard" autocomplete="off"><div class="lt"><span>Signal Radar_</span><b>Private</b></div>
        <h3>Access code</h3><p class="m">Open the link you received, or paste the access code.</p>
        <div class="lockrow"><label class="fieldp" style="flex:1"><i aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><circle cx="8" cy="15" r="4"/><path d="M11 12l8-8M16 7l2 2M14 9l2 2"/></svg></i>
        <input type="password" id="gate-k" placeholder="access code" aria-label="Access code"></label><button class="go" type="submit" aria-label="Open">›</button></div>
        <p class="msg${err ? " err" : ""}" id="gate-m">${err || "For the CHI Software sales team only."}</p></form>`;
      document.body.appendChild(d);
      document.documentElement.classList.add("gated");
      d.querySelector("form").addEventListener("submit", async e => {
        e.preventDefault();
        const v = d.querySelector("#gate-k").value.trim(), m = d.querySelector("#gate-m");
        m.className = "msg"; m.textContent = "Checking…";
        try { bundle = await open(v, meta, bin); store.set(v); mode = "bundle"; d.remove(); document.documentElement.classList.remove("gated"); resolveB(); }
        catch (x) { m.className = "msg err"; m.textContent = "Wrong code. Ask the team for a fresh link."; }
      });
      setTimeout(() => d.querySelector("#gate-k").focus(), 50);
    };
    document.readyState === "loading" ? document.addEventListener("DOMContentLoaded", show) : show();
  }

  (async () => {
    let meta;
    try { const r = await of("data/bundle.json?v=" + Date.now()); if (!r.ok) throw 0; meta = await r.json(); }
    catch (e) { mode = "plain"; resolveB(); return; }   // local copy without encryption
    const bin = new Uint8Array(await (await of("data/bundle.bin?v=" + Date.now())).arrayBuffer());
    const h = new URLSearchParams(location.hash.slice(1)).get("k");
    if (h) history.replaceState(null, "", location.pathname + location.search);
    for (const k of [h, store.get()].filter(Boolean)) {
      try { bundle = await open(k, meta, bin); store.set(k); mode = "bundle"; resolveB(); return; } catch (e) {}
    }
    if (!h && store.get()) store.set("");
    lockUI(meta, bin, h ? "This link's code is out of date. Ask the team for a fresh link." : "");
  })();
  window.SRgate = {lock() { store.set(""); location.reload(); }};
})();
