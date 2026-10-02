import { defineAuth } from "@aws-amplify/backend";

/** Staff sign-in. Staff are invited by an admin; there is no public sign-up. */
export const auth = defineAuth({
  loginWith: {
    email: {
      userInvitation: {
        emailSubject: "Your Aba Transport dispatch account",
        emailBody: (user, code) =>
          `You've been added to Aba Transport dispatch. Sign in with ${user()} and the temporary password ${code()}. You'll choose your own password on first sign-in.`,
      },
    },
  },
  multifactor: { mode: "OPTIONAL", totp: true },
  accountRecovery: "EMAIL_ONLY",
});
