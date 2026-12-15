# ADR 0002 – Autentificare internă, fără furnizor extern de identitate

- Stare: propus (Faza 0)
- Context: aplicația trebuie să ruleze identic în cloud și pe server propriu; nu vrem dependență de Firebase/Auth0/Cognito.
- Decizie: modul intern de autentificare (Argon2id, JWT de acces scurt, refresh token rotativ în cookie HttpOnly, revocabil, MFA TOTP opțional/impus per rol).
- Consecințe: responsabilitatea securității autentificării ne revine – acoperită de teste dedicate și revizuire de securitate în Faza 6. OIDC (ex. Keycloak) poate fi adăugat ulterior.
