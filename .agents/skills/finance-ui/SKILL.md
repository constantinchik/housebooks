---
name: finance-ui
description: Use when adding, changing or reviewing any UI in this repo's web app (web/src pages, components, charts, tables, tooltips, filters, dialogs), including small layout or copy changes. The owner's standing UI preferences and how to check a change.
---

# Finance web UI

Rules drawn from the owner's corrections. Apply them before showing work, not after being told again. A direct request in the current task wins over this file.

## Decide what is on the page
- **Data decides the list, never code.** Every item that belongs shows up, including new and incomplete ones: a card without a statement is a row saying "No statement yet", not a missing row. After adding a filter or condition, ask which real item it silently drops.
- **Nothing that can't belong.** Cash on hand never has statements, so it isn't on Statements. A page shows only tools for its own items: no group merging on Transactions.
- **Each thing is edited in one place.** Cash on hand is an account: its balance is entered on its account page, not also in Settings.
- **Settings is your own; Admin is what you run for the household.** Separate pages with their own section lists, never one list with both.
- **A menu that would hold one item is that item:** the button goes there itself, with its icon in place of the menu chevron.
- **Say each thing once.** No legend when a list below already names the items (put the colour mark in the list), no section that repeats a warning shown elsewhere. Before removing a section, check nothing was visible only there; if so, say it.
- **Finished work stays findable.** Settled, archived or dismissed items go in a collapsed section at the end of the list (not behind a filter), with the reason and an undo that asks first and puts the item back where it was.

## Make it compact
- **No info icons for tooltips.** The text being explained is the trigger (`hint`); don't add an icon beside it.
- **A popup is a key to the screen, not a paragraph** (`hint-rows`): one idea per row, ordered by what is most prominent on the page.
  - A mark shows exactly what the page shows: same icon, colour, filled or hollow. Its picture matches its word (left out = minus, bars = bar chart). No fitting picture: text only, with dividers between groups.
  - An icon that names a secondary value in a popup also sits beside that value on the page, so it can be found. One icon, one meaning across the app. Check `marks` before picking an icon or colour, and add a concept there once a second place needs it.
  - On desktop, a popup over a card's chart opens upward when there is room (`above`).
- **On a page whose job is a list, the list is open.** Folding is the reader's choice, and a row shows its contents instead of hiding them behind its own arrow.
- **Rows are followed by eye:** in a list of transactions or receipts the amount stands in its own full-height column at the left, then name, date and contents under each other, then every action at the right (`ValueRow` in `inventory/purchase-review`). On phones every such row (transactions, things, receipts) takes two lines instead: what it is and, at the right edge, the amount; under it the details at the left edge and the actions at the right edge. A remark stays right beside the value it is about, never at the far edge.
- Elsewhere, **secondary lists collapse to one row that already answers the question**, and open on click. "Overdue: ▪▪ · Tomorrow: ▪ · Dec 31: ▪▪▪▪" beats a list of names.
- Summary cards show the headline value and the figures needed to read it. When accounts explain a figure, show a representative account and count any remaining accounts. Use the same colour marks as the rest of the page, and keep the full breakdown on demand.
- Cards in one row carry about the same amount: under the value, one or two short lines with the amounts colour-coded, never a table in one card only. Values line up across the row.
- **What needs action comes first**, with the warning colour and an icon. What only waits comes below it.
- **A count of what waits is a badge, never `(2)` in the name.** In the sidebar it sits over the item's icon (`badge` on `SidebarNavItem`), so the collapsed rail shows it too.
- **Group by what the owner acts on** (the day), and use account marks instead of names when space is short.
- When space runs out, drop whole items from the end. Never clip one: "Dec 28" cut to "Dec 2" is wrong data.
- **One currency leads.** Others collapse to a row with their total instead of repeating the page.
- Names wrap; they are never cut with "…". Breadcrumbs list only the pages above, since the title names this one.
- Headings are short and large enough to scan; drop words the context supplies ("Credit utilization", not "Credit card utilization").

## Numbers, tables and charts
- A reference line is labelled with its name and value beside the plot, never over the data.
- Labels left, amounts right in one aligned column with the total (`tabular-nums`).
- Sort by the number that matters, highest first. A chart's tooltip instead follows the drawing order, top to bottom.
- Ink carries data: a line as long as its amount is welcome, a line that only connects or decorates is not.
- **No custom animation.** Fly-ins, morphs and drawn connectors were built and rejected; tooltips just appear. If asked for motion, show a preview before deploying it.

