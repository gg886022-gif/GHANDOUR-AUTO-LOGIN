const LICENSE_HOURS = 24;
const ADMIN_SESSION_HOURS = 8;

function jsonResponse(payload, status = 200, headers = {}) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
      ...headers
    }
  });
}

function isoTime(value = new Date()) {
  return value.toISOString().replace(/\.\d{3}Z$/, "Z");
}

function normalizeKey(value) {
  return String(value || "").toUpperCase().replace(/[^A-Z0-9]/g, "");
}

function formatKey(value) {
  const normalized = normalizeKey(value);
  return normalized.match(/.{1,4}/g)?.join("-") || "";
}

function randomKey() {
  const bytes = crypto.getRandomValues(new Uint8Array(12));
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("").toUpperCase();
  return hex.match(/.{4}/g).join("-");
}

function randomToken() {
  return Array.from(crypto.getRandomValues(new Uint8Array(32)), (byte) =>
    byte.toString(16).padStart(2, "0")
  ).join("");
}

async function sha256(value) {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
  return Array.from(new Uint8Array(digest), (byte) =>
    byte.toString(16).padStart(2, "0")
  ).join("");
}

function constantTimeEqual(left, right) {
  if (typeof left !== "string" || typeof right !== "string" || left.length !== right.length) {
    return false;
  }
  let difference = 0;
  for (let index = 0; index < left.length; index += 1) {
    difference |= left.charCodeAt(index) ^ right.charCodeAt(index);
  }
  return difference === 0;
}

async function readJson(request) {
  try {
    const value = await request.json();
    return value && typeof value === "object" && !Array.isArray(value) ? value : null;
  } catch (error) {
    if (error instanceof SyntaxError) {
      return null;
    }
    throw error;
  }
}

async function expireOldLicenses(db) {
  await db.prepare(
    "UPDATE licenses SET status='expired' WHERE status='active' AND license_type!='lifetime' AND expires_at<=?"
  ).bind(isoTime()).run();
}

async function validateLicense(db, payload) {
  await expireOldLicenses(db);
  const key = formatKey(payload.key);
  if (normalizeKey(key).length !== 24) {
    return jsonResponse({ status: "invalid", message: "The activation key is invalid." }, 400);
  }

  const license = await db.prepare(
    "SELECT key_value,status,expires_at,license_type FROM licenses WHERE key_value=?"
  ).bind(key).first();

  if (!license) {
    return jsonResponse({ status: "invalid", message: "The activation key is invalid." }, 404);
  }
  if (license.status === "revoked") {
    return jsonResponse({ status: "revoked", message: "The activation key has been revoked." }, 403);
  }
  if (license.status === "expired") {
    return jsonResponse({ status: "expired", message: "This activation key has expired." }, 410);
  }
  if (license.status !== "active") {
    return jsonResponse({ status: "invalid", message: "The activation key is invalid." }, 400);
  }

  const now = new Date();
  if (license.license_type !== "lifetime") {
    const expiresAt = Date.parse(license.expires_at);
    if (!Number.isFinite(expiresAt)) {
      return jsonResponse({ status: "invalid", message: "The license expiration is invalid." }, 400);
    }
    const remaining = Math.floor((expiresAt - now.getTime()) / 1000);
    if (remaining <= 0) {
      await db.prepare("UPDATE licenses SET status='expired' WHERE key_value=?")
        .bind(key).run();
      return jsonResponse({ status: "expired", message: "This activation key has expired." }, 410);
    }
    await db.batch([
      db.prepare("UPDATE licenses SET activation_count=activation_count+1 WHERE key_value=?")
        .bind(key),
      db.prepare(
        "INSERT INTO license_activations(key_value,application_version,username,activated_at) VALUES(?,?,?,?)"
      ).bind(
        key,
        String(payload.application_version || ""),
        String(payload.username || ""),
        isoTime(now)
      )
    ]);
    return jsonResponse({
      status: "active",
      expires_at: license.expires_at,
      remaining_seconds: remaining
    });
  }

  await db.batch([
    db.prepare("UPDATE licenses SET activation_count=activation_count+1 WHERE key_value=?")
      .bind(key),
    db.prepare(
      "INSERT INTO license_activations(key_value,application_version,username,activated_at) VALUES(?,?,?,?)"
    ).bind(
      key,
      String(payload.application_version || ""),
      String(payload.username || ""),
      isoTime(now)
    )
  ]);
  return jsonResponse({
    status: "active",
    license_type: "lifetime",
    expires_at: null,
    remaining_seconds: 0
  });
}

