/**
 * Two sign-in modes:
 *  - dev:     pick one of the sample staff users; the API trusts the X-Dev-User header (local only).
 *  - cognito: sign in against the Amplify/Cognito user pool; the API verifies the ID token.
 */
import { Amplify } from "aws-amplify";
import { fetchAuthSession, getCurrentUser, signIn, signOut } from "aws-amplify/auth";

export const AUTH_MODE = (import.meta.env.VITE_AUTH_MODE ?? "dev") as "dev" | "cognito";
const DEV_KEY = "aba.devUser";

if (AUTH_MODE === "cognito") {
  Amplify.configure({
    Auth: {
      Cognito: {
        userPoolId: import.meta.env.VITE_COGNITO_USER_POOL_ID,
        userPoolClientId: import.meta.env.VITE_COGNITO_CLIENT_ID,
      },
    },
  });
}

export function devUser(): string | null {
  try { return localStorage.getItem(DEV_KEY); } catch { return null; }
}
export function setDevUser(email: string | null) {
  try { email ? localStorage.setItem(DEV_KEY, email) : localStorage.removeItem(DEV_KEY); } catch { /* ignore */ }
}

export async function authHeaders(): Promise<Record<string, string>> {
  if (AUTH_MODE === "dev") {
    const u = devUser();
    return u ? { "X-Dev-User": u } : {};
  }
  const session = await fetchAuthSession();
  const token = session.tokens?.idToken?.toString();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export async function isSignedIn(): Promise<boolean> {
  if (AUTH_MODE === "dev") return !!devUser();
  try { await getCurrentUser(); return true; } catch { return false; }
}

export async function cognitoSignIn(email: string, password: string) {
  const out = await signIn({ username: email, password });
  if (!out.isSignedIn) throw new Error("Finish setting your password first (first sign-in from the invite email).");
}

export async function logOut() {
  if (AUTH_MODE === "dev") setDevUser(null);
  else await signOut();
}
