export interface Me {
  id: string;
  username: string;
  full_name: string;
  language: "ro" | "en";
  mfa_enabled: boolean;
  must_change_password: boolean;
  roles: string[];
  permissions: string[];
}

export interface TokenOut {
  access_token: string | null;
  expires_in: number | null;
  mfa_required: boolean;
  mfa_token: string | null;
  user: Me | null;
}

export interface RoleRef { id: string; code: string; name_ro: string; name_en: string }
export interface Override { permission: string; effect: "grant" | "deny"; reason?: string | null }

export interface UserOut {
  id: string;
  username: string;
  full_name: string;
  email: string | null;
  phone: string | null;
  language: "ro" | "en";
  status: "active" | "suspended";
  mfa_enabled: boolean;
  must_change_password: boolean;
  last_login_at: string | null;
  locked_until: string | null;
  roles: RoleRef[];
  overrides: Override[];
  effective_permissions: string[];
  version: number;
}

export interface PermissionOut { code: string; module: string; description_ro: string; description_en: string }

export interface RoleOut {
  id: string;
  code: string;
  name_ro: string;
  name_en: string;
  is_system: boolean;
  permissions: string[];
  user_count: number;
  version: number;
}

export interface AuditOut {
  id: number;
  occurred_at: string;
  actor_user_id: string | null;
  actor_name: string | null;
  actor_roles: string[];
  action: string;
  entity_type: string;
  entity_id: string | null;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  ip: string | null;
  request_id: string | null;
}

export interface AuditPage { items: AuditOut[]; next_before_id: number | null }
