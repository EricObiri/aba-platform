import { defineAuth } from "@aws-amplify/backend";

/** Staff sign-in. Staff are invited by an admin; there is no public sign-up. */
export const auth = defineAuth({
  loginWith: {
    email: {
      userInvitation: {
        emailSubject: "Your Aba Transport staff account",
        emailBody: (user, code) =>
          `<p>You've been added to the Aba Transport staff system.</p>` +
          `<p>Sign in at <a href="https://admin.abatransport.app">https://admin.abatransport.app</a> with:</p>` +
          `<p>Email: <b>${user()}</b><br>Temporary password: <b>${code()}</b></p>` +
          `<p>You'll choose your own password right after signing in. The temporary password expires in 7 days; ` +
          `if it does, ask your administrator to resend the invite.</p>`,
      },
    },
  },
  multifactor: { mode: "OPTIONAL", totp: true },
  accountRecovery: "EMAIL_ONLY",
});
