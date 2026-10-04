/**
 * Two sign-in modes:
 *  - dev:     pick one of the sample staff users; the API trusts the X-Dev-User header (local only).
 *  - cognito: sign in against the Amplify/Cognito user pool; the API verifies the ID token.
 */
import { Amplify } from "aws-amplify";
import {
  confirmResetPassword, confirmSignIn, fetchAuthSession, getCurrentUser, resetPassword, signIn, signOut,
} from "aws-amplify/auth";
import { cognitoUserPoolsTokenProvider } from "aws-amplify/auth/cognito";
import { defaultStorage, sessionStorage } from "aws-amplify/utils";

export const AUTH_MODE = (import.meta.env.VITE_AUTH_MODE ?? "dev") as "dev" | "cognito";
const DEV_KEY = "aba.devUser";
const KEEP_KEY = "aba.keepSignedIn";

if (AUTH_MODE === "cognito") {
  Amplify.configure({
    Auth: {
      Cognito: {
        userPoolId: import.meta.env.VITE_COGNITO_USER_POOL_ID,
        userPoolClientId: import.meta.env.VITE_COGNITO_CLIENT_ID,
      },
    },
  });
  // Tokens live in localStorage when "Keep me signed in" was ticked, otherwise in this tab's sessionStorage.
  cognitoUserPoolsTokenProvider.setKeyValueStorage(keepSignedIn() ? defaultStorage : sessionStorage);
}

/** "Keep me signed in": stay signed in across browser restarts (until the refresh token expires, 30 days by default). */
export function keepSignedIn(): boolean {
  try { return localStorage.getItem(KEEP_KEY) !== "0"; } catch { return true; }
}
export function setKeepSignedIn(keep: boolean) {
  try { localStorage.setItem(KEEP_KEY, keep ? "1" : "0"); } catch { /* ignore */ }
  if (AUTH_MODE === "cognito") cognitoUserPoolsTokenProvider.setKeyValueStorage(keep ? defaultStorage : sessionStorage);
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

/**
 * What the sign-in form shows next:
 *  done         signed in
 *  newPassword  first sign-in with the temporary password from the invite email
 *  totp         the user turned on an authenticator app
 */
export type SignInStep = "done" | "newPassword" | "totp";

function toStep(next: { signInStep: string }): SignInStep {
  switch (next.signInStep) {
    case "DONE": return "done";
    case "CONFIRM_SIGN_IN_WITH_NEW_PASSWORD_REQUIRED": return "newPassword";
    case "CONFIRM_SIGN_IN_WITH_TOTP_CODE": return "totp";
    case "RESET_PASSWORD": throw new Error("This password must be reset. Use “Forgot password?” below.");
    default: throw new Error(`Sign-in needs a step this screen doesn't support yet (${next.signInStep}). Ask an admin.`);
  }
}

/** Turn Cognito's error names into plain sentences for staff. */
export function friendlyAuthError(x: unknown): string {
  const name = (x as { name?: string })?.name ?? "";
  const msg = x instanceof Error ? x.message : "";
  switch (name) {
    case "NotAuthorizedException":
      return /expired/i.test(msg)
        ? "Your temporary password has expired. Ask an admin to resend your invite."
        : "That email and password don't match. Check them and try again.";
    case "UserNotFoundException": return "That email and password don't match. Check them and try again.";
    case "InvalidPasswordException": return "Choose a password with at least 12 characters, including upper and lower case letters and a number.";
    case "CodeMismatchException": return "That code isn't right. Check it and try again.";
    case "ExpiredCodeException": return "That code has expired. Request a new one.";
    case "LimitExceededException": case "TooManyRequestsException": return "Too many attempts. Wait a few minutes and try again.";
    default: return msg || "Sign-in failed. Try again.";
  }
}

export async function cognitoSignIn(email: string, password: string): Promise<SignInStep> {
  try {
    const out = await signIn({ username: email, password });
    return toStep(out.nextStep);
  } catch (x) {
    // A session left over from an earlier sign-in counts as signed in.
    if ((x as { name?: string })?.name === "UserAlreadyAuthenticatedException") return "done";
    throw x;
  }
}

/** Answer the current challenge: the new password, or the 6-digit authenticator code. */
export async function cognitoConfirm(answer: string): Promise<SignInStep> {
  const out = await confirmSignIn({ challengeResponse: answer });
  return toStep(out.nextStep);
}

export async function sendResetCode(email: string) {
  await resetPassword({ username: email });
}

export async function finishReset(email: string, code: string, newPassword: string) {
  await confirmResetPassword({ username: email, confirmationCode: code, newPassword });
}

export async function logOut() {
  if (AUTH_MODE === "dev") setDevUser(null);
  else await signOut();
}
