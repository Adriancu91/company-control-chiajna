import { useState } from "react";
import { getBlob } from "../api/client";
import { Alert, useErrorText } from "./ui";
import { Icon } from "./Icon";

/** Downloads a file made on the server (an installed iPhone app cannot print a page). */
export async function downloadFile(path: string, filename: string, type: string) {
  const blob = await getBlob(path);
  const file = new File([blob], filename, { type });
  const url = URL.createObjectURL(file);
  const a = document.createElement("a");
  a.href = url; a.download = filename; a.rel = "noopener";
  document.body.appendChild(a); a.click(); a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 60000);
}

export const downloadPdf = (path: string, filename: string) => downloadFile(path, filename, "application/pdf");
export const XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";

export function PdfButton({ path, filename, label, className = "btn secondary block" }: { path: string; filename: string; label: string; className?: string }) {
  const errText = useErrorText();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return (
    <>
      <button type="button" className={`${className} noprint`} disabled={busy} onClick={async () => {
        setBusy(true); setError("");
        try { await downloadPdf(path, filename); } catch (e) { setError(errText(e)); } finally { setBusy(false); }
      }}><Icon n="file" /> {label}</button>
      <Alert kind="error">{error}</Alert>
    </>
  );
}
