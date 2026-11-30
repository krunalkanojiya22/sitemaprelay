import { useState, type ComponentProps, type FormEvent, type ReactNode } from "react"
import { errorMessage } from "@/api/client"
import { ErrorAlert } from "@/components/states"
import { Button } from "@/components/ui/button"
import { Field, FieldDescription, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Spinner } from "@/components/ui/spinner"

export function TextField({
  name,
  label,
  hint,
  id = name,
  ...props
}: ComponentProps<typeof Input> & { name: string; label: string; hint?: string }) {
  return (
    <Field>
      <FieldLabel htmlFor={id}>{label}</FieldLabel>
      <Input id={id} name={name} required {...props} />
      {hint && <FieldDescription>{hint}</FieldDescription>}
    </Field>
  )
}

/** A form that disables itself while submitting and shows the server's error. */
export function ActionForm({
  submitLabel,
  onSubmit,
  children,
}: {
  submitLabel: string
  onSubmit: (values: Record<string, string>, form: HTMLFormElement) => Promise<void>
  children?: ReactNode
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string>()

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const values = Object.fromEntries(new FormData(form)) as Record<string, string>
    if ("confirm" in values && values.confirm !== values.password) {
      setError("The passwords do not match.")
      return
    }
    setBusy(true)
    setError(undefined)
    try {
      await onSubmit(values, form)
    } catch (problem) {
      setError(errorMessage(problem))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit}>
      <FieldGroup>
        {error && <ErrorAlert message={error} />}
        {children}
        <Button type="submit" disabled={busy}>
          {busy && <Spinner />}
          {submitLabel}
        </Button>
      </FieldGroup>
    </form>
  )
}

export function NewPasswordFields() {
  return (
    <>
      <TextField
        name="password"
        label="New password"
        type="password"
        autoComplete="new-password"
        minLength={12}
        maxLength={128}
        hint="At least 12 characters."
      />
      <TextField
        name="confirm"
        label="Repeat password"
        type="password"
        autoComplete="new-password"
        maxLength={128}
      />
    </>
  )
}
