/** Leaves the app through /sign-out, as a page load of its own. */
export function signOut(): void {
  const form = document.createElement("form")
  form.method = "post"
  form.action = "/sign-out"
  document.body.append(form)
  form.submit()
}
