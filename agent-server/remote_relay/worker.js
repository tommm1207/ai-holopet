/**
 * HoloPet Remote Wake & Task Relay (Cloudflare Worker)
 * ---------------------------------------------------
 * Role: When your Windows PC is sleeping or off, your phone sends a command here.
 *  - ESP32-S3 (always connected to Wi-Fi) polls GET /esp32/poll -> receives pc_cmd:"wake"
 *    -> wakes the PC via USB-HID + Wake-on-LAN!
 *  - As soon as Windows wakes up and agent-server runs, it polls GET /pc/poll
 *    -> executes the queued post-wake task (e.g. open Antigravity IDE, start Claude Remote Control).
 *
 * For production persistence across edge PoPs, bind a KV namespace `RELAY_KV` in wrangler.toml.
 *
 * KV budget: the free plan allows 1,000 writes a day, and the ESP32 and the PC poll every few seconds.
 * A poll therefore writes to KV only when it really took something off a queue; an idle poll is a read.
 */

const MEMORY_STORE = {
  esp32Queue: [],
  pcQueue: [],
  results: {},
};

function json(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json; charset=utf-8" },
  });
}

// Command id, also sent to the ESP32 as `turn_id` (it runs each id once): unique even for two commands
// that arrive in the same millisecond.
function newCommandId() {
  const rand =
    globalThis.crypto && typeof globalThis.crypto.randomUUID === "function"
      ? globalThis.crypto.randomUUID().slice(0, 8)
      : Math.random().toString(36).slice(2, 10);
  return `rt_${Date.now()}_${rand}`;
}

function authorized(request, env) {
  const secret = (env.HOLOPET_RELAY_SECRET || "").trim();
  if (!secret) return false;
  return request.headers.get("authorization") === `Bearer ${secret}`;
}

async function loadState(env) {
  if (env.RELAY_KV) {
    const raw = await env.RELAY_KV.get("relay_state", "json");
    if (raw) return raw;
  }
  return MEMORY_STORE;
}

async function saveState(env, state) {
  if (env.RELAY_KV) {
    await env.RELAY_KV.put("relay_state", JSON.stringify(state));
  }
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/health") {
      return json({ ok: true, kv_bound: Boolean(env.RELAY_KV) });
    }
    if (!(env.HOLOPET_RELAY_SECRET || "").trim()) {
      return json({ ok: false, error: "Relay secret not configured (fail-closed)" }, 503);
    }
    if (!authorized(request, env)) {
      return json({ ok: false, error: "Unauthorized" }, 401);
    }

    const state = await loadState(env);

    // 1. Phone / remote client enqueues wake + optional PC task
    if (request.method === "POST" && url.pathname === "/command") {
      const body = await request.json();
      const id = newCommandId();
      const pcCmd = body.pc_cmd || (body.wake !== false ? "wake" : "");
      if (pcCmd) {
        state.esp32Queue.push({ id, pc_cmd: pcCmd, created_at: Date.now() });
      }
      if (body.task && body.task.command) {
        state.pcQueue.push({
          id,
          command: body.task.command,
          payload: body.task.payload || {},
          created_at: Date.now(),
        });
      }
      state.results[id] = { id, status: "queued", updated_at: Date.now() };
      await saveState(env, state);
      return json({ ok: true, id, queued_esp32: Boolean(pcCmd), queued_pc: Boolean(body.task) });
    }

    // 2. ESP32-S3 polls when PC is asleep/unreachable
    if (request.method === "GET" && url.pathname === "/esp32/poll") {
      const nextCmd = state.esp32Queue.shift() || null;
      if (!nextCmd) return json({ ok: true, pc_cmd: "" }); // idle poll: nothing changed, no KV write
      await saveState(env, state);
      // turn_id lets the firmware run a command once even if the same poll result reaches it twice
      return json({ ok: true, id: nextCmd.id, turn_id: nextCmd.id, pc_cmd: nextCmd.pc_cmd });
    }

    // 3. PC agent-server polls once awake
    if (request.method === "GET" && url.pathname === "/pc/poll") {
      const nextTask = state.pcQueue.shift() || null;
      if (nextTask) await saveState(env, state); // idle poll: no KV write
      return json({ ok: true, task: nextTask });
    }

    // 4. PC posts execution result back
    if (request.method === "POST" && url.pathname === "/pc/result") {
      const body = await request.json();
      const id = body.id || newCommandId();
      state.results[id] = {
        id,
        status: body.ok ? "done" : "failed",
        result: body.result || "",
        updated_at: Date.now(),
      };
      await saveState(env, state);
      return json({ ok: true });
    }

    // 5. Phone checks status
    if (request.method === "GET" && url.pathname === "/status") {
      return json({ ok: true, results: state.results, pending_esp32: state.esp32Queue.length, pending_pc: state.pcQueue.length });
    }

    return json({ ok: false, error: "Not found" }, 404);
  },
};