- A category in a chart shows its icon tile (`CategoryTile` in `marks`): in its list, axis, legend, tooltip and inside slices and stacked segments big enough to hold it (`CategoryGlyph`), never squeezed into a small one. A chip keeps the coloured dot.

## Controls
- A control sits with what it changes. A filter that doesn't affect a section must not sit above it.
- A tile's corner pencil edits the whole item. A button for one value sits inside that value's badge, shows on tile hover (always on touch), and is a plus when it adds a new dated entry.
- Filters: one small button, highlighted with a count when active; removable chips; "Clear all". The button leads the same row as the chips and "Clear all".
- A view that hides rows by default (Spending only) is its own pressed toggle beside Filter, not a chip: "Clear all" leaves it, the page says how many it hides, and a link that promises all rows turns it off. Filters open in a dialog: "Clear all" at the top, short options together in one column, each long list of full-width checkbox rows in a column of its own on wide screens.
- A dropdown or popover that grows too large (several sections, a long list, its own scrolling) becomes a dialog, and a dialog uses columns on desktop.
- A list's count line sits between its filters and the list, not under the page title.
- A page's one main filter with a few values stands on the page as chips (`FilterStrip`; `named` when marks don't speak for themselves), not in a popup with a single section.
- Filters are multi-select: choosing one never clears another, even with quick clicks before the page has reloaded.
- Destructive or state-reversing buttons confirm first. An action on a card is an icon in its corner with a `tip`, not a text button. Disconnecting a service (`settings/disconnect-button`) is a quiet red icon (`danger`); solid red (`destructive`) only for the confirm button in the dialog (`danger` on `ConfirmAction`).
- A service that is set up shows its state, not its setup form; the form returns after disconnecting. This holds for every service on the page.
- While a background job is about to replace values, exactly those values are skeletons in their own place (the title too) and the rest of the page stays usable. Values it may not touch keep showing.
- An automatic answer says why, and what a person decided is never replaced by it: offer the answer with a Use button.
- A one-click change that reaches other rows says how many beforehand.
- A value to copy goes in a full-width `copy-box`; a short id goes beside the page's title as `CopyId` (`beside`), labelled inside the chip, never on a line of its own (on phones it ends the breadcrumb row), with the same copy icon always in view, not at the end of a list of facts. Revealing a hidden value never changes the box's size.
- A page about one thing opens with its card: the amount largest, then the account, the date and the chips, then the facts in divided rows. No row repeats what a chip already says.
- Adding or editing something (an account, a group, a rule) opens a dialog, not a form card inserted into the list. The Add button sits on the heading row, and a link to `?edit=<id>` opens the edit dialog directly.
- Focus the dialog itself when it opens so the keyboard stays closed on phones. Let Tab reach the controls. Confirmation prompts focus Cancel.

- Work that takes time or has several items (uploading, processing) gets its own page, never a dialog: every item stays visible with its state, asks its questions in place, and ends as a link to its result.
- **What was done automatically can be disagreed with where it is shown:** a button asks what is wrong in the person's own words, the AI corrects it, and the result appears in the same place with Undo. Changes to money are shown row by row and wait for Apply (`uploads/correction`).
- Infer what the data already says, show how it was inferred, and let it be changed. Ask only when unsure, with the likely answers as buttons.

## Wide screens
- Pages stay 1120 px unless the owner has approved a wide layout for that page: Spending, month, category, and an account with transactions. Widen another only when asked. Mark it `data-wide-page` (up to 1920 px) and add columns with `wide:` (page content of 90rem or more, sidebar counted).
- A wide page shows more side by side, never the same thing stretched. A transaction list stands in its own column, level with the summary tiles, which sit above the other column only.

## Transactions
- Every list of transactions is `transactions/transaction-list`: the amount in its own column at the left, the card, name, account and date, then the type and group chips at the right (in a narrow side column the group always under the type). On phones a row is two lines: card, logo, name and account, and the amount at the right edge, all on one centre line; under it the type chip at the left edge and the group chip at the right edge, never stacked. The shop's logo is as tall as the account's card, and every account's mark has the same box. Never a table, and never a second row design.
- A value the owner changes often is a chip that opens its choices and saves on click, with Undo in the bar at the bottom (`transaction-edits`). Category and type are one choice. Offer the wider change (the whole merchant) after the small one, not before.
- Accounts are filtered with chips on the page (`account-chips`, `FilterStrip`), not inside the Filter popup: logo and count only, the name on hover, never more than one row. Order is a Newest / Largest toggle (`sort-toggle`).
- Show all rows with a way to sort them, not a "top five" that hides the rest.

