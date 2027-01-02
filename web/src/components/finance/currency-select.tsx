"use client"

import { selectField } from "@/components/finance/action-dialogs"
import { currencyName, MONEY } from "@/lib/finance/currencies"
import { currencyOptions, homeCurrency } from "@/lib/finance/home"

/** Any currency the ledger keeps, the household's own first. Starts at the main one. */
export function CurrencySelect({ id, name = "currency", value, grouped = true, ...rest }: { id: string; name?: string; value?: string | null; /** False where the household's own are being chosen. */ grouped?: boolean } & { /** With it the field is controlled by `value`. */ onChange?: React.ChangeEventHandler<HTMLSelectElement> }) {
  const own = grouped ? currencyOptions(value) : []
  const others = MONEY.filter((c) => !own.some(([code]) => code === c)).map((c) => <option key={c} value={c}>{currencyName(c)}</option>)
  return (
    <select id={id} name={name} {...(rest.onChange ? { value: value || homeCurrency() } : { defaultValue: value || homeCurrency() })} className={selectField} {...rest}>
      {own.length ? <><optgroup label="Your household">{own.map(([c, label]) => <option key={c} value={c}>{label}</option>)}</optgroup><optgroup label="Others">{others}</optgroup></> : others}
    </select>
  )
}
