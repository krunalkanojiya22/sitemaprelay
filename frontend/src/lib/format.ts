const formatter = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" })

export const formatDate = (value: string) => formatter.format(new Date(value))

const withTime = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" })

export const formatDateTime = (value: string | null, empty = "Never") =>
  value ? withTime.format(new Date(value)) : empty