async function issueVerifiedReward(db, transactionId) {
  if (normalizeKey(transactionId).length < 8) {
    return jsonResponse({ status: "verification_failed", message: "Invalid verification transaction." }, 400);
  }

  const existing = await db.prepare(
    "SELECT reward_granted FROM reward_transactions WHERE transaction_id=?"
  ).bind(transactionId).first();
  if (existing) {
    return existing.reward_granted
      ? jsonResponse({ status: "duplicate", message: "This reward transaction was already processed." }, 409)
      : jsonResponse({ status: "verification_failed", message: "The reward callback was not verified." }, 400);
  }

  const key = randomKey();
  const created = new Date();
  const createdAt = isoTime(created);
  const expiresAt = isoTime(new Date(created.getTime() + LICENSE_HOURS * 60 * 60 * 1000));
  try {
    await db.batch([
      db.prepare(
        "INSERT INTO licenses(key_value,status,created_at,expires_at) VALUES(?,'active',?,?)"
      ).bind(key, createdAt, expiresAt),
      db.prepare(
        "INSERT INTO reward_transactions(transaction_id,provider,status,reward_granted,license_key,created_at) VALUES(?,'reward_provider','verified',1,?,?)"
      ).bind(transactionId, key, createdAt),
      db.prepare("INSERT INTO audit_logs(action,details,created_at) VALUES(?,?,?)")
        .bind("license_issued", `Key issued for verified transaction ${transactionId}`, createdAt)
    ]);
  } catch (error) {
    if (String(error?.message || error).includes("reward_transactions.transaction_id")) {
      const duplicate = await db.prepare(
        "SELECT reward_granted FROM reward_transactions WHERE transaction_id=?"
      ).bind(transactionId).first();
      if (duplicate?.reward_granted) {
        return jsonResponse({ status: "duplicate", message: "This reward transaction was already processed." }, 409);
      }
      return jsonResponse({ status: "verification_failed", message: "The reward callback was not verified." }, 400);
    }
    throw error;
  }

  return jsonResponse({
    status: "active",
    license_type: "24h",
    key,
    created_at: createdAt,
    expires_at: expiresAt,
    remaining_seconds: LICENSE_HOURS * 60 * 60
  });
}

function sessionToken(request) {
  const cookie = request.headers.get("Cookie") || "";
  for (const item of cookie.split(";")) {
    const [name, ...parts] = item.trim().split("=");
    if (name === "ghandour_admin") {
      return parts.join("=");
    }
  }
  return "";
}

async function isAdminAuthorized(request, db) {
  const token = sessionToken(request);
  if (!token) {
    return false;
  }
  const tokenHash = await sha256(token);
  const session = await db.prepare(
    "SELECT expires_at FROM admin_sessions WHERE token_hash=?"
  ).bind(tokenHash).first();
  return Boolean(session && Date.parse(session.expires_at) > Date.now());
}

async function adminLogin(request, env, db, payload) {
  if (!env.GHANDOUR_ADMIN_PASSWORD) {
    return jsonResponse({
      status: "admin_unconfigured",
      message: "Administrator password is not configured."
    }, 503);
  }
  if (!constantTimeEqual(String(payload.password || ""), env.GHANDOUR_ADMIN_PASSWORD)) {
    return jsonResponse({ status: "unauthorized", message: "Invalid administrator credentials." }, 401);
  }

  const token = randomToken();
  const now = new Date();
  const expires = new Date(now.getTime() + ADMIN_SESSION_HOURS * 60 * 60 * 1000);
  await db.prepare(
    "INSERT INTO admin_sessions(token_hash,created_at,expires_at) VALUES(?,?,?)"
  ).bind(await sha256(token), isoTime(now), isoTime(expires)).run();

  const secure = new URL(request.url).protocol === "https:" ? "; Secure" : "";
  return jsonResponse(
    { status: "authorized" },
    200,
    {
      "Set-Cookie": `ghandour_admin=${token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=${ADMIN_SESSION_HOURS * 60 * 60}${secure}`
    }
  );
}

