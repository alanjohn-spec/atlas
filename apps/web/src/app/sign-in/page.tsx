// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { buttonStyles } from "@/components/ui/button";
import { Wordmark } from "@/components/wordmark";
import { getMe, getProviders } from "@/lib/server";
import { DevSignIn } from "./dev-sign-in";

export const metadata: Metadata = { title: "Sign in" };

const ERRORS: Record<string, string> = {
  cancelled: "Sign-in was cancelled. You can try again whenever you are ready.",
  expired: "That sign-in link expired. Please start again.",
  failed: "Google could not confirm your sign-in. Please try again.",
};

export default async function SignInPage({ searchParams }: { searchParams: Promise<{ error?: string; next?: string }> }) {
  if (await getMe()) redirect("/overview");
  const [{ error, next }, providers] = await Promise.all([searchParams, getProviders()]);
  const message = error ? (ERRORS[error] ?? ERRORS.failed) : null;
  const start = `/api/v1/auth/google/start${next ? `?next=${encodeURIComponent(next)}` : ""}`;

  return (
    <main className="flex min-h-dvh items-center justify-center px-4">
      <div className="w-full max-w-sm">
        <Wordmark className="text-lg text-text" />
        <h1 className="mt-8 text-xl font-semibold tracking-tight text-text">Know what moved, and why.</h1>
        <p className="mt-2 text-md text-muted">
          What changed in oil, gas and refined products across the US and India, with the evidence one click away.
        </p>

        {message ? (
          <p role="alert" className="mt-6 rounded-control border border-bad/40 px-3 py-2 text-base text-bad">
            {message}
          </p>
        ) : null}

        <div className="mt-8 space-y-3">
          {providers.google ? (
            <a href={start} className={buttonStyles({ variant: "secondary", size: "lg", className: "w-full" })}>
              <GoogleMark /> Continue with Google
            </a>
          ) : (
            <p className="rounded-control border border-border px-3 py-2 text-sm text-muted">
              Google sign-in is not configured on this server yet.
            </p>
          )}
          {providers.dev ? <DevSignIn /> : null}
        </div>

        <p className="mt-8 text-sm text-faint">
          ATLAS is in private beta. If your account is not on the list yet, you will be able to request access.
        </p>
      </div>
      <p className="fixed bottom-4 left-0 right-0 text-center text-xs text-faint">
        <Link href="/terms" className="underline-offset-2 hover:underline">Terms</Link> ·{" "}
        <Link href="/privacy" className="underline-offset-2 hover:underline">Privacy</Link>
      </p>
    </main>
  );
}

function GoogleMark() {
  // Google's standard multi-colour "G", as their sign-in branding guidelines require.
  return (
    <svg viewBox="0 0 18 18" width="18" height="18" aria-hidden>
      <path fill="#4285F4" d="M17.64 9.2c0-.64-.06-1.25-.16-1.84H9v3.48h4.84a4.14 4.14 0 0 1-1.8 2.72v2.26h2.92c1.7-1.57 2.68-3.88 2.68-6.62Z" />
      <path fill="#34A853" d="M9 18c2.43 0 4.47-.8 5.96-2.18l-2.92-2.26c-.8.54-1.84.86-3.04.86-2.34 0-4.32-1.58-5.03-3.7H.96v2.33A9 9 0 0 0 9 18Z" />
      <path fill="#FBBC05" d="M3.97 10.72A5.4 5.4 0 0 1 3.68 9c0-.6.1-1.18.29-1.72V4.95H.96A9 9 0 0 0 0 9c0 1.45.35 2.83.96 4.05l3.01-2.33Z" />
      <path fill="#EA4335" d="M9 3.58c1.32 0 2.5.45 3.44 1.35l2.58-2.58A9 9 0 0 0 .96 4.95l3.01 2.33C4.68 5.16 6.66 3.58 9 3.58Z" />
    </svg>
  );
}
