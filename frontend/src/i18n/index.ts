import i18n from "i18next";
import { initReactI18next } from "react-i18next";
import en from "./en.json";
import ro from "./ro.json";

export const LANGS = ["ro", "en"] as const;
export type Lang = (typeof LANGS)[number];

const stored = typeof localStorage !== "undefined" ? localStorage.getItem("ccc.lang") : null;

void i18n.use(initReactI18next).init({
  resources: { ro: { translation: ro }, en: { translation: en } },
  lng: stored === "en" ? "en" : "ro",
  fallbackLng: "ro",
  interpolation: { escapeValue: false },
});

export function setLanguage(lang: Lang) {
  localStorage.setItem("ccc.lang", lang);
  document.documentElement.lang = lang;
  void i18n.changeLanguage(lang);
}

export default i18n;
