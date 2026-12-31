Optional Caddy snippets (`*.caddy`) for this server only. Do not commit real ones.

Example `basic-auth.caddy` for the TEST environment (hash from `caddy hash-password`):

    basic_auth {
        testuser $2a$14$...hash...
    }
