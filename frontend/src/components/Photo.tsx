import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { getBlob } from "../api/client";
import { Icon } from "./Icon";

/** Shows an attachment; the request carries the in-memory token, so no public URL exists. */
export function AuthImage({ id, alt, className }: { id: string; alt: string; className?: string }) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let u: string | null = null;
    getBlob(`/attachments/${id}/content`)
      .then((b) => {
        u = URL.createObjectURL(b);
        setUrl(u);
      })
      .catch(() => setFailed(true));
    return () => {
      if (u) URL.revokeObjectURL(u);
    };
  }, [id]);
  if (failed) return <span className="muted small"><Icon n="image" /> <Icon n="close" /></span>;
  if (!url) return <span className="thumb placeholder" />;
  return (
    <a href={url} target="_blank" rel="noreferrer">
      <img src={url} alt={alt} className={className ?? "thumb"} />
    </a>
  );
}

export async function openAttachment(id: string) {
  const b = await getBlob(`/attachments/${id}/content`);
  window.open(URL.createObjectURL(b), "_blank", "noopener");
}

/** Camera on phones (capture), file picker elsewhere. Keeps the original file untouched. */
export function PhotoInput({ value, onChange, label, accept = "image/*" }: {
  value: File | null;
  onChange: (f: File | null) => void;
  label: string;
  accept?: string;
}) {
  const { t } = useTranslation();
  const ref = useRef<HTMLInputElement>(null);
  const [preview, setPreview] = useState<string | null>(null);
  useEffect(() => {
    if (!value || !value.type.startsWith("image/")) {
      setPreview(null);
      return;
    }
    const u = URL.createObjectURL(value);
    setPreview(u);
    return () => URL.revokeObjectURL(u);
  }, [value]);
  return (
    <div className="photo-input">
      <input ref={ref} type="file" accept={accept} capture={accept === "image/*" ? "environment" : undefined}
        hidden onChange={(e) => onChange(e.target.files?.[0] ?? null)} />
      {preview && <img src={preview} alt="" className="preview" />}
      {value && !preview && <div className="muted small"><Icon n="file" /> {value.name}</div>}
      <button type="button" className="btn secondary block" onClick={() => ref.current?.click()}>
        <Icon n="camera" /> {value ? t("tr.retake") : label}
      </button>
    </div>
  );
}
