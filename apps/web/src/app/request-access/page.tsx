// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
import type { Metadata } from "next";
import Link from "next/link";
import { buttonStyles } from "@/components/ui/button";
import { Wordmark } from "@/components/wordmark";

export const metadata: Metadata = { title: "Request access" };

export default function RequestAccessPage() {
  return (
    <main className="flex min-h-dvh items-center justify-center px-4">
      <div className="w-full max-w-sm">
        <Wordmark className="text-lg text-text" />
        <h1 className="mt-8 text-xl font-semibold tracking-tight text-text">You are not on the beta list yet</h1>
        <p className="mt-2 text-md text-muted">
          ATLAS is open to a small group of analysts while we finish the first release. Your sign-in worked, but this
          account is not on the list, so we have not created anything for it.
        </p>
        <p className="mt-4 text-md text-muted">
          If a colleague already uses ATLAS, ask them to invite you from Team. Otherwise, email{" "}
          <a className="text-accent underline underline-offset-2" href="mailto:alan.john@flowtogen.com?subject=ATLAS%20beta%20access">
            alan.john@flowtogen.com
          </a>{" "}
          and we will be in touch.
        </p>
        <Link href="/sign-in" className={buttonStyles({ variant: "secondary", className: "mt-8" })}>
          Use a different account
        </Link>
      </div>
    </main>
  );
}