async function adminStats(db) {
  await expireOldLicenses(db);
  const result = await db.prepare(
    "SELECT (SELECT COUNT(*) FROM licenses) AS total, " +
    "(SELECT COUNT(*) FROM licenses WHERE status='active') AS active, " +
    "(SELECT COUNT(*) FROM licenses WHERE status='expired') AS expired, " +
    "(SELECT COUNT(*) FROM licenses WHERE status='revoked') AS revoked, " +
    "(SELECT COUNT(*) FROM reward_transactions WHERE reward_granted=1) AS rewards"
  ).first();
  return jsonResponse(result);
}

async function adminLicenses(db) {
  await expireOldLicenses(db);
  const [licenses, transactions] = await db.batch([
    db.prepare("SELECT * FROM licenses ORDER BY id DESC LIMIT 500"),
    db.prepare("SELECT * FROM reward_transactions ORDER BY id DESC LIMIT 100")
  ]);
  return jsonResponse({
    licenses: licenses.results,
    transactions: transactions.results
  });
}

async function revokeLicense(db, payload) {
  const key = formatKey(payload.key);
  if (normalizeKey(key).length !== 24) {
    return jsonResponse({ status: "not_found", key }, 404);
  }
  const now = isoTime();
  const result = await db.prepare(
    "UPDATE licenses SET status='revoked',revoked_at=? WHERE key_value=? AND status!='revoked'"
  ).bind(now, key).run();
  const revoked = Number(result.meta?.changes || 0) > 0;
  if (revoked) {
    await db.prepare("INSERT INTO audit_logs(action,details,created_at) VALUES(?,?,?)")
      .bind("license_revoked", `Key ${key} revoked`, now).run();
  }
  return jsonResponse(
    { status: revoked ? "revoked" : "not_found", key },
    revoked ? 200 : 404
  );
}

export async function onRequest({ request, env }) {
  const { pathname } = new URL(request.url);
  const db = env.DB;

  if (request.method === "OPTIONS") {
    return new Response(null, {
      status: 204,
      headers: {
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Headers": "Content-Type, X-Ghandour-Reward-Token",
        "Access-Control-Allow-Methods": "GET, POST, OPTIONS"
      }
    });
  }

  if (request.method === "GET" && pathname === "/api/v1/health") {
    return jsonResponse({ status: "ok", server_time: isoTime() });
  }

  if (request.method === "GET" && pathname === "/api/v1/admin/stats") {
    if (!await isAdminAuthorized(request, db)) {
      return jsonResponse({ status: "unauthorized", message: "Administrator authentication required." }, 401);
    }
    return adminStats(db);
  }

  if (request.method === "GET" && pathname === "/api/v1/admin/licenses") {
    if (!await isAdminAuthorized(request, db)) {
      return jsonResponse({ status: "unauthorized", message: "Administrator authentication required." }, 401);
    }
    return adminLicenses(db);
  }

  if (request.method === "POST") {
    const payload = await readJson(request);
    if (!payload) {
      return jsonResponse({ status: "invalid_request", message: "A valid JSON request is required." }, 400);
    }
    if (pathname === "/api/v1/licenses/validate") {
      return validateLicense(db, payload);
    }
    if (pathname === "/api/v1/rewards/verified") {
      const secret = env.GHANDOUR_REWARD_CALLBACK_SECRET || "";
      if (!secret) {
        return jsonResponse({
          status: "reward_provider_unavailable",
          message: "No verified reward provider is configured."
        }, 503);
      }
      if (!constantTimeEqual(request.headers.get("X-Ghandour-Reward-Token") || "", secret)) {
        return jsonResponse({ status: "unauthorized", message: "Reward callback authentication failed." }, 401);
      }
      return issueVerifiedReward(db, String(payload.transaction_id || ""));
    }
    if (pathname === "/api/v1/admin/login") {
      return adminLogin(request, env, db, payload);
    }
    if (pathname === "/api/v1/admin/licenses/revoke") {
      if (!await isAdminAuthorized(request, db)) {
        return jsonResponse({ status: "unauthorized", message: "Administrator authentication required." }, 401);
      }
      return revokeLicense(db, payload);
    }
  }

  return jsonResponse({ status: "not_found", message: "Endpoint not found." }, 404);
}
