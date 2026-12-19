// Klien WebAuthn + alur tanda tangan untuk Demo TTE.
"use strict";

let selectedFile = null; // { file_id } | { filename }
let overlayCancelled = false;

const $ = (id) => document.getElementById(id);

function show(el, kind, msg) {
  el.className = `status show ${kind}`;
  el.textContent = msg;
}

// Konversi base64url <-> ArrayBuffer (wajib untuk WebAuthn API).
function b64urlToBuf(s) {
  s = s.replace(/-/g, "+").replace(/_/g, "/");
  while (s.length % 4) s += "=";
  const bin = atob(s);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return bytes.buffer;
}

function bufToB64url(buf) {
  const bytes = new Uint8Array(buf);
  let bin = "";
  for (const b of bytes) bin += String.fromCharCode(b);
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

// Ubah detail error dari FastAPI (string | array validasi | objek) jadi teks.
function formatDetail(detail, fallback) {
  if (!detail) return fallback;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((d) => (typeof d === "string" ? d : d.msg || JSON.stringify(d)))
      .join("; ");
  }
  return detail.msg || JSON.stringify(detail);
}

async function postForm(url, fields = {}) {
  const body = new FormData();
  for (const [k, v] of Object.entries(fields)) body.append(k, v);
  const res = await fetch(url, { method: "POST", body });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(formatDetail(data.detail, `HTTP ${res.status}`));
  return data;
}

// ---------------------------------------------------------------- Langkah 1
$("pdfSelect").addEventListener("change", (e) => {
  if (e.target.value) {
    selectedFile = { filename: e.target.value };
    $("pdfUpload").value = "";
    show($("fileStatus"), "ok", `Dipilih: ${e.target.value}`);
  }
});

$("pdfUpload").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  if (!file) return;
  const body = new FormData();
  body.append("file", file);
  try {
    const res = await fetch("/api/upload", { method: "POST", body });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
    selectedFile = { file_id: data.file_id };
    $("pdfSelect").value = "";
    show($("fileStatus"), "ok", `Diunggah: ${data.filename}`);
  } catch (err) {
    show($("fileStatus"), "err", `Upload gagal: ${err.message}`);
  }
});

// ---------------------------------------------------------------- Langkah 2
$("registerBtn").addEventListener("click", async () => {
  const st = $("passkeyStatus");
  if (!window.PublicKeyCredential) {
    show(st, "err", "Browser tidak mendukung passkey/WebAuthn.");
    return;
  }
  try {
    const opts = await postForm("/api/webauthn/register/options");
    const publicKey = {
      ...opts,
      challenge: b64urlToBuf(opts.challenge),
      user: { ...opts.user, id: b64urlToBuf(opts.user.id) },
      excludeCredentials: (opts.excludeCredentials || []).map((c) => ({
        ...c,
        id: b64urlToBuf(c.id),
      })),
    };
    const cred = await navigator.credentials.create({ publicKey });
    const payload = {
      id: cred.id,
      rawId: bufToB64url(cred.rawId),
      type: cred.type,
      response: {
        clientDataJSON: bufToB64url(cred.response.clientDataJSON),
        attestationObject: bufToB64url(cred.response.attestationObject),
        transports: cred.response.getTransports ? cred.response.getTransports() : [],
      },
      clientExtensionResults: cred.getClientExtensionResults(),
    };
    const result = await postForm("/api/webauthn/register/verify", {
      credential: JSON.stringify(payload),
    });
    show(st, "ok", result.message);
  } catch (err) {
    show(st, "err", `Registrasi gagal: ${err.message}`);
  }
});

// ---------------------------------------------------------------- Overlay sidik jari
const overlay = $("fingerOverlay");
const overlayFinger = $("overlayFinger");

function openFingerOverlay(title, text) {
  overlayCancelled = false;
  $("overlayTitle").textContent = title;
  $("overlayText").textContent = text;
  overlay.hidden = false;
  overlayFinger.classList.add("armed");
}

function closeFingerOverlay() {
  overlay.hidden = true;
  overlayFinger.classList.remove("armed");
}

$("overlayCancel").addEventListener("click", () => {
  overlayCancelled = true;
  closeFingerOverlay();
});

// Meminta sidik jari/passkey dan mengembalikan kredensial WebAuthn.
async function requestPasskey() {
  const opts = await postForm("/api/webauthn/login/options");
  const publicKey = {
    ...opts,
    challenge: b64urlToBuf(opts.challenge),
    allowCredentials: (opts.allowCredentials || []).map((c) => ({
      ...c,
      id: b64urlToBuf(c.id),
    })),
  };
  const cred = await navigator.credentials.get({ publicKey });
  return {
    id: cred.id,
    rawId: bufToB64url(cred.rawId),
    type: cred.type,
    response: {
      clientDataJSON: bufToB64url(cred.response.clientDataJSON),
      authenticatorData: bufToB64url(cred.response.authenticatorData),
      signature: bufToB64url(cred.response.signature),
      userHandle: cred.response.userHandle
        ? bufToB64url(cred.response.userHandle)
        : null,
    },
    clientExtensionResults: cred.getClientExtensionResults(),
  };
}

// ---------------------------------------------------------------- Langkah 3
$("signBtn").addEventListener("click", async () => {
  const st = $("signStatus");
  if (!selectedFile) {
    show(st, "err", "Pilih file PDF terlebih dahulu.");
    return;
  }
  $("signBtn").disabled = true;
  try {
    // 1. Minta sidik jari dulu (overlay + prompt Windows Hello / Touch ID).
    openFingerOverlay(
      "Tempelkan sidik jari Anda",
      "Konfirmasi dengan sidik jari / Windows Hello untuk menempelkan sertifikat."
    );
    const credential = await requestPasskey();
    if (overlayCancelled) throw new Error("Dibatalkan oleh pengguna");
    closeFingerOverlay();

    // 2. Sidik jari cocok -> server memverifikasi dan menempelkan sertifikat.
    show(st, "info", "Sidik jari terverifikasi. Menandatangani PDF (TSA + LTV)...");
    const result = await postForm("/api/sign", {
      ...selectedFile,
      credential: JSON.stringify(credential),
      signer_name: $("signerName").value,
      reason: $("reason").value,
      location: $("location").value,
      tsa: $("tsa").value,
    });
    show(
      st,
      "ok",
      `✅ Berhasil: ${result.signed} (TSA: ${result.tsa}, LTV: ${result.ltv ? "aktif" : "tidak"})`
    );
    $("downloadBox").style.display = "block";
    $("downloadLink").href = result.download_url;
    $("downloadLink").textContent = `Unduh ${result.signed}`;
  } catch (err) {
    // Sidik jari tidak cocok/ditolak -> server mengembalikan 401 Unauthorized.
    const unauthorized = /unauthorized/i.test(err.message);
    show(
      st,
      "err",
      unauthorized
        ? `🚫 UNAUTHORIZED: sidik jari tidak sesuai. Sertifikat tidak ditempelkan. (${err.message})`
        : `Gagal: ${err.message}`
    );
  } finally {
    closeFingerOverlay();
    $("signBtn").disabled = false;
  }
});
