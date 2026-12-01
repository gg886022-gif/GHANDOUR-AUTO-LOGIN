function jsonResponse(payload) {
  return new Response(JSON.stringify(payload), {
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff"
    }
  });
}

export async function onRequestGet() {
  return jsonResponse({
    status: "ok",
    server_time: new Date().toISOString().replace(/\.\d{3}Z$/, "Z")
  });
}
