const formatter = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" })

export const formatDate = (value: string) => formatter.format(new Date(value))
