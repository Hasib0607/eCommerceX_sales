/**
 * Baileys pairing fix reference for wa-hook / WhatsApp GateWay (Express).
 *
 * Symptom: phone shows "Logging in..." then fails; /status stays qr_ready.
 * Cause: after QR scan WhatsApp often closes with status 515 (restart required).
 *        Socket must reconnect using saved creds — otherwise pairing never completes.
 */
function getDisconnectStatusCode(lastDisconnect) {
  const err = lastDisconnect?.error;
  return (
    err?.output?.statusCode ??
    err?.status ??
    lastDisconnect?.output?.statusCode ??
    lastDisconnect?.status
  );
}

function attachConnectionHandlers(sock, { tenantId, onOpen, onLoggedOut }) {
  let restartAfter515 = false;

  sock.ev.on("connection.update", (update) => {
    const { connection, qr, lastDisconnect, isNewLogin } = update;

    if (qr) {
      // publish qr to session store → status qr_ready
    }

    if (connection === "open") {
      restartAfter515 = false;
      onOpen?.({ tenantId, isNewLogin });
      return;
    }

    if (connection !== "close") {
      return;
    }

    const statusCode = getDisconnectStatusCode(lastDisconnect);

    if (statusCode === 515 || statusCode === "515") {
      restartAfter515 = true;
      // Do NOT wipe creds. Recreate socket with same auth state for this tenant.
      return recreateSocketForTenant(tenantId, { after515: true });
    }

    if (statusCode === 401 || statusCode === "401") {
      onLoggedOut?.({ tenantId });
      return wipeTenantSession(tenantId);
    }

    if (restartAfter515) {
      return recreateSocketForTenant(tenantId, { after515: true });
    }
  });
}

// recreateSocketForTenant / wipeTenantSession: implement using your session manager.
