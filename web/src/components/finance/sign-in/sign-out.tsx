"use client"

import { AlertDialog, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger } from "@/components/ui/alert-dialog"
import { Button } from "@/components/ui/button"

/** Asks, then leaves the app through /sign-out: a plain form post, so the next page loads in full. */
export function SignOutDialog({ password, everything = false, trigger, open, onOpenChange }: {
  /** Signed in here with a password, rather than through Authentik. */
  password: boolean
  /** With Authentik: its session ends too (Admin → Server). */
  everything?: boolean
  trigger?: React.ReactNode
  open?: boolean
  onOpenChange?: (open: boolean) => void
}) {
  return (
    <AlertDialog open={open} onOpenChange={onOpenChange}>
      {trigger ? <AlertDialogTrigger asChild>{trigger}</AlertDialogTrigger> : null}
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Sign out of Housebooks?</AlertDialogTitle>
          <AlertDialogDescription>
            {password ? <>You&rsquo;ll need your password to come back on this device.</>
              : everything ? <>This also ends your Authentik session on this device, so other apps may ask you to sign in again.</>
              : <>Authentik&rsquo;s page opens next. If you stay signed in there, Housebooks opens again without asking.</>}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <form method="post" action="/sign-out">
          <AlertDialogFooter>
            <AlertDialogCancel type="button">Cancel</AlertDialogCancel>
            <Button type="submit">Sign out</Button>
          </AlertDialogFooter>
        </form>
      </AlertDialogContent>
    </AlertDialog>
  )
}
