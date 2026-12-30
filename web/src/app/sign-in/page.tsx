import type { Metadata } from "next"
import Link from "next/link"
import { notFound, redirect } from "next/navigation"
import { SignInForm } from "@/components/finance/sign-in/forms"
import { SignInPage } from "@/components/finance/sign-in/sign-in-page"
import { insidePath } from "@/lib/finance/connection"
import { passwordSignIn, signedOut } from "@/lib/finance/session"
import { anyoneCanSignIn } from "@/lib/finance/sessions"

export const metadata: Metadata = { title: "Sign in · Housebooks" }
export const dynamic = "force-dynamic"

export default async function SignIn({ searchParams }: { searchParams: Promise<{ next?: string | string[] }> }) {
  if (!passwordSignIn()) notFound()
  const next = insidePath((await searchParams).next)
  if (!(await signedOut())) redirect(next)
  if (!(await anyoneCanSignIn())) redirect("/join")
  return (
    <SignInPage title="Sign in">
      <SignInForm next={next} />
      <p className="text-sm text-muted-foreground">New here, or forgot your password? Ask your household&rsquo;s admin for a link, or <Link href="/join" className="text-link underline underline-offset-4">enter a code</Link>.</p>
    </SignInPage>
  )
}
