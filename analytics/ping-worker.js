// Receives ClipMint's anonymous launch count (shorts_generator/ping.py).
//
// It keeps one record per random install ID per day, so a count of records for
// a day is a count of installs that started that day. It stores the ID, the
// app version and the operating system, and nothing else. This code does not
// read, store or log the request's IP address. The hosting provider sees
// connections as part of running the service.
//
// Binding: a KV namespace called PINGS (see analytics/README.md).

const ID_PATTERN = /^[a-f0-9]{32}$/;
const KEEP_SECONDS = 60 * 60 * 24 * 400;   // about 13 months, then it is gone

export default {
  async fetch(request, env) {
    if (request.method !== "POST") {
      return new Response("ClipMint launch count. Send a POST.", { status: 405 });
    }

    let body;
    try {
      body = await request.json();
    } catch (_) {
      return new Response("Not JSON.", { status: 400 });
    }

    const id = String((body && body.id) || "");
    if (!ID_PATTERN.test(id)) {
      return new Response("Bad id.", { status: 400 });
    }

    const version = String((body && body.version) || "").slice(0, 16);
    const os = String((body && body.os) || "").slice(0, 16);
    const day = new Date().toISOString().slice(0, 10);

    await env.PINGS.put(
      `day:${day}:${id}`,
      JSON.stringify({ version, os }),
      { expirationTtl: KEEP_SECONDS },
    );
    return new Response("ok");
  },
};