- A shop's name has its logo in front wherever it is listed (`BrandMark` in `brand-mark`, matched by `lib/finance/brands`). A shop without a logo shows its category's icon in a tile of the category's colour (`type`; `TypeTile` in `marks`), never a letter. Bars of spending by shop take the brand's colour, else the category's (`RankedBars shops`). Never write a brand's logo or colour into a page.
- The app ships well-known brands only (`brand-defaults` and a 96x96 WebP in `web/public/brands/`); local shops and changes belong in Admin → Brands, which lists what occurs in the data, not the whole catalogue.

## Things and decisions
- Things are a table like Groups, not a shelf of tiles (`inventory/item-table`), but with the price in its own shaded, full-height column at the left as in every list of transactions; then photo, name, shop, date, and a status only when something is open. The row opens the thing's own page, never a dialog. Its last column holds icon links to what it came from (the email, the transaction), each always in the same place. On phones a row is two lines like a transaction: photo, name and the price at the right edge on one centre line; under it the shop and date at the left edge and the links at the right edge.
- Photos are shown as they are: no background removal or cut-outs (rejected as unprofessional).
- A missing picture shows the kind's icon (`ItemMark`), never the words "unavailable".
- "Is this the same thing?" is asked with both sides next to each other, one labelled fact per row, saying beside the value whether it agrees (`inventory/purchase-review`). Answers save on click with Undo in the bottom bar; if one can't be undone, offer no Undo.

- Groups are a table to compare (`group-table`, headings from `sort-heading`): photo of the place, name, dates, then transactions and total at the right. Column headings sort it, kept in the URL; on phones the dates go under the name, the count under the total, and `SortToggle` does the sorting. A group without a photo shows its emoji (`GroupPhoto`).

## Phones
- A narrow screen hides no column: the row shows the value and expands to the rest.
- Design at 360–390 px as well as desktop. A tooltip must not cover the bars it describes.
- Large summary cards come in pairs. Fit two side by side at phone widths and keep the count even for every data state. Show an unpaired summary in a compact row outside the grid.
- Grids of tiles (accounts) keep at least two per row on phones; tighten padding and drop decoration (chevrons) rather than falling to one.
- A card picture reads like the card: its number low in the bottom left, on a solid badge that hides the sample holder's name printed on the art, and chips such as the limit top left. Check it on real card art, never only on a placeholder tile.
- Heading buttons shrink to icons (`iconOnPhones`) so the title keeps its room. Wide tables become a list that shows the value first; no important column behind sideways scrolling.
- Touch has no hover: the first tap shows details, the second opens (`useChartTaps`). A tap elsewhere closes. Mouse behaviour must not change because of touch code, and the reverse.

## Reuse
In `web/src/components/finance/`: `currency-select` (any choice of currency), `marks` (what each icon, dot and colour means), `card-heading`, `brand-mark` (a shop's logo and colour), `category-marks` (names, icons and choices of categories: `useCategories`; on the server `loadCategories`. The list is in the ledger, so never write a category's name, colour or icon into a page), `hint` (text that explains itself), `hint-rows` (inside of its popup), `reference-label` (a chart's reference line), `tip` (short label, instead of `title=`), `tip-card` (inside of a data tooltip), `filter-button` (any page's filters and chips), `confirm-action` (ask, then run), `service-logos` (marks of outside services, beside their name), `copy-box` (a value to copy, optionally hidden until clicked), `use-chart-taps`, `other-currency`, `stack-callout` (stacked-bar tooltip), `show-more`, `settle-month-dialog` (snooze or settle an overdue month, confirm, undo), `AccountMark` in `entity`, `transactions/` (list, `transactions-card` with sort and accounts, `type-chip`, `group-chip`). Extend these instead of making a second version.

## Check before saying it is done
Use the change in a real browser against invented data (`web/tests/fixtures/make_ledger.py` builds a ledger on the test Postgres; name a hand-made database without the `t_` prefix, because every test run drops those; run `next dev` on a spare port with `FINANCE_AUTH=off`). Passing tests and a first screenshot have missed real bugs here.
1. Desktop and phone widths (also 1920 and 2560 px on a wide page), with long names, no data, one item and many. Look for text past the screen edge and cut-off chart labels.
2. **Sequences, not just first load:** switch a tab, then hover; filter twice quickly; undo, then look at the warning; tap one bar, then another. Use real mouse and real touch input for each.
3. `npm run typecheck`, `npm run lint`, `npm test`, `npm run build` in `web/`.

In the report: what changed, what was given up, and whether it is live.

## Keep this current
When the owner corrects a UI choice, change the matching rule here in the same commit. Add a rule only if it would apply to another screen.
