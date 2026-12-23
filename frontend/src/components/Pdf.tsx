import { useState } from "react";
import { getBlob } from "../api/client";
import { Alert, useErrorText } from "./ui";

/** Downloads a PDF made on the server (an installed iPhone app cannot print a page). */
export async function downloadPdf(path: string, filename: string) {
  const blob = await getBlob(path);
  const file = new File([blob], filename, { type: "application/pdf" });
  const url = URL.createObjectURL(file);
  const a = document.createElement("a");
  a.href = url; a.download = filename; a.rel = "noopener";
  document.body.appendChild(a); a.click(); a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 60000);
}

export function PdfButton({ path, filename, label, className = "btn secondary block" }: { path: string; filename: string; label: string; className?: string }) {
  const errText = useErrorText();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return (
    <>
      <button type="button" className={`${className} noprint`} disabled={busy} onClick={async () => {
        setBusy(true); setError("");
        try { await downloadPdf(path, filename); } catch (e) { setError(errText(e)); } finally { setBusy(false); }
      }}>📄 {label}</button>
      <Alert kind="error">{error}</Alert>
    </>
  );
}
